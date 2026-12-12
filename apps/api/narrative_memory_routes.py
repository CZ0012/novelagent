"""Explicit local author memory endpoints; no provider calls or canon mutation."""

from contextlib import nullcontext
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from typing import Annotated, Literal
from storygraph.core.agent_config import AgentPermissionLevel
from storygraph.core.errors import ContractError, GraphStoreError
from storygraph.services.narrative_memory import NarrativeMemoryService


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


Identifier = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
Term = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]


class DraftPin(Body):
    scene_id: Identifier
    draft_id: Identifier
    version: int = Field(ge=1)
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Recall(Body):
    other_limit: int = Field(default=0, ge=0, le=3)
    saved_draft: DraftPin | None = None
    scene_id: str = Field(min_length=1, max_length=200)
    query: str = Field(default="", max_length=4000)
    limit: int = Field(default=12, ge=1, le=30)
    terms: list[Term] = Field(default_factory=list, max_length=30)
    shared_grant_ids: list[Identifier] = Field(default_factory=list, max_length=20)
    source_document_ids: list[Identifier] = Field(default_factory=list, max_length=30)


class Hook(Body):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    scene_id: Identifier | None = None
    entity_ids: list[Identifier] = Field(default_factory=list, max_length=30)
    trigger_terms: list[Term] = Field(default_factory=list, max_length=30)
    status: Literal["open", "paid_off", "abandoned"] = "open"
    evidence_refs: list[DraftPin] = Field(default_factory=list, max_length=30)


class Grant(Body):
    target_project_id: str = Field(min_length=1, max_length=200)
    scene_ids: list[Identifier] = Field(default_factory=list, max_length=30)
    source_document_ids: list[Identifier] = Field(default_factory=list, max_length=30)
    rationale: str = Field(min_length=1, max_length=2000)
    confirm: bool


class UpdateHook(Body):
    expected_version: int = Field(ge=1)
    hook: Hook


class Impact(Body):
    scene_id: str
    max_hops: int = Field(default=4, ge=1, le=8)


def register_narrative_memory_routes(
    app, *, graph, drafts, require_permission, path=":memory:", promotion_lock=None, sources=None
):
    service = NarrativeMemoryService(graph, drafts, path, sources=sources)
    app.state.narrative_memory = service
    base = "/projects/{project_id}/narrative-memory"

    def run(project_id, operation, write=False):
        require_permission(AgentPermissionLevel.FULL if write else AgentPermissionLevel.READ_ONLY)
        with promotion_lock if promotion_lock is not None else nullcontext():
            try:
                return operation()
            except (ContractError, GraphStoreError) as exc:
                raise HTTPException(
                    409, detail={"category": "narrative_memory_conflict", "message": str(exc)}
                ) from exc

    @app.get(base)
    def overview(project_id: str):
        return run(project_id, lambda: service.overview(project_id))

    @app.post(base + "/recall")
    def recall(project_id: str, body: Recall):
        return run(project_id, lambda: service.recall(project_id, **body.model_dump()))

    @app.post(base + "/hooks")
    def save_hook(project_id: str, body: Hook):
        return run(project_id, lambda: service.save_hook(project_id, body.model_dump()), True)

    @app.delete(base + "/hooks/{hook_id}")
    def delete_hook(project_id: str, hook_id: str):
        return run(project_id, lambda: service.delete_hook(project_id, hook_id), True)

    @app.put(base + "/hooks/{hook_id}")
    def update_hook(project_id: str, hook_id: str, body: UpdateHook):
        return run(
            project_id,
            lambda: service.update_hook(
                project_id, hook_id, body.expected_version, body.hook.model_dump()
            ),
            True,
        )

    @app.post(base + "/grants")
    def grant(project_id: str, body: Grant):
        return run(project_id, lambda: service.grant(project_id, body.model_dump()), True)

    @app.delete(base + "/grants/{grant_id}")
    def revoke(project_id: str, grant_id: str):
        return run(project_id, lambda: service.revoke(project_id, grant_id), True)

    @app.post(base + "/impact")
    def impact(project_id: str, body: Impact):
        return run(project_id, lambda: service.impact(project_id, **body.model_dump()))

    return service
