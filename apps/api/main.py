"""Minimal FastAPI surface for the StoryGraph MVP."""

from __future__ import annotations

import os
import json
import hashlib
from contextlib import asynccontextmanager, nullcontext
from threading import RLock

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from typing import Literal
from apps.api.chatgpt_routes import register_chatgpt_routes, login_service, require_local_plan, is_local_plan_request
from storygraph.services.writer_routes import WriterRouteReference, available_writers, resolve_prose_connection
from storygraph.services.author_connections import (
    SaveConnection, TitlePreferences, TitleModelCatalog, prepare_title_call,
    save_connection, runtime_scope, plan_scope,
)
from storygraph.services.scene_writer_factory import provider_ready
from storygraph.services.discussion_effort import discussion_efforts
from storygraph.services.llm_provider import ProviderError

from storygraph.core.agent_config import (
    AgentPermissionLevel,
    AgentPreset,
    AgentPresetInput,
    DEFAULT_AGENT_PRESET_ID,
    AgentRuntimeConfig,
    AgentRuntimeConfigUpdate,
    apply_agent_config,
    agent_preset_provenance,
    agent_preset_snapshot,
    config_response,
    has_permission,
    load_agent_config,
    save_agent_config,
    update_agent_config,
    settings_for_task,
)
from storygraph.core.config import StoryGraphSettings
from storygraph.core.errors import ContractError, GraphStoreError, ModelOutputError
from storygraph.models.writer_visibility import ProseInputGrants
from storygraph.core.ids import new_id, slug_id
from storygraph.core.time import utc_now
from storygraph.demo import PROJECT_ID, SCENE_ID, build_fantasy_demo_graph
from storygraph.models.proposal import (
    ProposalArtifact,
    ProposalArtifactType,
    ProposalBodyFormat,
    ProposalCreatedVia,
    ProposalProvenance,
    ProposalRef,
)
from storygraph.models.candidate import CandidateFact
from storygraph.models.common import EvidenceItem
from storygraph.models.draft import Draft
from storygraph.models.source import (
    SourceDocument,
    SourceImportProvenance,
    canonicalize_source_language,
    validate_safe_source_metadata,
)
from storygraph.models.style import StyleSample
from storygraph.models.project import (
    DEFAULT_OUTPUT_LANGUAGE,
    CrossLanguagePolicy,
    OutputLanguage,
    localized,
    validate_output_language,
)
from storygraph.services import (
    AgentDiscussionService,
    AuthorCanonSeedService,
    ContextPackBuilder,
    DiscussionSource,
    GraphQueryService,
    LLMDocumentFactExtractor,
    LLMProjectStructureAnalyzer,
    ReviewService,
    RuleBasedContinuityChecker,
    RuleBasedProjectStructureAnalyzer,
    RuleBasedSceneWriter,
    RuleBasedStateExtractor,
    create_llm_provider,
    create_scene_writer,
)
from storygraph.stores import (
    CandidateStore,
    SQLiteCandidateStore,
    SQLiteDraftStore,
    SQLiteProposalStore,
    SQLiteSourceDocumentStore,
    SQLiteStyleSampleStore,
)
from storygraph.stores.graph_factory import open_configured_graph_store, save_configured_graph_store
from storygraph.stores.memory_graph import InMemoryGraphStore
from storygraph.stores.workflow_store import SQLiteWorkflowStore
from storygraph.services.project_language import resolve_project_output_language
from storygraph.services.project_language import enforce_source_language_policy
from storygraph.services.project_language import project_language_projection
from storygraph.services.project_structure_analyzer import validate_project_structure_output_language
from storygraph.services.outline_language_repair import (
    apply_outline_language_proposal,
    generate_outline_language_proposal,
    require_local_graph,
    safe_provider_failure,
)
from storygraph.services.manuscript_composition import (
    CompositionRequest, CompositionApplyRequest, generate_composition, apply_composition,
)
from storygraph.services.source_draft import SourceDraftRequest, adopt_source_draft
from storygraph.services.project_style import resolve_project_style
from storygraph.stores.json_graph import save_json_graph
from storygraph.workflows import SceneGenerationWorkflow


class CreateProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    genre: str = "fantasy"
    language: OutputLanguage = "zh-CN"
    target_length: str | None = None
    narrative_pov: str | None = None

    @field_validator("language", mode="before")
    @classmethod
    def legacy_project_language(cls, value):
        return {"zh_CN": "zh-CN", "en_US": "en-US"}.get(value, value)


class OutlineLanguageGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OutlineLanguageApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    reviewer: str = Field(default="author", min_length=1, max_length=200)
    rationale: str = Field(default="Author reviewed and applied outline language repair.", min_length=1, max_length=1000)


    @field_validator("reviewer", "rationale")
    @classmethod
    def nonblank_audit_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Review provenance must not be blank.")
        return value.strip()

class UpdateProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    genre: str | None = None
    language: OutputLanguage | None = None
    expected_language: str | None = Field(default=None, min_length=1, max_length=35)
    language_change_policy: Literal["future_outputs_only"] | None = None
    target_length: str | None = None
    narrative_pov: str | None = None
    reviewer: str = Field("author", min_length=1)
    rationale: str = Field("作者从工作台编辑项目信息。", min_length=1)
    source_ref: str = Field("author_seed:workbench_project", min_length=1)

    @field_validator("language", mode="before")
    @classmethod
    def legacy_project_language(cls, value):
        return {"zh_CN": "zh-CN", "en_US": "en-US"}.get(value, value)

class AuthorSeedRequest(BaseModel):
    reviewer: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    source_ref: str = Field(..., min_length=1)
    properties: dict = Field(default_factory=dict)


class CharacterSeedRequest(AuthorSeedRequest):
    id: str | None = None
    name: str = Field(..., min_length=1)


class LocationSeedRequest(AuthorSeedRequest):
    id: str | None = None
    name: str = Field(..., min_length=1)


class RelationSeedRequest(AuthorSeedRequest):
    id: str | None = None
    type: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    target_id: str = Field(..., min_length=1)


class ChapterSeedRequest(AuthorSeedRequest):
    id: str | None = None
    title: str = Field(..., min_length=1)
    volume_index: int = 1
    chapter_index: int = 1
    summary: str | None = None
    purpose: str | None = None
    status: str = "planned"
    properties: dict = Field(default_factory=dict)


class ChapterUpdateRequest(AuthorSeedRequest):
    title: str | None = None
    volume_index: int | None = Field(default=None, ge=1)
    chapter_index: int | None = Field(default=None, ge=1)
    summary: str | None = None
    purpose: str | None = None
    status: str | None = None


class SceneSeedRequest(AuthorSeedRequest):
    id: str | None = None
    title: str = Field(..., min_length=1)
    scene_index: int = 1
    pov_character_id: str | None = None
    location_id: str | None = None
    timeline_position: str | None = None
    goal: str | None = None
    conflict: str | None = None
    outcome: str | None = None
    emotional_turn: str | None = None
    required_characters: list[str] = Field(default_factory=list)
    must_include: list[str] = Field(default_factory=list)
    must_not_violate: list[str] = Field(default_factory=list)
    style_constraints: dict = Field(default_factory=dict)
    previous_scene_id: str | None = None
    status: str = "planned"
    properties: dict = Field(default_factory=dict)


class SceneUpdateRequest(AuthorSeedRequest):
    title: str | None = None
    scene_index: int | None = Field(default=None, ge=1)
    pov_character_id: str | None = None
    location_id: str | None = None
    timeline_position: str | None = None
    goal: str | None = None
    conflict: str | None = None
    outcome: str | None = None
    emotional_turn: str | None = None
    required_characters: list[str] | None = None
    must_include: list[str] | None = None
    must_not_violate: list[str] | None = None
    style_constraints: dict | None = None
    previous_scene_id: str | None = None
    status: str | None = None


class WorldRuleSeedRequest(AuthorSeedRequest):
    id: str | None = None
    domain: str = Field(..., min_length=1)
    rule: str = Field(..., min_length=1)
    severity: str = "medium"
    examples: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)
    properties: dict = Field(default_factory=dict)


class StyleSampleRequest(BaseModel):
    id: str | None = None
    text: str = Field(..., min_length=1)
    source_ref: str = Field(..., min_length=1)
    pov: str | None = None
    tone: str | None = None
    dialogue_style: str | None = None
    tags: list[str] = Field(default_factory=list)
    summary: str | None = None


class ReviewRequest(BaseModel):
    reviewer: str = Field("author", min_length=1)
    note: str | None = None


class DemoSeedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer: str = Field("author", min_length=1)
    rationale: str = Field(
        "作者明确初始化内置奇幻演示项目。",
        min_length=1,
    )
    source_ref: str = Field("demo:fantasy_project_v1", min_length=1)
    locale: OutputLanguage = "zh-CN"
    overwrite_existing: bool = True

    @field_validator("locale", mode="before")
    @classmethod
    def legacy_demo_locale(cls, value):
        return {"zh_CN": "zh-CN", "en_US": "en-US"}.get(value, value)


class ContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_tokens: int | None = Field(default=None, ge=1, strict=True)


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = None
    summary: str | None = None


class StateExtractionRequest(BaseModel):
    output_target: Literal["candidate_store", "proposal_workspace"] = "candidate_store"


class DocumentFactExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    source_ref: str = Field(..., min_length=1)
    source_language: str = Field(..., min_length=1, max_length=35)
    cross_language_policy: CrossLanguagePolicy = "project_only"
    max_facts: int = Field(16, ge=1, le=32)

    @field_validator("source_language")
    @classmethod
    def canonical_source_language(cls, value: str) -> str:
        return canonicalize_source_language(value)

    @field_validator("source_ref")
    @classmethod
    def safe_source_ref(cls, value: str) -> str:
        return validate_safe_source_metadata(value, field_name="source_ref") or ""


class ProjectStructureDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    source_ref: str = Field(..., min_length=1)
    source_language: str = Field(..., min_length=1, max_length=35)
    cross_language_policy: CrossLanguagePolicy = "project_only"
    max_chapters: int = Field(12, ge=1, le=40)
    max_scenes_per_chapter: int = Field(8, ge=1, le=24)

    @field_validator("source_language")
    @classmethod
    def canonical_source_language(cls, value: str) -> str:
        return canonicalize_source_language(value)

    @field_validator("source_ref")
    @classmethod
    def safe_source_ref(cls, value: str) -> str:
        return validate_safe_source_metadata(value, field_name="source_ref") or ""


class SourceDocumentImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=500)
    relative_path: str = Field(..., min_length=1, max_length=2048)
    media_type: Literal[
        "text/plain",
        "text/markdown",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/rtf",
    ]
    language: str = Field(..., min_length=1, max_length=35)
    byte_size: int = Field(..., ge=0)
    checksum_sha256: str = Field(..., min_length=64, max_length=64)
    extraction_status: Literal["ready", "failed"]
    extracted_text: str | None = None
    warnings: list[str] = Field(default_factory=list, max_length=32)
    error: str | None = Field(default=None, max_length=500)
    provenance: SourceImportProvenance

    @field_validator("language")
    @classmethod
    def canonical_language(cls, value: str) -> str:
        return canonicalize_source_language(value)


class SourceStructureDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_chapters: int = Field(12, ge=1, le=40)
    max_scenes_per_chapter: int = Field(8, ge=1, le=24)
    cross_language_policy: CrossLanguagePolicy = "project_only"


class SourceDocumentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str = Field(..., min_length=1, max_length=35)
    expected_updated_at: str = Field(..., min_length=1)

    @field_validator("language")
    @classmethod
    def canonical_language(cls, value: str) -> str:
        return canonicalize_source_language(value)


class SceneGenerationRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    output_target: Literal["draft_store", "proposal_workspace"] = "draft_store"


class AgentDiscussionSourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = "imported_document"
    ref: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    language: str = Field(..., min_length=1, max_length=35)
    note: str | None = None

    @field_validator("language")
    @classmethod
    def canonical_language(cls, value: str) -> str:
        return canonicalize_source_language(value)

    @field_validator("ref", "title")
    @classmethod
    def safe_source_identity(cls, value: str) -> str:
        return validate_safe_source_metadata(value, field_name="inline source metadata") or ""

    @field_validator("note")
    @classmethod
    def safe_source_note(cls, value: str | None) -> str | None:
        return validate_safe_source_metadata(value, field_name="inline source note")


class AgentDiscussionRequest(BaseModel):
    previous_scene_pin: dict | None = None
    @field_validator("previous_scene_pin")
    @classmethod
    def validate_previous_scene_pin(cls, value):
        if value is None:
            return None
        from storygraph.services.previous_scene_evidence import PreviousScenePin
        return PreviousScenePin.model_validate(value).model_dump()
    writer_choice: WriterRouteReference | None = None
    model_config = ConfigDict(extra="forbid")
    prose_input_grants: ProseInputGrants | None = None
    mode: Literal["discuss", "revise_selection", "revise_scene", "continue_scene", "create_scene"] = "discuss"
    instruction: str = Field(..., min_length=1)
    selected_text: str | None = None
    selected_start: int | None = Field(default=None, ge=0, strict=True)
    selected_end: int | None = Field(default=None, gt=0, strict=True)
    base_text: str | None = None
    include_context_pack: bool = True
    include_latest_draft: bool = True
    included_draft_id: str | None = Field(default=None, min_length=1)
    local_sources: list[AgentDiscussionSourceRequest] = Field(default_factory=list)
    source_document_ids: list[str] = Field(default_factory=list, max_length=32)
    allow_web_search: bool = False
    web_search_query: str | None = None
    cross_language_policy: CrossLanguagePolicy = "project_only"

    @field_validator("included_draft_id", mode="before")
    @classmethod
    def normalized_included_draft_id(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def included_draft_requires_enabled_draft_input(self) -> "AgentDiscussionRequest":
        if self.previous_scene_pin is not None and self.mode != "create_scene":
            raise ValueError("Previous scene excerpt is only available for create_scene.")
        if self.writer_choice is not None and self.mode == "discuss":
            raise ValueError("A Writer connection can only be selected for a prose action.")
        if (self.selected_start is None) != (self.selected_end is None):
            raise ValueError("Selection offsets must be supplied together.")
        if self.selected_start is not None and (self.included_draft_id is None or self.selected_text is None):
            raise ValueError("Exact selection requires included_draft_id and selected_text.")
        if not self.include_latest_draft and self.included_draft_id is not None:
            raise ValueError(
                "included_draft_id requires include_latest_draft to be enabled"
            )
        if self.mode == "continue_scene" and (
            not self.include_latest_draft or self.included_draft_id is None
        ):
            raise ValueError("continue_scene requires an explicit included_draft_id")
        return self


class ProposalCreateRequest(BaseModel):
    id: str | None = None
    artifact_type: ProposalArtifactType
    title: str = Field(..., min_length=1)
    body: str = ""
    body_format: ProposalBodyFormat = "markdown"
    target_refs: list[ProposalRef] = Field(default_factory=list)
    source_refs: list[ProposalRef] = Field(default_factory=list)
    created_by: str = Field("author", min_length=1)
    created_via: ProposalCreatedVia = "manual"
    workflow_run_id: str | None = None
    model_ref: str | None = None
    provenance_note: str | None = None


class ProposalUpdateRequest(BaseModel):
    title: str | None = None
    body: str | None = None
    body_format: ProposalBodyFormat | None = None
    target_refs: list[ProposalRef] | None = None
    source_refs: list[ProposalRef] | None = None
    actor: str = Field("author", min_length=1)
    created_via: ProposalCreatedVia = "manual"
    note: str | None = None
    expected_version: int | None = Field(default=None, ge=1)


class ProposalReviseRequest(BaseModel):
    title: str | None = None
    body: str | None = None
    body_format: ProposalBodyFormat | None = None
    target_refs: list[ProposalRef] | None = None
    source_refs: list[ProposalRef] | None = None
    actor: str = Field("agent", min_length=1)
    created_via: ProposalCreatedVia = "llm"
    note: str | None = None
    expected_version: int | None = Field(default=None, ge=1)


class ProposalSubmitReviewRequest(BaseModel):
    actor: str = Field("author", min_length=1)
    note: str | None = None
    expected_version: int | None = Field(default=None, ge=1)


class ProposalReviewRequest(BaseModel):
    decision: Literal["accepted", "rejected"]
    reviewer: str = Field("author", min_length=1)
    note: str | None = None
    expected_version: int = Field(..., ge=1)


class ProposalDecisionRequest(ReviewRequest):
    expected_version: int = Field(..., ge=1)


class ProposalPromoteDraftRequest(BaseModel):
    review_id: str | None = Field(default=None, min_length=1, max_length=200)
    expected_current_draft_id: str | None = Field(default=None, min_length=1, max_length=200)
    scene_id: str = Field(..., min_length=1)
    summary: str | None = None
    actor: str = Field("author", min_length=1)
    expected_version: int | None = Field(default=None, ge=1)


class ProposalExtractCandidatesRequest(BaseModel):
    source_draft_id: str = Field(..., min_length=1)
    actor: str = Field("author", min_length=1)
    expected_version: int | None = Field(default=None, ge=1)


class ProposalApplyProjectStructureRequest(BaseModel):
    reviewer: str = Field("author", min_length=1)
    rationale: str = Field("作者确认导入文档生成的项目结构草稿。", min_length=1)
    source_ref: str | None = None
    expected_version: int = Field(..., ge=1)


class EditAcceptRequest(ReviewRequest):
    patch_properties: dict = Field(default_factory=dict)


def create_app(settings: StoryGraphSettings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application):
        references = application.state.reference_store
        try:
            references.start()
            yield
        finally:
            references.close()
            cleanup = getattr(application.state, "close_planning_executor", None)
            if cleanup is not None:
                cleanup()

    app = FastAPI(title="StoryGraph Agent", version="0.5.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def sanitized_request_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {
                        "type": error.get("type", "validation_error"),
                        "loc": list(error.get("loc", ())),
                        "msg": error.get("msg", "Invalid request."),
                    }
                    for error in exc.errors()
                ]
            },
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    use_persistent_stores = settings is not None
    settings = settings or StoryGraphSettings()
    if use_persistent_stores:
        settings.ensure_workspace()
    agent_config = load_agent_config(settings)
    agent_config_lock = RLock()
    apply_agent_config(settings, agent_config)
    allowed_origins = _cors_origins()

    @app.middleware("http")
    async def keep_plan_local(request: Request, call_next):
        if any(profile.auth_mode == "chatgpt_plan" for profile in agent_config.connection_profiles):
            if not is_local_plan_request(request, allowed_origins):
                return JSONResponse(status_code=403, content={"detail": {"category": "chatgpt_local_only"}})
        return await call_next(request)
    configured_graph = open_configured_graph_store(
        settings,
        default_backend="json" if use_persistent_stores else "memory",
        seed_demo=not use_persistent_stores,
    )
    graph = configured_graph.graph

    def persist_graph() -> None:
        save_configured_graph_store(configured_graph, settings)
    draft_store = SQLiteDraftStore(settings.draft_store_path if use_persistent_stores else ":memory:")
    candidate_store = SQLiteCandidateStore(
        settings.candidate_store_path if use_persistent_stores else ":memory:"
    )
    proposal_store = SQLiteProposalStore(
        settings.proposal_store_path if use_persistent_stores else ":memory:"
    )
    scene_draft_promotion_lock = RLock()
    source_store = SQLiteSourceDocumentStore(
        settings.source_store_path if use_persistent_stores else ":memory:"
    )
    workflow_store = SQLiteWorkflowStore(
        settings.workflow_store_path if use_persistent_stores else ":memory:"
    )
    style_sample_store = SQLiteStyleSampleStore(
        settings.style_sample_store_path if use_persistent_stores else ":memory:"
    )
    from storygraph.stores.writer_visibility_store import SQLiteWriterVisibilityStore
    from storygraph.models.writer_visibility import WriterVisibilityRecord
    from storygraph.services.writer_visibility import resolve_writer_visibility, preflight_writer_context
    from storygraph.services.writer_visibility_sources import validate_writer_policy_sources
    from apps.api.writer_visibility_routes import register_writer_visibility_routes

    visibility_store = SQLiteWriterVisibilityStore(proposal_store)
    app.state.writer_visibility_store = visibility_store

    def visibility_resolver(pack):
        enrolled = getattr(app.state, "authoring_scene_requires_review", None)
        if callable(enrolled) and enrolled(pack.project_id, pack.scene_id):
            pack.writer_visibility_required = True
        record = visibility_store.effective(pack.project_id, pack.scene_id)
        if record is None:
            return None
        pack.writer_visibility_required = True
        binding_check = getattr(app.state, "authoring_policy_binding_current", None)
        if callable(binding_check) and not binding_check(record):
            return None
        try:
            validate_writer_policy_sources(graph, draft_store, pack.project_id, WriterVisibilityRecord.model_validate(record).spec)
            return resolve_writer_visibility(pack, WriterVisibilityRecord.model_validate(record),
                reader_source_resolver=draft_store.get_draft, character_scope_resolver=graph.get_node)
        except (ContractError, GraphStoreError):
            # Keep the complete author inspector usable for repairing stale settings.
            # Required serialized marker makes a missing sidecar fail closed at drafting.
            return None

    context_builder = ContextPackBuilder(graph, draft_store, style_sample_store,
        writer_visibility_resolver=visibility_resolver)
    app.state.writer_visibility_context_builder = context_builder

    def preflight_scene_writer(pack, runtime):
        view = preflight_writer_context(pack)
        if view["isolated"] and runtime.scene_writer == "rule_based":
            raise ContractError("writer_visibility_rule_based_unsupported")
        return view

    def isolated_style_provenance(pack, preset):
        visibility = pack.writer_visibility
        snapshot = agent_preset_snapshot(preset)
        return (
            f" writer_visibility_policy={visibility.policy_fingerprint}; "
            f"writer_style_origin={visibility.record.spec.writer_style_origin}; "
            f"configured_agent_preset={snapshot['id'] if snapshot else 'none'}; "
            "agent_preset_transmitted=false; author_discussion_history_transmitted=false."
        )

    def isolated_policy_ref(pack):
        visibility = pack.writer_visibility
        return ProposalRef(kind="writer_visibility_policy",
            ref=f"{visibility.record.project_id}:{visibility.record.scene_id or 'project'}:v{visibility.record.version}",
            source_span={"policy_fingerprint": visibility.policy_fingerprint,
                         "source_context_sha256": visibility.source_context_sha256,
                         "writer_style_origin": visibility.record.spec.writer_style_origin,
                         "agent_preset_transmitted": False},
            note="Approved visible style was sent; configured preset and author discussion history were not transmitted.")

    checker = RuleBasedContinuityChecker()
    extractor = RuleBasedStateExtractor()
    review = ReviewService(candidate_store, graph, draft_store=draft_store)
    canon_seed = AuthorCanonSeedService(graph)
    graph_query = GraphQueryService(graph)
    scene_workflow = SceneGenerationWorkflow(
        context_builder=context_builder,
        writer=RuleBasedSceneWriter(draft_store),
        checker=checker,
        extractor=extractor,
        workflow_store=workflow_store,
        review_service=review,
        proposal_store=proposal_store,
        runtime_kind=settings.workflow_runtime,
        checkpoint_path=str(settings.workflow_checkpoint_path),
    )

    def require_permission(required: AgentPermissionLevel) -> None:
        if not has_permission(agent_config.permission_level, required):
            raise HTTPException(
                status_code=403,
                detail={
                    "category": "permission_denied",
                    "message": (
                        "当前权限为"
                        f"“{_permission_label(agent_config.permission_level)}"
                        f"（{agent_config.permission_level}）”，"
                        f"不允许执行“{_permission_label(required)}（{required}）”级操作。"
                    ),
                },
            )

    from apps.api.work_folder_routes import register_work_folder_routes
    from apps.api.editor_recovery_routes import register_editor_recovery_routes
    register_editor_recovery_routes(
        app, settings=settings if use_persistent_stores else None,
        graph_query=graph_query, require_permission=require_permission,
    )
    register_work_folder_routes(app, source_store, lambda pid: _ensure_project_exists(graph, pid), require_permission)

    def build_project_structure_draft(
        *,
        project_id: str,
        title: str,
        source_text: str,
        source_ref: ProposalRef,
        max_chapters: int,
        max_scenes_per_chapter: int,
        source_language: str,
        cross_language_policy: CrossLanguagePolicy,
    ) -> dict:
        output_language = resolve_project_output_language(graph, project_id)
        enforce_source_language_policy(
            output_language=output_language,
            source_languages=[source_language],
            policy=cross_language_policy,
        )
        runtime = settings_for_task(settings, "planning")
        if runtime.model_execution["profile_id"] != "default":
            _require_llm_configured(runtime)
        if _llm_is_configured(runtime):
            analyzer = LLMProjectStructureAnalyzer(
                provider=create_llm_provider(runtime),
                model=runtime.llm_model,
                output_language=output_language,
                max_chapters=max_chapters,
                max_scenes_per_chapter=max_scenes_per_chapter,
            )
            model_ref = runtime.llm_model
        else:
            analyzer = RuleBasedProjectStructureAnalyzer(
                output_language=output_language,
                max_chapters=max_chapters,
                max_scenes_per_chapter=max_scenes_per_chapter,
            )
            model_ref = None
        draft = analyzer.analyze(
            project_id=project_id,
            title=title,
            source_text=source_text,
            source_language=source_language,
            cross_language_policy=cross_language_policy,
        )
        now = utc_now()
        proposal = ProposalArtifact(
            id=new_id("proposal"),
            project_id=project_id,
            content_language=output_language,
            artifact_type="project_structure_draft",
            status="agent_revised",
            title=localized(
                output_language,
                zh=f"项目结构草稿：{title}",
                en=f"Project structure draft: {title}",
            ),
            body=draft.body,
            body_format="structured_json",
            target_refs=[ProposalRef(kind="project", ref=project_id)],
            source_refs=[source_ref],
            provenance=ProposalProvenance(
                created_by="agent",
                created_via=draft.created_via,  # type: ignore[arg-type]
                model_ref=model_ref,
                model_execution=runtime.model_execution if model_ref else None,
                note=localized(
                    output_language,
                    zh=(
                        "智能体根据导入资料生成了项目章节与场景提案；"
                        f"cross_language_policy={cross_language_policy}。"
                    ),
                    en=(
                        "Agent proposed project chapters and scenes from an imported "
                        f"document; cross_language_policy={cross_language_policy}."
                    ),
                ),
            ),
            version=1,
            created_at=now,
            updated_at=now,
        )
        stored = proposal_store.create(proposal)
        return {
            "proposal": stored.model_dump(),
            "outline": draft.outline,
            "model_execution": runtime.model_execution if model_ref else None,
            "truncated": draft.truncated,
            "output_language": output_language,
            "cross_language_policy": cross_language_policy,
        }

    def get_project_source(project_id: str, source_document_id: str) -> SourceDocument:
        _ensure_project_exists(graph, project_id)
        try:
            return source_store.get(
                project_id=project_id,
                source_id=source_document_id,
            )
        except ContractError as exc:
            raise HTTPException(
                status_code=404,
                detail="这个项目中没有找到该来源文档。",
            ) from exc

    def resolve_discussion_source_documents(
        project_id: str,
        source_document_ids: list[str],
    ) -> list[DiscussionSource]:
        resolved: list[DiscussionSource] = []
        seen: set[str] = set()
        for source_document_id in source_document_ids:
            if source_document_id in seen:
                continue
            seen.add(source_document_id)
            document = get_project_source(project_id, source_document_id)
            if document.extraction_status != "ready" or not document.extracted_text:
                raise HTTPException(
                    status_code=409,
                    detail="Agent 只能读取已成功提取正文的来源文档。",
                )
            resolved.append(
                DiscussionSource(
                    kind="source_document",
                    ref=document.id,
                    title=document.title,
                    text=document.extracted_text,
                    language=document.language,
                    note=document.relative_path,
                )
            )
        return resolved

    def resolve_inline_discussion_sources(
        sources: list[AgentDiscussionSourceRequest],
    ) -> list[DiscussionSource]:
        if any(source.kind == "source_document" for source in sources):
            raise HTTPException(
                status_code=409,
                detail=(
                    "持久化来源文档必须通过 source_document_ids 选择，"
                    "不能通过 local_sources 伪造来源引用。"
                ),
            )
        return [
            DiscussionSource(
                kind=source.kind,
                ref=source.ref,
                title=source.title,
                text=source.text,
                language=source.language,
                note=source.note,
            )
            for source in sources
        ]

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "version": app.version,
            "persistent_stores": use_persistent_stores,
            "workspace": str(settings.workspace_dir),
            "graph_backend": configured_graph.backend,
            "workflow_runtime": settings.workflow_runtime,
            "scene_writer": settings.scene_writer,
            "llm_configured": provider_ready(settings_for_task(settings, "writing")),
            "permission_level": agent_config.permission_level,
        }

    @app.get("/settings/agent")
    def get_agent_settings() -> dict:
        return _agent_settings_payload(agent_config, settings)

    title_catalog = TitleModelCatalog(proposal_store)
    settings.discussion_model_catalog = title_catalog

    @app.get("/settings/agent/discussion-effort")
    def discussion_effort_options():
        runtime = settings_for_task(settings, "discussion")
        return {"profile_id": runtime.model_execution["profile_id"], "model": runtime.llm_model,
                "options": discussion_efforts(runtime),
                "configured": "none" if runtime.llm_thinking_mode == "disabled" else runtime.llm_reasoning_effort}
    register_chatgpt_routes(app, settings, require_permission, allowed_origins,
                            record_models=lambda account, rows: title_catalog.record(plan_scope(account), rows))

    @app.post("/settings/agent/connections")
    def add_model_connection(request: SaveConnection, http_request: Request) -> dict:
        with agent_config_lock:
            if request.profile.auth_mode == "chatgpt_plan":
                require_local_plan(http_request, allowed_origins)
                if not login_service(settings).account_ready(request.profile.chatgpt_account_id):
                    raise HTTPException(409, detail={"category": "plan_permission_required"})
            try:
                updated, profile_id = save_connection(agent_config, request)
            except ValueError:
                raise HTTPException(422, detail={"category": "connection_save_invalid",
                                    "message": "请检查连接信息和可保存的连接数量。"}) from None
            return {"settings": persist_agent_settings(updated), "profile_id": profile_id}

    @app.get("/settings/agent/title-preferences")
    def title_preferences() -> TitlePreferences:
        return TitlePreferences(enabled=agent_config.auto_title_enabled, model=agent_config.auto_title_model)

    @app.put("/settings/agent/title-preferences")
    def update_title_preferences(request: TitlePreferences) -> TitlePreferences:
        with agent_config_lock:
            updated = agent_config.model_copy(update={"auto_title_enabled": request.enabled, "auto_title_model": request.model})
            persist_agent_settings(updated)
            return title_preferences()

    @app.get("/settings/agent/writers")
    def list_writers() -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        return {"writers": available_writers(settings)}

    @app.put("/settings/agent")
    def put_agent_settings(request: AgentRuntimeConfigUpdate, http_request: Request) -> dict:
        with agent_config_lock:
            try:
                updated = update_agent_config(agent_config, request)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Agent preset, connection profile, or task assignment is invalid") from exc
            if any(profile.auth_mode == "chatgpt_plan" for profile in updated.connection_profiles):
                require_local_plan(http_request, allowed_origins)
            return persist_agent_settings(updated)

    @app.get("/settings/agent/models")
    def get_agent_models(profile_id: str = "default") -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            runtime = settings_for_task(settings, "discussion", profile_id=profile_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Unknown connection profile") from None
        current_model = runtime.llm_model
        try:
            _require_llm_configured(runtime)
            provider = create_llm_provider(runtime)
            provider.timeout_seconds = min(provider.timeout_seconds, 15)
            models = provider.list_models()
            title_catalog.record(runtime_scope(runtime), models)
            return {
                "models": models,
                "model_execution": runtime.model_execution,
                "current_model": current_model,
                "current_model_available": any(item["id"] == current_model for item in models),
                "status": "ok",
                "error": None,
            }
        except HTTPException:
            error_message = ("plan_permission_required" if runtime.llm_auth_mode == "chatgpt_plan"
                             else "Configure the provider address, API key, and model first.")
        except ProviderError as exc:
            error_message = exc.category if runtime.llm_auth_mode == "chatgpt_plan" else str(exc)
        except (RuntimeError, ValueError) as exc:
            error_message = str(exc)
        return {
            "models": [], "model_execution": runtime.model_execution, "current_model": current_model, "current_model_available": None,
            "status": "unavailable", "error": error_message,
        }

    def persist_agent_settings(updated: AgentRuntimeConfig) -> dict:
        nonlocal agent_config
        if use_persistent_stores:
            save_agent_config(settings, updated)
        apply_agent_config(settings, updated)
        agent_config = updated
        return _agent_settings_payload(agent_config, settings)

    @app.post("/settings/agent/presets")
    def create_agent_preset(request: AgentPresetInput) -> dict:
        with agent_config_lock:
            require_permission(AgentPermissionLevel.READ_GENERATE)
            if len(agent_config.custom_presets) >= 100:
                raise HTTPException(status_code=409, detail="Agent preset limit reached (100)")
            preset = AgentPreset(id=new_id("custom"), **request.model_dump())
            updated = AgentRuntimeConfig.model_validate({
                **agent_config.model_dump(),
                "custom_presets": [*agent_config.custom_presets, preset],
            })
            return persist_agent_settings(updated)

    def require_custom_preset(preset_id: str) -> AgentPreset:
        if any(preset.id == preset_id for preset in config_response(agent_config).agent_presets
               if preset.builtin):
            raise HTTPException(status_code=409, detail="Built-in Agent presets cannot be changed")
        preset = next((p for p in agent_config.custom_presets if p.id == preset_id), None)
        if preset is None:
            raise HTTPException(status_code=404, detail="Agent preset not found")
        return preset

    @app.put("/settings/agent/presets/{preset_id}")
    def edit_agent_preset(preset_id: str, request: AgentPresetInput) -> dict:
        with agent_config_lock:
            require_permission(AgentPermissionLevel.READ_GENERATE)
            require_custom_preset(preset_id)
            preset = AgentPreset(id=preset_id, **request.model_dump())
            updated = AgentRuntimeConfig.model_validate({
                **agent_config.model_dump(),
                "custom_presets": [
                    preset if item.id == preset_id else item for item in agent_config.custom_presets
                ],
            })
            return persist_agent_settings(updated)

    @app.delete("/settings/agent/presets/{preset_id}")
    def delete_agent_preset(preset_id: str) -> dict:
        with agent_config_lock:
            require_permission(AgentPermissionLevel.READ_GENERATE)
            require_custom_preset(preset_id)
            updated = AgentRuntimeConfig.model_validate({
                **agent_config.model_dump(),
                "custom_presets": [p for p in agent_config.custom_presets if p.id != preset_id],
                "selected_preset_id": (
                    DEFAULT_AGENT_PRESET_ID if agent_config.selected_preset_id == preset_id
                    else agent_config.selected_preset_id
                ),
            })
            return persist_agent_settings(updated)

    @app.post("/projects")
    def create_project(request: CreateProjectRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        project_id = slug_id("project", request.title)
        try:
            graph.seed_canon_node(
                node_id=project_id,
                node_type="Project",
                properties={
                    "title": request.title,
                    "genre": request.genre,
                    "language": request.language,
                    "target_length": request.target_length,
                    "narrative_pov": request.narrative_pov,
                },
                source_ref="api:projects",
                reviewer="author",
                rationale="作者通过 API 创建项目。",
            )
        except GraphStoreError as exc:
            raise _graph_http_exception(exc) from exc
        persist_graph()
        return {
            "project_id": project_id,
            "language": request.language,
            "language_status": "confirmed",
            "language_inferred": False,
        }

    @app.get("/projects")
    def list_projects() -> dict:
        return {"projects": graph_query.list_projects()}

    @app.get("/projects/{project_id}")
    def get_project(project_id: str) -> dict:
        try:
            project = _ensure_project_exists(graph, project_id)
            return {**project.model_dump(), **project_language_projection(project)}
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.patch("/projects/{project_id}")
    def update_project(project_id: str, request: UpdateProjectRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            project = _ensure_project_exists(graph, project_id)
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc
        stored_language = project.properties.get("language")
        current_language = (
            stored_language if stored_language is not None else DEFAULT_OUTPUT_LANGUAGE
        )
        language_write = (
            request.language is not None and request.language != stored_language
        )
        if language_write:
            if request.expected_language is None or request.language_change_policy is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "修改项目语言时必须提供 expected_language 和 "
                        "language_change_policy=future_outputs_only。"
                    ),
                )
            if request.expected_language != current_language:
                raise HTTPException(
                    status_code=409,
                    detail="项目语言已变化，请刷新后重试。",
                )
        properties = {
            key: value
            for key, value in {
                "title": request.title,
                "genre": request.genre,
                "language": request.language,
                "target_length": request.target_length,
                "narrative_pov": request.narrative_pov,
            }.items()
            if value is not None
        }
        try:
            if language_write:
                node = graph.update_project_language(
                    project_id,
                    expected_language=request.expected_language or current_language,
                    language=request.language or current_language,
                    properties={
                        key: value
                        for key, value in properties.items()
                        if key != "language"
                    },
                    reviewer=request.reviewer,
                    rationale=request.rationale,
                    source_ref=request.source_ref,
                )
            else:
                node = graph.update_node(
                    project_id,
                    properties,
                    reviewer=request.reviewer,
                    rationale=request.rationale,
                    source_ref=request.source_ref,
                )
            persist_graph()
            return {**node.model_dump(), **project_language_projection(node)}
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/outline")
    def get_project_outline(project_id: str) -> dict:
        try:
            return graph_query.project_outline(project_id=project_id)
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/characters")
    def list_characters(project_id: str) -> dict:
        try:
            return {
                "characters": graph_query.list_project_nodes(
                    project_id=project_id,
                    node_type="Character",
                )
            }
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/characters")
    def add_character(project_id: str, request: CharacterSeedRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            node = canon_seed.add_character(
                project_id=project_id,
                node_id=request.id,
                name=request.name,
                properties=request.properties,
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return node.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/locations")
    def list_locations(project_id: str) -> dict:
        try:
            return {
                "locations": graph_query.list_project_nodes(
                    project_id=project_id,
                    node_type="Location",
                )
            }
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/locations")
    def add_location(project_id: str, request: LocationSeedRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            node = canon_seed.add_location(
                project_id=project_id,
                node_id=request.id,
                name=request.name,
                properties=request.properties,
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return node.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/chapters")
    def add_chapter(project_id: str, request: ChapterSeedRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            node = canon_seed.add_chapter(
                project_id=project_id,
                node_id=request.id,
                title=request.title,
                properties={
                    "volume_index": request.volume_index,
                    "chapter_index": request.chapter_index,
                    "summary": request.summary,
                    "purpose": request.purpose,
                    "status": request.status,
                    **request.properties,
                },
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return node.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.patch("/projects/{project_id}/chapters/{chapter_id}")
    def update_chapter(
        project_id: str,
        chapter_id: str,
        request: ChapterUpdateRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            _ensure_chapter_project(graph, project_id=project_id, chapter_id=chapter_id)
            properties = _chapter_update_properties(request)
            if not properties:
                raise HTTPException(status_code=409, detail="没有可更新的章节字段。")
            node = graph.update_node(
                chapter_id,
                properties,
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return node.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/chapters/{chapter_id}/scenes")
    def add_scene(project_id: str, chapter_id: str, request: SceneSeedRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            node = canon_seed.add_scene(
                project_id=project_id,
                chapter_id=chapter_id,
                node_id=request.id,
                title=request.title,
                properties={
                    "scene_index": request.scene_index,
                    "pov_character_id": request.pov_character_id,
                    "location_id": request.location_id,
                    "timeline_position": request.timeline_position,
                    "goal": request.goal,
                    "conflict": request.conflict,
                    "outcome": request.outcome,
                    "emotional_turn": request.emotional_turn,
                    "required_characters": request.required_characters,
                    "must_include": request.must_include,
                    "must_not_violate": request.must_not_violate,
                    "style_constraints": request.style_constraints,
                    "previous_scene_id": request.previous_scene_id,
                    "status": request.status,
                    **request.properties,
                },
                previous_scene_id=request.previous_scene_id,
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return node.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/world-rules")
    def add_world_rule(project_id: str, request: WorldRuleSeedRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            node = canon_seed.add_world_rule(
                project_id=project_id,
                node_id=request.id,
                domain=request.domain,
                rule=request.rule,
                properties={
                    "severity": request.severity,
                    "examples": request.examples,
                    "exceptions": request.exceptions,
                    **request.properties,
                },
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return node.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/relations")
    def add_relation(project_id: str, request: RelationSeedRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            relation = canon_seed.add_relation(
                project_id=project_id,
                relation_id=request.id,
                relation_type=request.type,
                source_id=request.source_id,
                target_id=request.target_id,
                properties=request.properties,
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return relation.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/style-samples")
    def add_style_sample(project_id: str, request: StyleSampleRequest) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            graph.get_node(project_id)
            sample = StyleSample(
                id=request.id or new_id("style_sample"),
                project_id=project_id,
                language=resolve_project_output_language(graph, project_id),
                text=request.text,
                source_ref=request.source_ref,
                pov=request.pov,
                tone=request.tone,
                dialogue_style=request.dialogue_style,
                tags=request.tags,
                summary=request.summary,
                created_at=utc_now(),
            )
            return style_sample_store.add(sample).model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/sources")
    def import_source_document(
        project_id: str,
        request: SourceDocumentImportRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            _ensure_project_exists(graph, project_id)
            now = utc_now()
            document = SourceDocument(
                id=new_id("source"),
                project_id=project_id,
                title=request.title,
                relative_path=request.relative_path,
                media_type=request.media_type,
                language=request.language,
                byte_size=request.byte_size,
                checksum_sha256=request.checksum_sha256,
                extraction_status=request.extraction_status,
                extracted_text=request.extracted_text,
                character_count=len(request.extracted_text or ""),
                warnings=request.warnings,
                error=request.error,
                provenance=request.provenance,
                created_at=now,
                updated_at=now,
            )
            result = source_store.create_or_get(document)
            return {
                "document": result.document.to_summary().model_dump(),
                "created": result.created,
                "updated": result.updated,
            }
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "category": "invalid_source_document",
                    "errors": [
                        {
                            "type": error["type"],
                            "loc": error["loc"],
                            "message": error["msg"],
                        }
                        for error in exc.errors(
                            include_url=False,
                            include_context=False,
                            include_input=False,
                        )
                    ],
                },
            ) from exc
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/sources")
    def list_source_documents(
        project_id: str,
        include_archived: bool = False,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_ONLY)
        try:
            _ensure_project_exists(graph, project_id)
            documents = source_store.list(
                project_id=project_id,
                include_archived=include_archived,
            )
            return {"sources": [document.model_dump() for document in documents]}
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/sources/{source_document_id}")
    def get_source_document(project_id: str, source_document_id: str) -> dict:
        require_permission(AgentPermissionLevel.READ_ONLY)
        try:
            return get_project_source(project_id, source_document_id).model_dump()
        except GraphStoreError as exc:
            raise _graph_http_exception(exc) from exc

    @app.post("/projects/{project_id}/sources/{source_document_id}/archive")
    def archive_source_document(project_id: str, source_document_id: str) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            get_project_source(project_id, source_document_id)
            archived = source_store.archive(
                project_id=project_id,
                source_id=source_document_id,
            )
            return archived.to_summary().model_dump()
        except GraphStoreError as exc:
            raise _graph_http_exception(exc) from exc
        except ContractError as exc:
            raise _contract_http_exception(exc) from exc

    @app.patch("/projects/{project_id}/sources/{source_document_id}")
    def update_source_document(
        project_id: str,
        source_document_id: str,
        request: SourceDocumentUpdateRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            get_project_source(project_id, source_document_id)
            return source_store.update_language(
                project_id=project_id,
                source_id=source_document_id,
                language=request.language,
                expected_updated_at=request.expected_updated_at,
            ).model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/sources/{source_document_id}/structure-draft")
    def create_source_project_structure_draft(
        project_id: str,
        source_document_id: str,
        request: SourceStructureDraftRequest | None = None,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        request = request or SourceStructureDraftRequest()
        try:
            document = get_project_source(project_id, source_document_id)
            if document.extraction_status != "ready" or not document.extracted_text:
                raise HTTPException(
                    status_code=409,
                    detail="只有已成功提取正文的来源文档可以生成项目结构草稿。",
                )
            return build_project_structure_draft(
                project_id=project_id,
                title=document.title,
                source_text=document.extracted_text,
                source_ref=ProposalRef(
                    kind="source_document",
                    ref=document.id,
                    note=document.title,
                ),
                max_chapters=request.max_chapters,
                max_scenes_per_chapter=request.max_scenes_per_chapter,
                source_language=document.language,
                cross_language_policy=request.cross_language_policy,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except GraphStoreError as exc:
            raise _graph_http_exception(exc) from exc
        except ContractError as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/imports/structure-draft")
    def create_project_structure_draft(
        project_id: str,
        request: ProjectStructureDraftRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            _ensure_project_exists(graph, project_id)
            output_language = resolve_project_output_language(graph, project_id)
            return build_project_structure_draft(
                project_id=project_id,
                title=request.title,
                source_text=request.text,
                source_ref=ProposalRef(
                    kind="imported_document",
                    ref=request.source_ref,
                    note=localized(
                        output_language,
                        zh=f"导入的来源资料：{request.title}",
                        en=f"Imported source document: {request.title}",
                    ),
                ),
                max_chapters=request.max_chapters,
                max_scenes_per_chapter=request.max_scenes_per_chapter,
                source_language=request.source_language,
                cross_language_policy=request.cross_language_policy,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/composition-proposals")
    def create_composition_proposal(project_id: str, request: CompositionRequest) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            _ensure_project_exists(graph, project_id)
            runtime = settings_for_task(settings, "planning")
            _require_llm_configured(runtime)
            project = graph.get_node(project_id)
            if (project.properties.get("require_semantic_review") or project.properties.get("longform_blueprint_id")
                    or visibility_store.effective(project_id, None)):
                raise ContractError("writer_visibility_create_scoped_scenes_before_composition")
            return generate_composition(
                graph=graph, proposal_store=proposal_store, source_store=source_store,
                draft_store=draft_store, project_id=project_id, request=request,
                provider=create_llm_provider(runtime), model=runtime.llm_model,
                preset=runtime.agent_preset,
            )
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc
        except RuntimeError as exc:
            detail = safe_provider_failure(exc)
            detail["category"] = detail["category"].replace("outline_language_", "composition_")
            detail["message"] = "The configured provider could not complete composition."
            raise HTTPException(status_code=502, detail=detail) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/apply/composition")
    def apply_composition_proposal(project_id: str, proposal_id: str, request: CompositionApplyRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            return apply_composition(
                graph=graph, proposal_store=proposal_store, draft_store=draft_store,
                project_id=project_id, proposal_id=proposal_id, request=request,
                persist_snapshot=lambda snapshot: save_json_graph(snapshot, settings.graph_path)
                if configured_graph.backend == "json" else None,
            )
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc
        except Exception as exc:
            raise HTTPException(status_code=503, detail={
                "category": "composition_persistence_failed",
                "message": "Saving composition could not finish. Retry the same accepted proposal to recover safely.",
            }) from exc

    @app.post("/projects/{project_id}/scenes/{scene_id}/draft/from-source")
    def create_draft_from_source(project_id: str, scene_id: str, request: SourceDraftRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            return adopt_source_draft(graph=graph, source_store=source_store, draft_store=draft_store,
                                     project_id=project_id, scene_id=scene_id, request=request)
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/outline/localization-proposal")
    def create_outline_language_proposal(
        project_id: str, request: OutlineLanguageGenerateRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            _ensure_project_exists(graph, project_id)
            require_local_graph(graph)
            runtime = settings_for_task(settings, "planning")
            _require_llm_configured(runtime)
            return generate_outline_language_proposal(
                graph=graph, store=proposal_store, project_id=project_id,
                provider=create_llm_provider(runtime), model=runtime.llm_model,
            )
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=safe_provider_failure(exc)) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/apply/outline-language")
    def apply_outline_language_patch(
        project_id: str, proposal_id: str, request: OutlineLanguageApplyRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            return apply_outline_language_proposal(
                graph=graph, store=proposal_store, project_id=project_id, proposal_id=proposal_id,
                expected_version=request.expected_version, reviewer=request.reviewer,
                rationale=request.rationale,
                persist_snapshot=lambda snapshot: save_json_graph(snapshot, settings.graph_path)
                if configured_graph.backend == "json" else None,
            )
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc
        except Exception as exc:
            # Neither filesystem details nor stored prose belong in UI errors.
            # A graph-committed / Proposal-ref failure can safely be retried.
            raise HTTPException(status_code=503, detail={
                "category": "outline_language_persistence_failed",
                "message": "Outline language repair could not finish saving. Retry the same proposal.",
            }) from exc

    @app.post("/projects/{project_id}/proposals")
    def create_proposal(project_id: str, request: ProposalCreateRequest) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            _ensure_project_exists(graph, project_id)
            now = utc_now()
            proposal = ProposalArtifact(
                id=request.id or new_id("proposal"),
                project_id=project_id,
                content_language=resolve_project_output_language(graph, project_id),
                artifact_type=request.artifact_type,
                status="drafting",
                title=request.title,
                body=request.body,
                body_format=request.body_format,
                target_refs=request.target_refs,
                source_refs=request.source_refs,
                provenance=ProposalProvenance(
                    created_by=request.created_by,
                    created_via=request.created_via,
                    workflow_run_id=request.workflow_run_id,
                    model_ref=request.model_ref,
                    note=request.provenance_note,
                ),
                version=1,
                created_at=now,
                updated_at=now,
            )
            return proposal_store.create(proposal).model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/proposals")
    def list_proposals(
        project_id: str,
        status: str | None = None,
        artifact_type: str | None = None,
    ) -> dict:
        proposals = proposal_store.list(
            project_id=project_id,
            status=status,
            artifact_type=artifact_type,
        )
        return {"proposals": [proposal.model_dump() for proposal in proposals]}

    @app.get("/projects/{project_id}/proposals/{proposal_id}")
    def get_proposal(project_id: str, proposal_id: str, version: int | None = None) -> dict:
        try:
            proposal = proposal_store.get(proposal_id, version=version)
            _ensure_proposal_project(proposal, project_id)
            return proposal.model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/projects/{project_id}/proposals/{proposal_id}/versions")
    def proposal_versions(project_id: str, proposal_id: str) -> dict:
        try:
            versions = proposal_store.history(proposal_id)
            if versions:
                _ensure_proposal_project(versions[-1], project_id)
            return {"versions": [proposal.model_dump() for proposal in versions]}
        except ContractError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.patch("/projects/{project_id}/proposals/{proposal_id}")
    def update_proposal(
        project_id: str,
        proposal_id: str,
        request: ProposalUpdateRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            existing = proposal_store.get(proposal_id)
            _ensure_proposal_project(existing, project_id)
            current_language = resolve_project_output_language(graph, project_id)
            changes_natural_language = request.title is not None or request.body is not None
            if (
                existing.content_language != current_language
                and changes_natural_language
                and (request.title is None or request.body is None)
            ):
                raise ContractError(
                    "After a project language change, a Proposal content revision must "
                    "supply both title and body."
                )
            revision_language = (
                current_language
                if changes_natural_language
                else existing.content_language
            )
            proposal = proposal_store.revise(
                proposal_id,
                actor=request.actor,
                created_via=request.created_via,
                content_language=revision_language,
                title=request.title,
                body=request.body,
                body_format=request.body_format,
                target_refs=request.target_refs,
                source_refs=request.source_refs,
                note=request.note,
                expected_version=request.expected_version,
                status="author_revised",
            )
            return proposal.model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/revise")
    def revise_proposal(
        project_id: str,
        proposal_id: str,
        request: ProposalReviseRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            existing = proposal_store.get(proposal_id)
            _ensure_proposal_project(existing, project_id)
            current_language = resolve_project_output_language(graph, project_id)
            body = request.body
            title = request.title
            generation_preset = None
            generation_visibility = None
            generation_execution = None
            if body is None:
                _ensure_proposal_artifact_type(existing, "scene_draft")
                target_scene_id = _proposal_target_scene_id(existing)
                context_pack = context_builder.build(project_id=project_id, scene_id=target_scene_id)
                runtime = settings_for_task(settings, "revision")
                preflight_scene_writer(context_pack, runtime)
                writer = create_scene_writer(runtime, draft_store)
                body = writer.draft(context_pack).text
                generation_preset = getattr(writer, "agent_preset", None)
                generation_visibility = context_pack if context_pack.writer_visibility is not None else None
                generation_execution = getattr(writer, "model_execution", None)
                current_language = context_pack.output_language
                if existing.content_language != current_language and title is None:
                    title = localized(
                        current_language,
                        zh=f"场景修订：{target_scene_id}",
                        en=f"Scene revision: {target_scene_id}",
                    )
            elif (
                existing.content_language != current_language
                and title is None
            ):
                raise ContractError(
                    "After a project language change, an explicit Proposal revision must "
                    "supply both title and body."
                )
            proposal = proposal_store.revise(
                proposal_id,
                actor=request.actor,
                created_via=request.created_via,
                content_language=current_language,
                title=title,
                body=body,
                body_format=request.body_format,
                target_refs=request.target_refs,
                source_refs=(
                    [ref for ref in (request.source_refs if request.source_refs is not None else existing.source_refs)
                     if ref.kind != "writer_visibility_policy"] + [isolated_policy_ref(generation_visibility)]
                    if generation_visibility is not None else request.source_refs
                ),
                note=(
                    (request.note or "")[:800] + isolated_style_provenance(generation_visibility, generation_preset)
                    if generation_visibility is not None else
                    (request.note or "")[:800] + agent_preset_provenance(generation_preset)
                    if generation_preset else request.note
                ),
                expected_version=request.expected_version,
                status="agent_revised",
                model_execution=generation_execution,
                reset_model_execution=request.body is None,
            )
            return proposal.model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/submit-review")
    def submit_proposal_review(
        project_id: str,
        proposal_id: str,
        request: ProposalSubmitReviewRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            existing = proposal_store.get(proposal_id)
            _ensure_proposal_project(existing, project_id)
            proposal = proposal_store.mark_ready(
                proposal_id,
                actor=request.actor,
                content_language=(
                    existing.content_language
                ),
                note=request.note,
                expected_version=request.expected_version,
            )
            return proposal.model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/review")
    def review_proposal(
        project_id: str,
        proposal_id: str,
        request: ProposalReviewRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            existing = proposal_store.get(proposal_id)
            _ensure_proposal_project(existing, project_id)
            proposal = proposal_store.review(
                proposal_id,
                decision=request.decision,
                reviewer=request.reviewer,
                content_language=(
                    existing.content_language
                ),
                note=request.note,
                expected_version=request.expected_version,
            )
            return proposal.model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/accept")
    def accept_proposal(project_id: str, proposal_id: str, request: ProposalDecisionRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            existing = proposal_store.get(proposal_id)
            _ensure_proposal_project(existing, project_id)
            proposal = proposal_store.review(
                proposal_id,
                decision="accepted",
                reviewer=request.reviewer,
                content_language=(
                    existing.content_language
                ),
                note=request.note,
                expected_version=request.expected_version,
            )
            return proposal.model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/reject")
    def reject_proposal(project_id: str, proposal_id: str, request: ProposalDecisionRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            existing = proposal_store.get(proposal_id)
            _ensure_proposal_project(existing, project_id)
            proposal = proposal_store.review(
                proposal_id,
                decision="rejected",
                reviewer=request.reviewer,
                content_language=(
                    existing.content_language
                ),
                note=request.note,
                expected_version=request.expected_version,
            )
            return proposal.model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/derive-draft")
    @app.post("/projects/{project_id}/proposals/{proposal_id}/promote/draft")
    def promote_proposal_to_draft(
        project_id: str,
        proposal_id: str,
        request: ProposalPromoteDraftRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            graph_guard = graph.persistence_guard() if isinstance(graph, InMemoryGraphStore) else nullcontext()
            with graph_guard, scene_draft_promotion_lock, draft_store._lock:
                proposal = proposal_store.get(proposal_id)
                _ensure_proposal_project(proposal, project_id)
                _ensure_proposal_artifact_type(proposal, "scene_draft")
                _ensure_proposal_accepted(proposal)
                _ensure_proposal_scene_target(proposal, request.scene_id)
                graph_query.scene_node(project_id=project_id, scene_id=request.scene_id)
                content_language = _require_proposal_content_language(proposal)
                existing_draft = _existing_scene_draft_promotion(
                    proposal,
                    project_id=project_id,
                    scene_id=request.scene_id,
                    draft_store=draft_store,
                )
                if existing_draft is not None:
                    return {
                        "proposal": proposal.model_dump(),
                        "draft": existing_draft.model_dump(),
                    }
                _ensure_proposal_expected_version(proposal, request.expected_version)
                quality_required = bool(graph.get_node(project_id).properties.get("require_semantic_review")
                    or graph.get_node(request.scene_id).properties.get("require_semantic_review")
                    or app.state.authoring_scene_requires_review(project_id, request.scene_id))
                if request.review_id or quality_required:
                    app.state.require_generation_review(project_id, proposal_id, request.review_id)
                current = draft_store.latest_for_scene(project_id, request.scene_id)
                current_id = current.id if current else None
                if ("expected_current_draft_id" in request.model_fields_set
                        and current_id != request.expected_current_draft_id):
                    raise GraphStoreError("draft_baseline_stale", "The current Draft changed; compare against it before adopting this proposal.")
                original = proposal_store.get(proposal_id, version=1)
                baselines = [ref for ref in original.source_refs if ref.kind == "scene_draft_baseline"]
                if baselines:
                    if (len(baselines) != 1 or baselines[0].ref != request.scene_id
                            or not baselines[0].source_span or baselines[0].source_span.get("empty") is not True
                            or current_id != baselines[0].source_span.get("draft_id")
                            or current is not None and current.text.strip()):
                        raise GraphStoreError("draft_baseline_stale", "This first-draft proposal was generated for an empty scene that has since changed.")
                draft = draft_store.create_draft(
                    project_id=project_id,
                    scene_id=request.scene_id,
                    content_language=content_language,
                    text=proposal.body,
                    provenance={"proposal_id": proposal.id, "model_execution": proposal.provenance.model_execution.model_dump()} if proposal.provenance.model_execution else None,
                    summary=request.summary
                    or localized(
                        content_language,
                        zh=f"由协作草稿 {proposal.id} v{proposal.version} 转为场景草稿。",
                        en=f"Converted collaboration proposal {proposal.id} v{proposal.version} to a scene draft.",
                    ),
                )
                derived_ref = ProposalRef(
                    kind="draft",
                    ref=draft.id,
                    note=localized(
                        content_language,
                        zh=f"当前场景草稿由提案 v{proposal.version} 派生。",
                        en=(
                            "Current scene draft derived from proposal "
                            f"v{proposal.version}."
                        ),
                    ),
                )
                try:
                    updated_proposal = proposal_store.record_derived_ref(
                        proposal_id,
                        derived_ref=derived_ref,
                        actor=request.actor,
                        content_language=content_language,
                        note=localized(
                            content_language,
                            zh="已将提案内容提升到草稿库。",
                            en="Promoted proposal content to Draft Store.",
                        ),
                        expected_version=proposal.version,
                    )
                except Exception as exc:
                    try:
                        confirmed_proposal = proposal_store.rollback_and_get_confirmed(
                            proposal_id
                        )
                    except Exception:
                        confirmed_proposal = None
                    recovered_proposal = _completed_scene_draft_promotion(
                        proposal=confirmed_proposal,
                        expected_draft=draft,
                        project_id=project_id,
                        scene_id=request.scene_id,
                        draft_store=draft_store,
                    )
                    if recovered_proposal is not None:
                        return {
                            "proposal": recovered_proposal.model_dump(),
                            "draft": draft.model_dump(),
                        }
                    if not draft_store.delete_if_unchanged(draft):
                        raise ContractError(
                            "Draft promotion failed and its newly created Draft could not "
                            "be safely compensated."
                        ) from exc
                    if isinstance(exc, ContractError):
                        raise
                    raise ContractError(
                        "Draft promotion failed before its derived reference was stored; "
                        "the new Draft was compensated."
                    ) from exc
                return {
                    "proposal": updated_proposal.model_dump(),
                    "draft": draft.model_dump(),
                }
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/submit-canon-review")
    @app.post("/projects/{project_id}/proposals/{proposal_id}/promote/candidate-facts")
    def promote_proposal_to_candidate_facts(
        project_id: str,
        proposal_id: str,
        request: ProposalExtractCandidatesRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            proposal = proposal_store.get(proposal_id)
            _ensure_proposal_project(proposal, project_id)
            _ensure_proposal_promotable(proposal, request.expected_version)
            _ensure_proposal_artifact_type(proposal, "fact_draft")
            content_language = _require_proposal_content_language(proposal)
            source_draft = draft_store.get_draft(request.source_draft_id)
            if source_draft.project_id != project_id:
                raise HTTPException(status_code=404, detail="这个项目中没有找到来源草稿。")
            if source_draft.content_language != content_language:
                raise ContractError(
                    "The fact_draft and its source Draft must have the same resolved "
                    "content language before CandidateFact promotion."
                )
            candidates = _fact_draft_candidates(
                project_id=project_id,
                proposal=proposal,
                source_draft=source_draft,
                extractor=extractor,
                content_language=content_language,
            )
            candidates = [
                review.validate_candidate_scope(candidate, project_id=project_id)
                for candidate in candidates
            ]
            if not candidates:
                return {
                    "proposal": proposal.model_dump(),
                    "source_draft": source_draft.model_dump(),
                    "candidates": [],
                    "already_promoted": False,
                }
            existing = _existing_fact_draft_promotion(
                proposal=proposal,
                candidates=candidates,
                candidate_store=candidate_store,
            )
            already_promoted = existing is not None
            submitted = existing if existing is not None else review.submit(candidates)
            updated_proposal = proposal_store.record_derived_refs(
                proposal_id,
                derived_refs=[
                    ProposalRef(
                        kind="candidate_fact",
                        ref=candidate.id,
                        note=localized(
                            content_language,
                            zh="候选事实由此已接受的事实草稿提升而来。",
                            en=(
                                "CandidateFact promoted from this accepted "
                                "fact_draft."
                            ),
                        ),
                    )
                    for candidate in submitted
                ],
                actor=request.actor,
                content_language=content_language,
                note=localized(
                    content_language,
                    zh="已记录由已接受提案内容派生的候选事实。",
                    en="Recorded CandidateFacts derived from accepted proposal content.",
                ),
                expected_version=proposal.version,
            )
            return {
                "proposal": updated_proposal.model_dump(),
                "source_draft": source_draft.model_dump(),
                "candidates": [candidate.model_dump() for candidate in submitted],
                "already_promoted": already_promoted,
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="没有找到来源草稿。") from exc
        except (ContractError, GraphStoreError, ValueError) as exc:
            if isinstance(exc, ValueError):
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/proposals/{proposal_id}/apply/project-structure")
    def apply_project_structure_proposal(
        project_id: str,
        proposal_id: str,
        request: ProposalApplyProjectStructureRequest,
    ) -> dict:
        with scene_draft_promotion_lock:
            return apply_project_structure_proposal_locked(project_id, proposal_id, request)

    def apply_project_structure_proposal_locked(
        project_id: str,
        proposal_id: str,
        request: ProposalApplyProjectStructureRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            proposal = proposal_store.get(proposal_id)
            _ensure_proposal_project(proposal, project_id)
            _ensure_proposal_accepted(proposal)
            _ensure_proposal_artifact_type(proposal, "project_structure_draft")
            if proposal.body_format != "structured_json":
                raise HTTPException(status_code=409, detail="项目结构草稿必须使用 structured_json。")
            output_language = _require_proposal_content_language(proposal)
            outline = _project_structure_from_proposal(proposal)
            already_applied = _validate_project_structure_targets(
                graph,
                project_id=project_id,
                proposal=proposal,
                outline=outline,
                output_language=output_language,
            )
            if not already_applied:
                _ensure_proposal_expected_version(proposal, request.expected_version)
                validate_project_structure_output_language(
                    outline=outline, output_language=output_language,
                )
            source_ref = request.source_ref or f"proposal:{proposal.id}@v{proposal.version}"
            chapters: list[dict] = []
            scenes: list[dict] = []
            previous_scene_id: str | None = None
            created_graph_nodes = False
            for chapter_index, chapter in enumerate(outline["chapters"], start=1):
                chapter_title = _structure_text(chapter.get("title")) or localized(
                    output_language,
                    zh=f"第 {chapter_index} 章",
                    en=f"Chapter {chapter_index}",
                )
                chapter_id = slug_id(
                    "chapter",
                    f"{project_id}_{chapter_index}_{chapter_title}",
                )
                chapter_node = _existing_project_structure_node(
                    graph,
                    node_id=chapter_id,
                    project_id=project_id,
                    proposal=proposal,
                    expected_type="Chapter",
                )
                if chapter_node is None:
                    chapter_node = canon_seed.add_chapter(
                        project_id=project_id,
                        node_id=chapter_id,
                        title=chapter_title,
                        properties={
                            "volume_index": 1,
                            "chapter_index": _structure_int(
                                chapter.get("chapter_index"), chapter_index
                            ),
                            "summary": _structure_text(chapter.get("summary")) or None,
                            "purpose": _structure_text(chapter.get("purpose")) or None,
                            "status": "planned",
                            "source_structure_proposal_id": proposal.id,
                            "source_structure_proposal_version": proposal.version,
                        },
                        reviewer=request.reviewer,
                        rationale=request.rationale,
                        source_ref=source_ref,
                    )
                    created_graph_nodes = True
                chapters.append(chapter_node.model_dump())
                for scene_index, scene in enumerate(chapter.get("scenes", []), start=1):
                    scene_title = _structure_text(scene.get("title")) or localized(
                        output_language,
                        zh=f"场景 {scene_index}",
                        en=f"Scene {scene_index}",
                    )
                    scene_id = slug_id(
                        "scene",
                        f"{project_id}_{chapter_index}_{scene_index}_{scene_title}",
                    )
                    scene_node = _existing_project_structure_node(
                        graph,
                        node_id=scene_id,
                        project_id=project_id,
                        proposal=proposal,
                        expected_type="Scene",
                    )
                    if scene_node is None:
                        scene_node = canon_seed.add_scene(
                            project_id=project_id,
                            chapter_id=chapter_node.id,
                            node_id=scene_id,
                            title=scene_title,
                            properties={
                                "scene_index": _structure_int(
                                    scene.get("scene_index"), scene_index
                                ),
                                "summary": _structure_text(scene.get("summary")) or None,
                                "goal": _structure_text(scene.get("goal")) or None,
                                "conflict": _structure_text(scene.get("conflict")) or None,
                                "timeline_position": _structure_text(
                                    scene.get("timeline_position")
                                ) or None,
                                "pov_character_id": None,
                                "location_id": None,
                                "pov_label": _structure_text(scene.get("pov_label")) or None,
                                "location_label": _structure_text(
                                    scene.get("location_label")
                                ) or None,
                                "status": "planned",
                                "source_structure_proposal_id": proposal.id,
                                "source_structure_proposal_version": proposal.version,
                            },
                            previous_scene_id=previous_scene_id,
                            link_world_previous=False,
                            reviewer=request.reviewer,
                            rationale=request.rationale,
                            source_ref=source_ref,
                        )
                        created_graph_nodes = True
                    previous_scene_id = scene_node.id
                    scenes.append(scene_node.model_dump())
            if created_graph_nodes:
                from storygraph.services.scene_chronology import automatic_scene_links, PROOF_KEY
                scene_properties = {item["id"]: item["properties"] for item in scenes}
                for source, target, proof in automatic_scene_links(scene_properties):
                    canon_seed.add_relation(project_id=project_id, relation_type="NEXT_SCENE",
                        source_id=source, target_id=target, properties={PROOF_KEY: proof},
                        reviewer=request.reviewer, rationale=request.rationale, source_ref=source_ref)
                persist_graph()
            # Record one complete receipt, not a new full snapshot for every chapter.
            updated_proposal = proposal_store.record_derived_refs(
                proposal_id,
                derived_refs=[
                    ProposalRef(
                        kind="graph_node",
                        ref=node["id"],
                        note=localized(
                            output_language,
                            zh=(f"{node['type']} 由项目结构提案 v{proposal.version} 创建。"),
                            en=(
                                f"{node['type']} created from project structure "
                                f"proposal v{proposal.version}."
                            ),
                        ),
                    )
                    for node in [*chapters, *scenes]
                ],
                actor=request.reviewer,
                content_language=output_language,
                note=localized(
                    output_language,
                    zh="已将项目结构提案应用为章节与场景图谱节点。",
                    en=("Applied project structure proposal to Chapter/Scene graph nodes."),
                ),
                expected_version=proposal.version,
            )
            return {
                "proposal": updated_proposal.model_dump(),
                "chapters": chapters,
                "scenes": scenes,
                "already_applied": not created_graph_nodes,
            }
        except (ContractError, GraphStoreError, ValueError) as exc:
            if isinstance(exc, ValueError):
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            raise _contract_http_exception(exc) from exc

    @app.get("/demo")
    def demo() -> dict:
        return {"project_id": PROJECT_ID, "scene_id": SCENE_ID}

    @app.post("/demo/seed")
    def seed_demo(request: DemoSeedRequest | None = None) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        request = request or DemoSeedRequest()
        demo_graph = build_fantasy_demo_graph(locale=request.locale)
        nodes_created = 0
        nodes_updated = 0
        relationships_created = 0
        relationships_updated = 0
        nodes_skipped: list[str] = []
        relationships_skipped: list[str] = []

        for node in sorted(demo_graph.nodes.values(), key=lambda item: item.id):
            try:
                graph.seed_canon_node(
                    node_id=node.id,
                    node_type=node.type,
                    properties=node.properties,
                    source_ref=request.source_ref,
                    reviewer=request.reviewer,
                    rationale=request.rationale,
                )
                nodes_created += 1
            except GraphStoreError as exc:
                if exc.category != "duplicate_id":
                    raise _graph_http_exception(exc) from exc
                if request.overwrite_existing:
                    try:
                        if node.type == "Project":
                            language = validate_output_language(
                                node.properties.get("language")
                            )
                            graph.update_project_language(
                                node.id,
                                expected_language=resolve_project_output_language(
                                    graph, node.id
                                ),
                                language=language,
                                properties={
                                    key: value
                                    for key, value in node.properties.items()
                                    if key != "language"
                                },
                                reviewer=request.reviewer,
                                rationale=request.rationale,
                                source_ref=request.source_ref,
                            )
                        else:
                            graph.update_node(
                                node.id,
                                node.properties,
                                reviewer=request.reviewer,
                                rationale=request.rationale,
                                source_ref=request.source_ref,
                            )
                        nodes_updated += 1
                    except GraphStoreError as update_exc:
                        raise _graph_http_exception(update_exc) from update_exc
                else:
                    nodes_skipped.append(node.id)

        for relation in sorted(demo_graph.relationships.values(), key=lambda item: item.id):
            try:
                graph.seed_canon_relation(
                    relation_id=relation.id,
                    relation_type=relation.type,
                    source_id=relation.source_id,
                    target_id=relation.target_id,
                    properties=relation.properties,
                    source_ref=request.source_ref,
                    reviewer=request.reviewer,
                    rationale=request.rationale,
                )
                relationships_created += 1
            except GraphStoreError as exc:
                if exc.category != "duplicate_id":
                    raise _graph_http_exception(exc) from exc
                if request.overwrite_existing:
                    try:
                        graph.update_relation(
                            relation.id,
                            relation.properties,
                            reviewer=request.reviewer,
                            rationale=request.rationale,
                            source_ref=request.source_ref,
                        )
                        relationships_updated += 1
                    except GraphStoreError as update_exc:
                        raise _graph_http_exception(update_exc) from update_exc
                else:
                    relationships_skipped.append(relation.id)

        persist_graph()
        return {
            "project_id": PROJECT_ID,
            "scene_id": SCENE_ID,
            "nodes_created": nodes_created,
            "nodes_updated": nodes_updated,
            "relationships_created": relationships_created,
            "relationships_updated": relationships_updated,
            "nodes_skipped": nodes_skipped,
            "relationships_skipped": relationships_skipped,
        }

    @app.post("/demo/archive")
    def archive_demo() -> dict:
        require_permission(AgentPermissionLevel.FULL)
        if not isinstance(graph, InMemoryGraphStore):
            raise HTTPException(
                status_code=409,
                detail={
                    "category": "backend_unsupported",
                    "message": "当前 Graph backend 不支持本地归档内置演示项目。",
                },
            )
        demo_graph = build_fantasy_demo_graph(locale="zh-CN")
        now = utc_now()
        archived_nodes = 0
        archived_relationships = 0
        for relation_id in demo_graph.relationships:
            relation = graph.relationships.get(relation_id)
            if relation and relation.status == "CANON":
                graph.relationships[relation_id] = relation.model_copy(
                    update={
                        "status": "DEPRECATED",
                        "updated_at": now,
                        "reviewer": "author",
                        "reviewed_at": now,
                        "rationale": "作者从工作台移除内置演示项目。",
                        "source_ref": "demo:archive",
                    }
                )
                archived_relationships += 1
        for node_id in demo_graph.nodes:
            node = graph.nodes.get(node_id)
            if node and node.status == "CANON":
                graph.nodes[node_id] = node.model_copy(
                    update={
                        "status": "DEPRECATED",
                        "updated_at": now,
                        "reviewer": "author",
                        "reviewed_at": now,
                        "rationale": "作者从工作台移除内置演示项目。",
                        "source_ref": "demo:archive",
                    }
                )
                archived_nodes += 1
        persist_graph()
        return {
            "project_id": PROJECT_ID,
            "nodes_archived": archived_nodes,
            "relationships_archived": archived_relationships,
        }

    @app.get("/projects/{project_id}/graph/query")
    def query_graph(
        project_id: str,
        source_id: str,
        hop_limit: int = 1,
        edge_labels: str | None = None,
        node_labels: str | None = None,
        statuses: str | None = None,
    ) -> dict:
        try:
            return graph_query.query_neighbors(
                project_id=project_id,
                source_id=source_id,
                hop_limit=hop_limit,
                edge_labels=_csv(edge_labels),
                node_labels=_csv(node_labels),
                statuses=_csv(statuses),  # type: ignore[arg-type]
            )
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/graph/preview")
    def project_graph_preview(project_id: str) -> dict:
        try:
            return graph_query.project_graph_preview(project_id=project_id)
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/scenes/{scene_id}")
    def get_scene(project_id: str, scene_id: str) -> dict:
        try:
            return graph_query.scene_node(project_id=project_id, scene_id=scene_id)
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.patch("/projects/{project_id}/scenes/{scene_id}")
    def update_scene(project_id: str, scene_id: str, request: SceneUpdateRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        try:
            graph_query.scene_node(project_id=project_id, scene_id=scene_id)
            properties = _scene_update_properties(request)
            if not properties:
                raise HTTPException(status_code=409, detail="没有可更新的场景字段。")
            canon_seed.validate_scene_references(
                project_id=project_id,
                properties=properties,
            )
            node = graph.update_node(
                scene_id,
                properties,
                reviewer=request.reviewer,
                rationale=request.rationale,
                source_ref=request.source_ref,
            )
            persist_graph()
            return node.model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/scenes/{scene_id}/context-pack")
    def build_context(project_id: str, scene_id: str, request: ContextRequest | None = None) -> dict:
        try:
            return context_builder.build(project_id=project_id, scene_id=scene_id,
                target_tokens=request.target_tokens if request else None).model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/scenes/{scene_id}/draft")
    def latest_draft(project_id: str, scene_id: str) -> dict:
        try:
            graph_query.scene_node(project_id=project_id, scene_id=scene_id)
            draft = draft_store.latest_for_scene(project_id, scene_id)
            return {"draft": draft.model_dump() if draft else None}
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.get("/projects/{project_id}/scenes/{scene_id}/drafts/{draft_id}")
    def get_scene_draft(project_id: str, scene_id: str, draft_id: str) -> dict:
        require_permission(AgentPermissionLevel.READ_ONLY)
        not_found = "这个项目和场景中没有找到该草稿。"
        try:
            graph_query.scene_node(project_id=project_id, scene_id=scene_id)
        except (ContractError, GraphStoreError) as exc:
            raise HTTPException(status_code=404, detail=not_found) from exc
        draft = _get_scoped_scene_draft(
            draft_store,
            project_id=project_id,
            scene_id=scene_id,
            draft_id=draft_id,
        )
        return draft.model_dump()

    @app.post("/projects/{project_id}/scenes/{scene_id}/draft")
    def write_draft(project_id: str, scene_id: str, request: DraftRequest | None = None) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        try:
            graph_query.scene_node(project_id=project_id, scene_id=scene_id)
            if request and request.text is not None:
                output_language = resolve_project_output_language(graph, project_id)
                return draft_store.create_draft(
                    project_id=project_id,
                    scene_id=scene_id,
                    content_language=output_language,
                    text=request.text,
                    summary=request.summary,
                ).model_dump()
            context_pack = context_builder.build(project_id=project_id, scene_id=scene_id)
            if (graph.get_node(project_id).properties.get("require_semantic_review")
                    or graph.get_node(scene_id).properties.get("require_semantic_review")
                    or app.state.authoring_scene_requires_review(project_id, scene_id)):
                raise ContractError("This project requires reviewed scene proposals for generated prose; use the Agent workspace.")
            preflight_scene_writer(context_pack, settings)
            return create_scene_writer(settings, draft_store).write_and_save(
                context_pack
            ).model_dump()
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    def resolve_previous_scene_input(project_id, scene_id, request=None):
        from storygraph.services.previous_scene_evidence import PreviousScenePin
        from storygraph.services.previous_scene_evidence import previous_scene_evidence, verify_previous_scene_pin
        project = graph.get_node(project_id)
        graph_query.scene_node(project_id=project_id, scene_id=scene_id)
        if (project.properties.get("require_semantic_review") or project.properties.get("longform_blueprint_id")
                or graph.get_node(scene_id).properties.get("require_semantic_review")
                or app.state.authoring_scene_requires_review(project_id, scene_id)
                or visibility_store.effective(project_id, scene_id)):
            raise ContractError("Previous excerpt input has no protected Writer grant.")
        current = draft_store.latest_for_scene(project_id, scene_id)
        if current is not None and current.text.strip():
            raise ContractError("Previous excerpt input requires an empty scene.")
        evidence, excerpt = previous_scene_evidence(graph=graph, draft_store=draft_store,
            project_id=project_id, scene_id=scene_id,
            output_language=resolve_project_output_language(graph, project_id), included=request is not None)
        if request is not None:
            pin = PreviousScenePin.model_validate(request.previous_scene_pin).model_dump()
            verify_previous_scene_pin(evidence, excerpt, pin)
        return {"previous_scene_evidence": evidence, "excerpt": excerpt, "max_chars": 1500}

    @app.get("/projects/{project_id}/scenes/{scene_id}/previous-excerpt")
    def previous_scene_excerpt(project_id: str, scene_id: str):
        require_permission(AgentPermissionLevel.READ_ONLY)
        try:
            return resolve_previous_scene_input(project_id, scene_id)
        except (ValueError, ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from None

    @app.post("/projects/{project_id}/scenes/{scene_id}/agent-discussion/preview")
    def preview_scene_prose(project_id: str, scene_id: str, request: AgentDiscussionRequest) -> dict:
        """Read-only exact protected prose request, using the generation preflight/builder."""
        require_permission(AgentPermissionLevel.READ_ONLY)
        try:
            preview_task = "revision" if request.mode in {"revise_scene", "revise_selection"} else "writing"
            selected_runtime = resolve_prose_connection(settings, preview_task, request.writer_choice)
            graph_query.scene_node(project_id=project_id, scene_id=scene_id)
            if request.mode == "discuss":
                raise ContractError("writer_visibility_preview_requires_prose_action")
            if not request.include_context_pack:
                raise ContractError("writer_visibility_context_required")
            latest = (_get_scoped_scene_draft(draft_store, project_id=project_id, scene_id=scene_id,
                      draft_id=request.included_draft_id) if request.include_latest_draft and request.included_draft_id
                      else draft_store.latest_for_scene(project_id, scene_id) if request.include_latest_draft else None)
            if request.mode == "create_scene":
                current = draft_store.latest_for_scene(project_id, scene_id)
                if current is not None and current.text.strip():
                    raise ContractError("create_scene requires an empty scene; revise the saved Draft instead.")
            pack = context_builder.build(project_id=project_id, scene_id=scene_id)
            from storygraph.services.writer_visibility import preflight_agent_prose
            view = preflight_agent_prose(pack, mode=request.mode, instruction=request.instruction,
                prose_input_grants=request.prose_input_grants, selected_start=request.selected_start,
                selected_end=request.selected_end, has_additional_sources=bool(request.source_document_ids or request.local_sources),
                allow_web_search=request.allow_web_search, base_text=request.base_text,
                selected_text=request.selected_text, latest_draft=latest)
            if request.previous_scene_pin is not None:
                previous = resolve_previous_scene_input(project_id, scene_id, request)
                return {"mode": "legacy_unisolated", "previous_scene_input": previous,
                        "model_execution": selected_runtime.model_execution,
                        "scope": "Explicit preceding excerpt only; this is not an isolated Writer preview."}
            if not view or not view.get("isolated"):
                raise ContractError("writer_visibility_edit_preview_requires_isolated_policy")
            messages = AgentDiscussionService._isolated_messages(view, request.mode,
                resolve_project_output_language(graph, project_id))
            return {"mode": "isolated", "writer_view": view, "model_execution": selected_runtime.model_execution,
                    "messages": [{"role": m.role, "content": m.content} for m in messages]}
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/scenes/{scene_id}/agent-discussion")
    def discuss_scene_with_agent(
        project_id: str,
        scene_id: str,
        request: AgentDiscussionRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        task = ("revision" if request.mode in {"revise_scene", "revise_selection"} else
                "writing" if request.mode in {"continue_scene", "create_scene"} else "discussion")
        try:
            runtime = resolve_prose_connection(settings, task, request.writer_choice)
        except ContractError as exc:
            raise _contract_http_exception(exc) from None
        _require_llm_configured(runtime)
        try:
            graph_query.scene_node(project_id=project_id, scene_id=scene_id)
            output_language = resolve_project_output_language(graph, project_id)
            previous_scene_input = (resolve_previous_scene_input(project_id, scene_id, request)
                                    if request.previous_scene_pin is not None else None)
            if request.mode == "create_scene":
                current = draft_store.latest_for_scene(project_id, scene_id)
                if current is not None and current.text.strip():
                    raise ContractError("create_scene requires an empty scene; revise the saved Draft instead.")
            if request.include_latest_draft and request.included_draft_id is not None:
                latest = _get_scoped_scene_draft(
                    draft_store,
                    project_id=project_id,
                    scene_id=scene_id,
                    draft_id=request.included_draft_id,
                )
            elif request.include_latest_draft:
                latest = draft_store.latest_for_scene(project_id, scene_id)
            else:
                latest = None
            context_pack = (
                context_builder.build(project_id=project_id, scene_id=scene_id)
                if request.include_context_pack
                else None
            )
            if request.mode in {"create_scene", "continue_scene", "revise_scene", "revise_selection"}:
                project = graph.get_node(project_id)
                protected = bool(project.properties.get("require_semantic_review") or project.properties.get("longform_blueprint_id")
                                 or graph.get_node(scene_id).properties.get("require_semantic_review")
                                 or app.state.authoring_scene_requires_review(project_id, scene_id)
                                 or visibility_store.effective(project_id, scene_id))
                if context_pack is None and protected:
                    raise ContractError("writer_visibility_context_required")
                from storygraph.services.writer_visibility import preflight_agent_prose
                preflight_agent_prose(context_pack, mode=request.mode, instruction=request.instruction,
                    prose_input_grants=request.prose_input_grants, selected_start=request.selected_start, selected_end=request.selected_end,
                    has_additional_sources=bool(request.source_document_ids or request.local_sources),
                    allow_web_search=request.allow_web_search, base_text=request.base_text,
                    selected_text=request.selected_text, latest_draft=latest)
            service = AgentDiscussionService(
                provider=create_llm_provider(runtime),
                model=runtime.llm_model,
                agent_preset=runtime.agent_preset,
                project_style=resolve_project_style(graph, project_id),
            )
            selected_source_documents = resolve_discussion_source_documents(
                project_id,
                request.source_document_ids,
            )
            inline_sources = resolve_inline_discussion_sources(request.local_sources)
            result = service.discuss(
                project_id=project_id,
                scene_id=scene_id,
                instruction=request.instruction,
                prose_input_grants=request.prose_input_grants,
                mode=request.mode,
                output_language=output_language,
                cross_language_policy=request.cross_language_policy,
                selected_text=request.selected_text,
                selected_start=request.selected_start,
                selected_end=request.selected_end,
                base_text=request.base_text,
                context_pack=context_pack,
                latest_draft=latest,
                local_sources=[
                    *selected_source_documents,
                    *inline_sources,
                ],
                allow_web_search=request.allow_web_search,
                web_search_query=request.web_search_query,
                previous_scene_input=previous_scene_input,
            )
            if previous_scene_input is not None:
                # Recheck exact source and empty target after model execution, before persistence.
                resolve_previous_scene_input(project_id, scene_id, request)
            if request.mode == "create_scene":
                result.source_refs.append(ProposalRef(
                    kind="scene_draft_baseline", ref=scene_id,
                    source_span={"draft_id": current.id if current else None, "empty": True},
                ))
            isolated_prose = request.mode != "discuss" and context_pack is not None and context_pack.writer_visibility is not None
            result_source_refs = ([ref for ref in result.source_refs if ref.kind != "writer_visibility_policy"]
                                  + [isolated_policy_ref(context_pack)] if isolated_prose else result.source_refs)
            now = utc_now()
            proposal = ProposalArtifact(
                id=new_id("proposal"),
                project_id=project_id,
                content_language=output_language,
                artifact_type=result.artifact_type,
                status="agent_revised",
                title=result.proposal_title,
                body=result.proposal_body,
                body_format=result.body_format,
                target_refs=result.target_refs,
                source_refs=result_source_refs,
                provenance=ProposalProvenance(
                    created_by="agent",
                    created_via="llm",
                    model_ref=service.model,
                    model_execution=runtime.model_execution,
                    note=localized(
                        output_language,
                        zh=(
                            "智能体对话根据作者明确选择的上下文生成了非正典提案；"
                            f"cross_language_policy={request.cross_language_policy}。"
                        ),
                        en=(
                            "Agent discussion produced a non-canon proposal from "
                            "author-selected context; "
                            f"cross_language_policy={request.cross_language_policy}."
                        ),
                    ) + (isolated_style_provenance(context_pack, service.agent_preset) if isolated_prose
                         else agent_preset_provenance(service.agent_preset)),
                ),
                version=1,
                created_at=now,
                updated_at=now,
            )
            stored = proposal_store.create(proposal)
            return {
                "proposal": stored.model_dump(),
                "reply": result.reply,
                "model_execution": runtime.model_execution,
                "web_results": [
                    {
                        "title": item.title,
                        "url": item.url,
                        "snippet": item.snippet,
                    }
                    for item in result.web_results
                ],
                "truncated_sources": result.truncated_sources,
                "replacement_applied": result.replacement_applied,
                # Preserve the existing compact configured-preset snapshot; expose its actual transport role.
                "agent_preset": agent_preset_snapshot(service.agent_preset),
                "agent_preset_role": ("configured_only" if isolated_prose else "transmitted") if service.agent_preset else "none",
                "agent_preset_transmitted": bool(service.agent_preset) and not isolated_prose,
                "output_language": output_language,
                "cross_language_policy": request.cross_language_policy,
            }
        except ProviderError as exc:
            raise HTTPException(502, detail={"category": exc.category, "message": str(exc)}) from None
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from exc

    @app.post("/projects/{project_id}/scenes/{scene_id}/check-continuity")
    def check_continuity(project_id: str, scene_id: str) -> dict:
        context_pack = context_builder.build(project_id=project_id, scene_id=scene_id)
        draft = draft_store.latest_for_scene(project_id, scene_id)
        if draft is None:
            raise HTTPException(status_code=404, detail="这个场景还没有草稿。")
        return checker.check(context_pack=context_pack, draft=draft).model_dump()

    @app.post("/projects/{project_id}/scenes/{scene_id}/extract-state")
    def extract_state(
        project_id: str,
        scene_id: str,
        request: StateExtractionRequest | None = None,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        request = request or StateExtractionRequest()
        draft = draft_store.latest_for_scene(project_id, scene_id)
        if draft is None:
            raise HTTPException(status_code=404, detail="这个场景还没有草稿。")
        output_language = resolve_project_output_language(graph, project_id)
        if draft.content_language != output_language:
            raise HTTPException(
                status_code=409,
                detail=(
                    "草稿语言快照缺失或与当前项目语言不一致；"
                    "请先由作者另存为当前项目语言的新草稿。"
                ),
            )
        candidates = extractor.extract(project_id=project_id, draft=draft)
        if request.output_target == "proposal_workspace":
            now = utc_now()
            content_language = output_language
            proposal = ProposalArtifact(
                id=new_id("proposal"),
                project_id=project_id,
                content_language=content_language,
                artifact_type="fact_draft",
                status="agent_revised",
                title=localized(
                    content_language,
                    zh=f"候选事实提案：{scene_id}",
                    en=f"Candidate fact proposal: {scene_id}",
                ),
                body=json.dumps(
                    {
                        "source_draft_id": draft.id,
                        "candidate_previews": [
                            candidate.model_dump() for candidate in candidates
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                body_format="structured_json",
                target_refs=[
                    ProposalRef(kind="scene", ref=scene_id),
                    ProposalRef(kind="draft", ref=draft.id),
                ],
                source_refs=[ProposalRef(kind="draft", ref=draft.id)],
                provenance=ProposalProvenance(
                    created_by="agent",
                    created_via="api",
                    note=localized(
                        content_language,
                        zh="状态提取已将候选事实预览写入提案库。",
                        en=(
                            "State extraction wrote CandidateFact previews to "
                            "Proposal Store."
                        ),
                    ),
                ),
                version=1,
                created_at=now,
                updated_at=now,
            )
            return {
                "proposal": proposal_store.create(proposal).model_dump(),
                "candidate_previews": [candidate.model_dump() for candidate in candidates],
                "candidates": [],
            }
        try:
            submitted = review.submit(candidates)
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"candidates": [candidate.model_dump() for candidate in submitted]}

    @app.post("/projects/{project_id}/scenes/{scene_id}/extract-document-facts")
    def extract_document_facts(
        project_id: str,
        scene_id: str,
        request: DocumentFactExtractionRequest,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        runtime = settings_for_task(settings, "extraction")
        _require_llm_configured(runtime)
        graph_query.scene_node(project_id=project_id, scene_id=scene_id)
        output_language = resolve_project_output_language(graph, project_id)
        try:
            enforce_source_language_policy(
                output_language=output_language,
                source_languages=[request.source_language],
                policy=request.cross_language_policy,
            )
            if request.source_language != output_language:
                raise ContractError(
                    "Cross-language document fact extraction cannot store raw source text "
                    "as a scene Draft; use a project-language source for this legacy route."
                )
        except ContractError as exc:
            raise _contract_http_exception(exc) from exc
        provisional_now = utc_now()
        source_draft = Draft(
            id=new_id("draft"),
            project_id=project_id,
            scene_id=scene_id,
            content_language=output_language,
            version=1,
            text=request.text,
            summary=localized(
                output_language,
                zh=f"导入资料源：{request.title}",
                en=f"Imported source: {request.title}",
            ),
            created_at=provisional_now,
            updated_at=provisional_now,
        )
        extractor_service = LLMDocumentFactExtractor(
            provider=create_llm_provider(runtime),
            model=runtime.llm_model,
            max_facts=request.max_facts,
        )
        fact_draft = extractor_service.extract(
            project_id=project_id,
            scene_id=scene_id,
            source_draft=source_draft,
            output_language=output_language,
            source_language=request.source_language,
            cross_language_policy=request.cross_language_policy,
        )
        source_draft = draft_store.create_draft(
            project_id=project_id,
            scene_id=scene_id,
            content_language=output_language,
            text=request.text,
            summary=source_draft.summary,
            draft_id=source_draft.id,
        )
        now = utc_now()
        proposal = ProposalArtifact(
            id=new_id("proposal"),
            project_id=project_id,
            content_language=output_language,
            artifact_type="fact_draft",
            status="agent_revised",
            title=localized(
                output_language,
                zh=f"资料设定提案：{request.title}",
                en=f"Source fact proposal: {request.title}",
            ),
            body=fact_draft.body,
            body_format="markdown",
            target_refs=[
                ProposalRef(kind="scene", ref=scene_id),
                ProposalRef(kind="draft", ref=source_draft.id),
            ],
            source_refs=[
                ProposalRef(kind="draft", ref=source_draft.id),
                ProposalRef(kind="import", ref=request.source_ref),
            ],
            provenance=ProposalProvenance(
                created_by="agent",
                created_via="llm",
                model_ref=runtime.llm_model,
                model_execution=runtime.model_execution,
                note=localized(
                    output_language,
                    zh=(
                        "大模型从导入资料中提取了显式候选事实标记；"
                        f"source_language={request.source_language}；"
                        f"cross_language_policy={request.cross_language_policy}；"
                        f"output_language={output_language}。"
                    ),
                    en=(
                        "LLM extracted explicit fact markers from imported source material; "
                        f"source_language={request.source_language}; "
                        f"cross_language_policy={request.cross_language_policy}; "
                        f"output_language={output_language}."
                    ),
                ),
            ),
            version=1,
            created_at=now,
            updated_at=now,
        )
        proposal = proposal_store.create(proposal)
        candidate_previews = extractor.extract_from_text(
            project_id=project_id,
            draft=source_draft,
            text=proposal.body,
            supporting_evidence=[
                EvidenceItem(
                    kind="proposal_artifact",
                    ref=proposal.id,
                    note=localized(
                        output_language,
                        zh="由导入资料生成的大模型候选事实草稿。",
                        en="LLM fact_draft generated from imported source material.",
                    ),
                )
            ],
        )
        return {
            "proposal": proposal.model_dump(),
            "source_draft": source_draft.model_dump(),
            "candidate_previews": [candidate.model_dump() for candidate in candidate_previews],
            "truncated": fact_draft.truncated,
            "source_language": request.source_language,
            "model_execution": runtime.model_execution,
            "output_language": output_language,
            "cross_language_policy": request.cross_language_policy,
        }

    @app.post("/projects/{project_id}/scenes/{scene_id}/runs/scene-generation")
    def run_scene_generation(
        project_id: str,
        scene_id: str,
        request: SceneGenerationRunRequest | None = None,
    ) -> dict:
        require_permission(AgentPermissionLevel.READ_GENERATE)
        request = request or SceneGenerationRunRequest()
        try:
            initial_pack = context_builder.build(project_id=project_id, scene_id=scene_id)
            preflight_scene_writer(initial_pack, settings)
        except (ContractError, GraphStoreError) as exc:
            raise _contract_http_exception(exc) from None
        workflow = SceneGenerationWorkflow(
            context_builder=context_builder,
            writer=create_scene_writer(settings, draft_store),
            checker=checker,
            extractor=extractor,
            workflow_store=workflow_store,
            review_service=review,
            proposal_store=proposal_store,
            runtime_kind=settings.workflow_runtime,
            checkpoint_path=str(settings.workflow_checkpoint_path),
        )
        try:
            result = workflow.run(
                project_id=project_id,
                scene_id=scene_id,
                output_target=request.output_target,
            )
        except ContractError as exc:
            raise _contract_http_exception(exc) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail={
                    "category": "workflow_failed",
                    "message": f"工作流运行失败：{exc}",
                },
            ) from exc
        finally:
            workflow.close()
        return {
            "context_pack": result.context_pack.model_dump(),
            "draft": result.draft.model_dump() if result.draft else None,
            "proposal": result.proposal.model_dump() if result.proposal else None,
            "continuity_report": (
                result.continuity_report.model_dump() if result.continuity_report else None
            ),
            "candidates": [candidate.model_dump() for candidate in result.candidates],
            "workflow_run": result.workflow_run.model_dump() if result.workflow_run else None,
        }

    @app.get("/projects/{project_id}/runs")
    def list_runs(project_id: str, status: str | None = None) -> dict:
        return {
            "runs": [
                run.model_dump()
                for run in workflow_store.list(project_id=project_id, status=status)
            ]
        }

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        try:
            return workflow_store.get(run_id).model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=404, detail="没有找到这次工作流运行。") from exc

    @app.get("/runs/{run_id}/events")
    def get_run_events(run_id: str) -> dict:
        try:
            run = workflow_store.get(run_id)
        except ContractError as exc:
            raise HTTPException(status_code=404, detail="没有找到这次工作流运行。") from exc
        return {"events": _workflow_events(run)}

    @app.post("/runs/{run_id}/resume-review")
    def resume_review(run_id: str) -> dict:
        try:
            return scene_workflow.resume_review(run_id).model_dump()
        except ContractError as exc:
            raise HTTPException(status_code=404, detail="没有找到这次工作流运行。") from exc

    @app.get("/projects/{project_id}/facts/pending")
    def pending_facts(project_id: str) -> dict:
        return {"facts": [fact.model_dump() for fact in review.pending(project_id=project_id)]}

    @app.post("/projects/{project_id}/facts/{fact_id}/accept")
    def accept_fact(project_id: str, fact_id: str, request: ReviewRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        _ensure_candidate_project(candidate_store, fact_id, project_id)
        try:
            fact = review.accept(fact_id, reviewer=request.reviewer, note=request.note)
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        persist_graph()
        return fact.model_dump()

    @app.post("/projects/{project_id}/facts/{fact_id}/edit-accept")
    def edit_accept_fact(project_id: str, fact_id: str, request: EditAcceptRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        _ensure_candidate_project(candidate_store, fact_id, project_id)
        try:
            fact = review.edit_and_accept(
                fact_id,
                reviewer=request.reviewer,
                patch_properties=request.patch_properties,
                note=request.note,
            )
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        persist_graph()
        return fact.model_dump()

    @app.post("/projects/{project_id}/facts/{fact_id}/reject")
    def reject_fact(project_id: str, fact_id: str, request: ReviewRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        _ensure_candidate_project(candidate_store, fact_id, project_id)
        try:
            fact = review.reject(fact_id, reviewer=request.reviewer, note=request.note)
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return fact.model_dump()

    @app.post("/projects/{project_id}/facts/{fact_id}/defer")
    def defer_fact(project_id: str, fact_id: str, request: ReviewRequest) -> dict:
        require_permission(AgentPermissionLevel.FULL)
        _ensure_candidate_project(candidate_store, fact_id, project_id)
        try:
            fact = review.defer(fact_id, reviewer=request.reviewer, note=request.note)
        except ContractError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return fact.model_dump()

    from apps.api.work_folder_assistance import register_work_folder_assistance

    register_work_folder_assistance(
        app, settings=settings, require_permission=require_permission,
        require_llm=_require_llm_configured,
        provider_factory=lambda runtime: create_llm_provider(runtime),
        allowed_origins=allowed_origins,
    )
    from apps.api.manuscript_routes import register_manuscript_routes
    register_manuscript_routes(
        app, graph=graph, sources=source_store, proposals=proposal_store, drafts=draft_store,
        require_permission=require_permission, promotion_lock=scene_draft_promotion_lock,
        verify_structure=_validate_project_structure_targets,
        apply_structure=lambda project, proposal, reviewer, reason, version:
            apply_project_structure_proposal_locked(project, proposal, ProposalApplyProjectStructureRequest(
                reviewer=reviewer, rationale=reason, expected_version=version,
            )),
    )
    from apps.api.authoring_routes import register_authoring_routes

    register_authoring_routes(
        app, graph=graph, settings=settings, proposal_store=proposal_store,
        draft_store=draft_store, context_builder=context_builder,
        require_permission=require_permission, require_llm=_require_llm_configured,
        provider_factory=lambda runtime: create_llm_provider(runtime),
        persist_snapshot=lambda snapshot: save_json_graph(snapshot, settings.graph_path)
        if use_persistent_stores else None,
        persistent=use_persistent_stores, review_service=review,
    )
    from apps.api.planning_run_routes import register_planning_run_routes

    register_planning_run_routes(
        app, graph=graph, settings=settings, proposals=proposal_store,
        require_permission=require_permission, require_llm=_require_llm_configured,
        provider_factory=lambda runtime: create_llm_provider(runtime),
        persist_snapshot=lambda snapshot: save_json_graph(snapshot, settings.graph_path)
        if use_persistent_stores else None,
    )
    register_writer_visibility_routes(app, graph=graph, store=visibility_store, drafts=draft_store,
        context_builder=context_builder, require_permission=require_permission)
    from apps.api.narrative_memory_routes import register_narrative_memory_routes
    from apps.api.memory_agent_routes import register_memory_agent_routes
    memory = register_narrative_memory_routes(
        app, graph=graph, drafts=draft_store, sources=source_store, require_permission=require_permission,
        path=str(settings.workspace_dir / "narrative_memory.sqlite") if use_persistent_stores else ":memory:",
        promotion_lock=scene_draft_promotion_lock,
    )
    register_memory_agent_routes(
        app, settings=settings, memory=memory, require_permission=require_permission,
        require_llm=_require_llm_configured, provider_factory=lambda runtime: create_llm_provider(runtime),
    )
    from apps.api.reference_routes import register_reference_routes
    register_reference_routes(
        app, graph=graph, drafts=draft_store, require_permission=require_permission,
        path=str(settings.workspace_dir / "references.sqlite") if use_persistent_stores else ":memory:",
    )
    from apps.api.reference_writing_routes import register_reference_writing_routes
    register_reference_writing_routes(
        app,settings=settings,graph=graph,drafts=draft_store,sources=source_store,
        proposals=proposal_store,context_builder=context_builder,visibility_store=visibility_store,
        require_permission=require_permission,require_llm=_require_llm_configured,
        provider_factory=lambda runtime:create_llm_provider(runtime),allowed_origins=allowed_origins,
    )
    from apps.api.authoring_session_routes import register_authoring_session_routes

    register_authoring_session_routes(
        app, graph=graph, settings=settings, proposals=proposal_store, drafts=draft_store,
        sources=source_store, visibility=visibility_store, context_builder=context_builder,
        require_permission=require_permission, require_llm=_require_llm_configured,
        provider_factory=lambda runtime: create_llm_provider(runtime),
        prepare_title_generator=lambda _project_id: prepare_title_call(
            settings, title_catalog, create_llm_provider,
            lambda: has_permission(agent_config.permission_level, AgentPermissionLevel.READ_GENERATE)),
        persist_snapshot=lambda snapshot: save_json_graph(snapshot, settings.graph_path)
        if use_persistent_stores else None,
    )
    return app


def _ensure_candidate_project(
    candidate_store: CandidateStore, fact_id: str, project_id: str
) -> None:
    try:
        fact = candidate_store.get(fact_id)
    except ContractError as exc:
        raise HTTPException(status_code=404, detail="没有找到这个候选事实。") from exc
    if fact.project_id != project_id:
        raise HTTPException(status_code=404, detail="这个项目中没有找到该候选事实。")


def _get_scoped_scene_draft(
    draft_store: SQLiteDraftStore,
    *,
    project_id: str,
    scene_id: str,
    draft_id: str,
) -> Draft:
    not_found = "这个项目和场景中没有找到该草稿。"
    try:
        draft = draft_store.get_draft(draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=not_found) from exc
    if draft.project_id != project_id or draft.scene_id != scene_id:
        raise HTTPException(status_code=404, detail=not_found)
    return draft


def _ensure_project_exists(graph, project_id: str):
    project = graph.get_node(project_id)
    if project.type != "Project":
        raise GraphStoreError("not_found", f"Project not found: {project_id}")
    return project


def _ensure_chapter_project(graph, *, project_id: str, chapter_id: str) -> None:
    graph.get_node(project_id)
    chapter = graph.get_node(chapter_id)
    if chapter.type != "Chapter" or chapter.properties.get("project_id") != project_id:
        raise ContractError("Chapter does not belong to the requested project.")


def _ensure_proposal_project(proposal: ProposalArtifact, project_id: str) -> None:
    if proposal.project_id != project_id:
        raise HTTPException(status_code=404, detail="这个项目中没有找到该协作草稿。")


def _ensure_proposal_promotable(
    proposal: ProposalArtifact,
    expected_version: int | None,
) -> None:
    _ensure_proposal_expected_version(proposal, expected_version)
    _ensure_proposal_accepted(proposal)


def _ensure_proposal_expected_version(
    proposal: ProposalArtifact,
    expected_version: int | None,
) -> None:
    if expected_version is not None and proposal.version != expected_version:
        raise HTTPException(
            status_code=409,
            detail=(
                "协作草稿版本已变化："
                f"期望 v{expected_version}，当前 v{proposal.version}。"
            ),
        )


def _ensure_proposal_accepted(proposal: ProposalArtifact) -> None:
    if proposal.status != "accepted":
        raise HTTPException(status_code=409, detail="只有已接受的协作草稿可以执行提升。")


def _ensure_proposal_artifact_type(
    proposal: ProposalArtifact,
    artifact_type: str,
) -> None:
    if proposal.artifact_type != artifact_type:
        raise HTTPException(
            status_code=409,
            detail=f"该操作要求协作草稿类型为 {artifact_type}。",
        )


def _proposal_target_scene_id(proposal: ProposalArtifact) -> str:
    scene_ref = next((ref.ref for ref in proposal.target_refs if ref.kind == "scene"), None)
    if not scene_ref:
        raise HTTPException(status_code=409, detail="该协作草稿缺少目标场景。")
    return scene_ref


def _ensure_proposal_scene_target(proposal: ProposalArtifact, scene_id: str) -> None:
    scene_targets = {
        normalized_ref
        for ref in proposal.target_refs
        if ref.kind == "scene" and (normalized_ref := ref.ref.strip())
    }
    if len(scene_targets) > 1:
        raise HTTPException(status_code=409, detail="该协作草稿包含多个不同的目标场景。")
    if scene_targets and scene_id not in scene_targets:
        raise HTTPException(status_code=409, detail="请求场景与协作草稿的目标场景不一致。")


def _existing_scene_draft_promotion(
    proposal: ProposalArtifact,
    *,
    project_id: str,
    scene_id: str,
    draft_store: SQLiteDraftStore,
) -> Draft | None:
    draft_refs = [ref.ref for ref in proposal.derived_refs if ref.kind == "draft"]
    if not draft_refs:
        return None
    if len(draft_refs) != 1:
        raise ContractError(
            "A scene_draft proposal must not resolve to multiple derived Draft records."
        )
    try:
        draft = draft_store.get_draft(draft_refs[0])
    except KeyError as exc:
        raise ContractError(
            "The scene_draft proposal references a derived Draft that cannot be resolved."
        ) from exc
    if draft.project_id != project_id or draft.scene_id != scene_id:
        raise ContractError(
            "The scene_draft proposal's derived Draft does not belong to its promotion target."
        )
    return draft


def _completed_scene_draft_promotion(
    *,
    proposal: ProposalArtifact | None,
    expected_draft: Draft,
    project_id: str,
    scene_id: str,
    draft_store: SQLiteDraftStore,
) -> ProposalArtifact | None:
    if proposal is None or proposal.project_id != project_id:
        return None
    try:
        stored_draft = _existing_scene_draft_promotion(
            proposal,
            project_id=project_id,
            scene_id=scene_id,
            draft_store=draft_store,
        )
    except Exception:
        return None
    if stored_draft is None or stored_draft.model_dump() != expected_draft.model_dump():
        return None
    return proposal


def _require_proposal_content_language(
    proposal: ProposalArtifact,
) -> OutputLanguage:
    if proposal.content_language is None:
        raise ContractError(
            "Legacy ProposalArtifact language is unresolved; revise its complete title "
            "and body before review, promotion, or derivation."
        )
    return proposal.content_language


def _fact_draft_candidates(
    *,
    project_id: str,
    proposal: ProposalArtifact,
    source_draft: Draft,
    extractor: RuleBasedStateExtractor,
    content_language: OutputLanguage,
) -> list[CandidateFact]:
    proposal_evidence = EvidenceItem(
        kind="proposal_artifact",
        ref=proposal.id,
        note=localized(
            content_language,
            zh="候选事实由此已接受的事实草稿提升而来。",
            en="CandidateFact promoted from this accepted fact_draft.",
        ),
    )
    if proposal.body_format == "structured_json":
        candidates = _structured_fact_draft_candidates(
            proposal=proposal,
            source_draft=source_draft,
            proposal_evidence=proposal_evidence,
        )
        strict_spans = True
    else:
        candidates = extractor.extract_from_text(
            project_id=project_id,
            draft=source_draft,
            text=proposal.body,
            supporting_evidence=[proposal_evidence],
        )
        candidates = [
            _relocate_marker_candidate_span(candidate, source_draft=source_draft)
            for candidate in candidates
        ]
        strict_spans = False

    validated = [
        _validate_fact_draft_candidate(
            candidate,
            project_id=project_id,
            source_draft=source_draft,
            strict_span=strict_spans,
        )
        for candidate in candidates
    ]
    return _deduplicate_fact_draft_candidates(validated)


def _structured_fact_draft_candidates(
    *,
    proposal: ProposalArtifact,
    source_draft: Draft,
    proposal_evidence: EvidenceItem,
) -> list[CandidateFact]:
    try:
        payload = json.loads(proposal.body)
    except json.JSONDecodeError as exc:
        raise ContractError("Structured fact_draft body must be valid JSON.") from exc
    if not isinstance(payload, dict):
        raise ContractError("Structured fact_draft body must be a JSON object.")
    payload_source_draft_id = payload.get("source_draft_id")
    if payload_source_draft_id is not None and payload_source_draft_id != source_draft.id:
        raise ContractError("Structured fact_draft source_draft_id does not match the request.")
    raw_candidates = payload.get("candidate_previews")
    if not isinstance(raw_candidates, list):
        raise ContractError("Structured fact_draft requires candidate_previews array.")

    candidates: list[CandidateFact] = []
    for index, raw_candidate in enumerate(raw_candidates):
        try:
            candidate = CandidateFact.model_validate(raw_candidate)
        except ValueError as exc:
            raise ContractError(
                f"Structured fact_draft candidate_previews[{index}] is invalid: {exc}"
            ) from exc
        evidence = list(candidate.evidence)
        if not any(
            item.kind == "proposal_artifact" and item.ref == proposal.id
            for item in evidence
        ):
            evidence.append(proposal_evidence)
        candidates.append(candidate.model_copy(update={"evidence": evidence}))
    return candidates


def _relocate_marker_candidate_span(
    candidate: CandidateFact,
    *,
    source_draft: Draft,
) -> CandidateFact:
    quote = candidate.source_span.quote
    if not quote:
        raise ContractError(f"CandidateFact {candidate.id} requires a non-empty source quote.")
    start_offset = source_draft.text.find(quote)
    if start_offset < 0:
        raise ContractError(
            f"CandidateFact {candidate.id} quote was not found in source draft {source_draft.id}."
        )
    return candidate.model_copy(
        update={
            "source_span": candidate.source_span.model_copy(
                update={
                    "start_offset": start_offset,
                    "end_offset": start_offset + len(quote),
                }
            )
        }
    )


def _validate_fact_draft_candidate(
    candidate: CandidateFact,
    *,
    project_id: str,
    source_draft: Draft,
    strict_span: bool,
) -> CandidateFact:
    if not candidate.id.strip():
        raise ContractError("CandidateFact id cannot be empty.")
    if not candidate.subject_id.strip() or not candidate.relation.strip():
        raise ContractError(f"CandidateFact {candidate.id} requires subject_id and relation.")
    if candidate.project_id != project_id:
        raise ContractError(f"CandidateFact {candidate.id} belongs to another project.")
    if candidate.source_draft_id != source_draft.id:
        raise ContractError(
            f"CandidateFact {candidate.id} source_draft_id does not match {source_draft.id}."
        )
    if candidate.source_scene_id != source_draft.scene_id:
        raise ContractError(
            f"CandidateFact {candidate.id} source_scene_id does not match its source draft."
        )
    if candidate.proposed_graph_patch.source_ref != source_draft.id:
        raise ContractError(
            f"CandidateFact {candidate.id} graph patch must cite source draft {source_draft.id}."
        )
    if (
        candidate.review.status != "pending"
        or candidate.review.reviewer is not None
        or candidate.review.reviewed_at is not None
    ):
        raise ContractError(f"CandidateFact {candidate.id} must be pending before promotion.")
    if candidate.status not in {"DRAFT_FACT", "HYPOTHESIS", "CONFLICT"}:
        raise ContractError(
            f"CandidateFact {candidate.id} has invalid pre-review status {candidate.status}."
        )

    for evidence in candidate.evidence:
        try:
            metadata = json.loads(evidence.note or "null")
        except (TypeError, ValueError):
            continue
        if isinstance(metadata, dict) and metadata.get("method") == "natural_state_extraction_v1":
            if (metadata.get("draft_version") != source_draft.version
                    or metadata.get("text_sha256") != hashlib.sha256(source_draft.text.encode()).hexdigest()):
                raise ContractError("Natural state extraction source changed; extract the saved scene again.")

    span = candidate.source_span
    if not span.quote:
        raise ContractError(f"CandidateFact {candidate.id} requires a non-empty source quote.")
    if span.start_offset >= span.end_offset or span.end_offset > len(source_draft.text):
        raise ContractError(f"CandidateFact {candidate.id} has an invalid source span.")
    source_text = source_draft.text[span.start_offset : span.end_offset]
    if source_text != span.quote:
        if strict_span and source_text.startswith(span.quote) and len(span.quote) == 200:
            candidate = candidate.model_copy(
                update={
                    "source_span": span.model_copy(
                        update={"end_offset": span.start_offset + len(span.quote)}
                    )
                }
            )
        else:
            raise ContractError(
                f"CandidateFact {candidate.id} source span does not match its quote."
            )
    return candidate


def _deduplicate_fact_draft_candidates(
    candidates: list[CandidateFact],
) -> list[CandidateFact]:
    unique: dict[str, CandidateFact] = {}
    for candidate in candidates:
        previous = unique.get(candidate.id)
        if previous is None:
            unique[candidate.id] = candidate
            continue
        if _candidate_promotion_payload(previous) != _candidate_promotion_payload(candidate):
            raise ContractError(
                f"Conflicting duplicate CandidateFact id in fact_draft: {candidate.id}"
            )
    return list(unique.values())


def _existing_fact_draft_promotion(
    *,
    proposal: ProposalArtifact,
    candidates: list[CandidateFact],
    candidate_store: CandidateStore,
) -> list[CandidateFact] | None:
    candidate_ids = {candidate.id for candidate in candidates}
    derived_ids = {
        ref.ref for ref in proposal.derived_refs if ref.kind == "candidate_fact"
    }
    unexpected_refs = derived_ids - candidate_ids
    if unexpected_refs:
        raise ContractError(
            "fact_draft derived CandidateFact refs do not match the accepted proposal body: "
            + ", ".join(sorted(unexpected_refs))
        )

    stored_by_id = {
        candidate.id: candidate
        for candidate in candidate_store.list()
        if candidate.id in candidate_ids
    }
    if derived_ids and len(stored_by_id) != len(candidate_ids):
        raise ContractError("fact_draft promotion has incomplete derived CandidateFact records.")
    if not derived_ids and not stored_by_id:
        return None
    if len(stored_by_id) != len(candidate_ids):
        raise ContractError(
            "CandidateFact id conflict would leave a partial fact_draft promotion."
        )

    ordered: list[CandidateFact] = []
    for candidate in candidates:
        stored = stored_by_id[candidate.id]
        if _candidate_promotion_payload(stored) != _candidate_promotion_payload(candidate):
            raise ContractError(f"CandidateFact id already exists with different data: {candidate.id}")
        ordered.append(stored)
    return ordered


def _candidate_promotion_payload(candidate: CandidateFact) -> dict:
    payload = candidate.model_dump()
    payload.pop("created_at", None)
    payload.pop("review", None)
    payload.pop("status", None)
    return payload


def _project_structure_from_proposal(proposal: ProposalArtifact) -> dict:
    try:
        payload = json.loads(proposal.body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=409, detail="项目结构草稿不是有效 JSON。") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=409, detail="项目结构草稿必须是 JSON object。")
    chapters = payload.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        raise HTTPException(status_code=409, detail="项目结构草稿缺少 chapters。")
    normalized_chapters = []
    for chapter in chapters:
        if not isinstance(chapter, dict):
            continue
        scenes = chapter.get("scenes")
        if not isinstance(scenes, list):
            scenes = []
        normalized_chapters.append({**chapter, "scenes": [scene for scene in scenes if isinstance(scene, dict)]})
    if not normalized_chapters:
        raise HTTPException(status_code=409, detail="项目结构草稿没有可应用的章节。")
    return {**payload, "chapters": normalized_chapters}


def _chapter_update_properties(request: ChapterUpdateRequest) -> dict:
    fields = ["title", "volume_index", "chapter_index", "summary", "purpose", "status"]
    properties: dict = {}
    explicitly_set = request.model_fields_set
    for field_name in fields:
        if field_name not in explicitly_set:
            continue
        value = getattr(request, field_name)
        if isinstance(value, str):
            value = value.strip() or None
        properties[field_name] = value
    title = properties.get("title")
    if title is None and "title" in properties:
        raise HTTPException(status_code=409, detail="章节标题不能为空。")
    return properties


def _scene_update_properties(request: SceneUpdateRequest) -> dict:
    scalar_fields = [
        "title",
        "scene_index",
        "pov_character_id",
        "location_id",
        "timeline_position",
        "goal",
        "conflict",
        "outcome",
        "emotional_turn",
        "previous_scene_id",
        "status",
    ]
    list_fields = ["required_characters", "must_include", "must_not_violate"]
    properties: dict = {}
    explicitly_set = request.model_fields_set
    for field_name in scalar_fields:
        if field_name not in explicitly_set:
            continue
        value = getattr(request, field_name)
        if isinstance(value, str):
            value = value.strip() or None
        properties[field_name] = value
    for field_name in list_fields:
        if field_name not in explicitly_set:
            continue
        value = getattr(request, field_name)
        properties[field_name] = [
            item.strip() for item in (value or []) if isinstance(item, str) and item.strip()
        ]
    if "style_constraints" in explicitly_set:
        properties["style_constraints"] = request.style_constraints or {}
    title = properties.get("title")
    if title is None and "title" in properties:
        raise HTTPException(status_code=409, detail="场景标题不能为空。")
    return properties


def _existing_project_structure_node(
    graph,
    *,
    node_id: str,
    project_id: str,
    proposal: ProposalArtifact,
    expected_type: str,
):
    try:
        node = graph.get_node(node_id, include_non_canon=True)
    except GraphStoreError as exc:
        if exc.category == "not_found":
            return None
        raise
    if (
        node.status == "CANON"
        and node.type == expected_type
        and node.properties.get("project_id") == project_id
        and node.properties.get("source_structure_proposal_id") == proposal.id
        and _structure_source_version_matches(
            node.properties.get("source_structure_proposal_version"),
            proposal.version,
        )
    ):
        return node
    raise ContractError(
        f"{expected_type} id already exists outside this project structure proposal: {node_id}"
    )


def _validate_project_structure_targets(
    graph,
    *,
    project_id: str,
    proposal: ProposalArtifact,
    outline: dict,
    output_language: str,
) -> bool:
    """Reject every predictable target conflict before the first author seed write."""
    _ensure_project_exists(graph, project_id)
    expected_nodes: set[str] = set()
    existing_nodes: set[str] = set()
    previous_scene_id: str | None = None

    def validate_node(node_id: str, node_type: str):
        if node_id in expected_nodes:
            raise ContractError("Project structure contains duplicate target IDs.")
        expected_nodes.add(node_id)
        node = _existing_project_structure_node(
            graph,
            node_id=node_id,
            project_id=project_id,
            proposal=proposal,
            expected_type=node_type,
        )
        if node is not None:
            existing_nodes.add(node_id)
        return node

    def validate_relation(source_id: str, relation_type: str, target_id: str) -> None:
        relation_id = slug_id("rel", f"{source_id}_{relation_type}_{target_id}")
        try:
            relation = graph.get_relationship(relation_id, include_non_canon=True)
        except GraphStoreError as exc:
            if exc.category != "not_found":
                raise
            if target_id in existing_nodes:
                raise ContractError("Applied project structure is missing an expected relation.")
            return
        if (
            target_id not in existing_nodes
            or relation.status != "CANON"
            or relation.type != relation_type
            or relation.source_id != source_id
            or relation.target_id != target_id
            or relation.properties.get("project_id") != project_id
        ):
            raise ContractError("Project structure relationship ID belongs to another relation.")

    for chapter_index, chapter in enumerate(outline["chapters"], start=1):
        title = _structure_text(chapter.get("title")) or localized(
            output_language, zh=f"第 {chapter_index} 章", en=f"Chapter {chapter_index}"
        )
        chapter_id = slug_id("chapter", f"{project_id}_{chapter_index}_{title}")
        validate_node(chapter_id, "Chapter")
        validate_relation(project_id, "HAS_CHAPTER", chapter_id)
        for scene_index, scene in enumerate(chapter.get("scenes", []), start=1):
            title = _structure_text(scene.get("title")) or localized(
                output_language, zh=f"场景 {scene_index}", en=f"Scene {scene_index}"
            )
            scene_id = slug_id("scene", f"{project_id}_{chapter_index}_{scene_index}_{title}")
            node = validate_node(scene_id, "Scene")
            if node is not None and (
                node.properties.get("chapter_id") != chapter_id
                or node.properties.get("previous_scene_id") != previous_scene_id
            ):
                raise ContractError("Applied project structure Scene references do not match.")
            validate_relation(chapter_id, "HAS_SCENE", scene_id)
            previous_scene_id = scene_id
    # Revalidate immutable chronology receipts, rather than requiring narrative
    # neighbors to have a world edge. Old applications retain their old receipts.
    for event in graph.event_log.list():
        payload = event.payload
        if event.operation != "create_relation" or payload.get("type") != "NEXT_SCENE":
            continue
        source, target = payload.get("source_id"), payload.get("target_id")
        creations = [e for e in graph.event_log.list() if e.operation == "create_node" and e.target == target]
        if (source in existing_nodes and target in existing_nodes and len(creations) == 1
                and event.source_ref == creations[0].source_ref
                and event.target == slug_id("rel", f"{source}_NEXT_SCENE_{target}")):
            validate_relation(source, "NEXT_SCENE", target)
    recorded_nodes = {ref.ref for ref in proposal.derived_refs if ref.kind == "graph_node"}
    return expected_nodes == existing_nodes == recorded_nodes


def _structure_source_version_matches(source_version, current_version: int) -> bool:
    try:
        version = int(source_version)
    except (TypeError, ValueError):
        return False
    return 0 < version <= current_version


def _structure_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _structure_int(value, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def _llm_is_configured(settings: StoryGraphSettings) -> bool:
    return provider_ready(settings)


def _require_llm_configured(settings: StoryGraphSettings) -> None:
    if getattr(settings, "llm_auth_mode", "api_key") == "chatgpt_plan":
        if not provider_ready(settings):
            raise HTTPException(409, detail={"category": "plan_permission_required",
                                "message": "请检查当前 ChatGPT 账号的套餐授权及所选模型。"})
        return
    missing = []
    if not settings.llm_base_url:
        missing.append("base URL")
    if not settings.llm_api_key:
        missing.append("API key")
    if not settings.llm_model:
        missing.append("model")
    if missing:
        raise HTTPException(
            status_code=409,
            detail={
                "category": "llm_not_configured",
                "message": "LLM 功能需要先配置：" + "、".join(missing),
            },
        )


def _contract_http_exception(exc: ContractError | GraphStoreError) -> HTTPException:
    if str(exc) == "writer_visibility_rule_based_unsupported":
        return HTTPException(status_code=409, detail={
            "category": "writer_visibility_rule_based_unsupported",
            "message": "当前场景已启用正文信息隔离；本地规则模板不支持此范围。请在 Agent 设置中选择 LLM 正文写作器，并先检查正文模型可见范围，再从当前场景写作入口生成。",
            "next_action": "configure_llm_writer_and_preview_scene_visibility",
        })
    if isinstance(exc, ModelOutputError):
        return HTTPException(status_code=409, detail={"category": "model_output_invalid", "message": "The model returned an invalid content format; no generated Draft was saved."})
    if isinstance(exc, GraphStoreError):
        return _graph_http_exception(exc)
    return HTTPException(status_code=409, detail={"category": "contract_error", "message": str(exc)})


def _graph_http_exception(exc: GraphStoreError) -> HTTPException:
    status_code = 404 if exc.category == "not_found" else 409
    return HTTPException(
        status_code=status_code,
        detail={"category": exc.category, "message": str(exc)},
    )


def _csv(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def _agent_settings_payload(config: AgentRuntimeConfig, settings=None) -> dict:
    response = config_response(config).model_dump()
    for profile in response["connection_profiles"]:
        if profile.get("auth_mode") == "chatgpt_plan":
            profile["account_ready"] = login_service(settings).account_ready(profile["chatgpt_account_id"])
    response["permission_descriptions"] = {
        "read_only": "只能读取 canon（正典）、草稿、协作草稿、上下文包、运行记录和待审事实。",
        "read_generate": "可读取并生成草稿、协作草稿、检查结果、候选事实和风格样本。",
        "full": "允许完整本地作者操作，包括人工初始化（seed）、协作草稿决策和 CandidateFact（候选事实）审阅决策。",
    }
    return response


def _permission_label(level: AgentPermissionLevel) -> str:
    labels = {
        AgentPermissionLevel.READ_ONLY: "仅读取",
        AgentPermissionLevel.READ_GENERATE: "可读取生成",
        AgentPermissionLevel.FULL: "完全权限",
    }
    return labels[level]


def _cors_origins() -> list[str]:
    configured = os.environ.get("STORYGRAPH_CORS_ORIGINS")
    if configured:
        return [origin.strip() for origin in configured.split(",") if origin.strip()]
    return [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://tauri.localhost",
        "https://tauri.localhost",
        "tauri://localhost",
    ]


def _workflow_events(run) -> list[dict]:
    return [
        {
            "run_id": run.id,
            "workflow_name": run.workflow_name,
            "step": step.name,
            "status": step.status,
            "started_at": step.started_at,
            "completed_at": step.completed_at,
            "artifact_refs": step.artifact_refs,
            "message": step.message,
        }
        for step in run.steps
    ]


app = create_app()
