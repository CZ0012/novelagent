"""Local, reviewed intake of an author's assembled manuscript, with no model calls."""

from dataclasses import asdict
import json

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from storygraph.core.agent_config import AgentPermissionLevel
from storygraph.core.errors import ContractError, GraphStoreError
from storygraph.core.ids import slug_id
from storygraph.core.time import utc_now
from storygraph.models.project import localized
from storygraph.models.proposal import ProposalArtifact, ProposalProvenance, ProposalRef
from storygraph.services.graph_query import GraphQueryService
from storygraph.services.manuscript_index import initial_drafts, scan_manuscript
from storygraph.services.project_language import resolve_project_output_language
from storygraph.services.project_structure_analyzer import (
    validate_project_structure_output_language,
)
from storygraph.stores.memory_graph import InMemoryGraphStore


class ReviewIndex(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewer: str = Field(min_length=1, max_length=100, pattern=r"\S")
    confirm_structure: bool


class AdoptManuscript(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_version: int = Field(ge=1)
    written_chapters: int = Field(ge=1, le=500)
    confirm_verbatim: bool


def _conflict(code="manuscript_conflict"):
    raise HTTPException(409, detail={"category": code, "message": "Check the source and outline."})


def register_manuscript_routes(
    app,
    *,
    graph,
    sources,
    proposals,
    drafts,
    require_permission,
    promotion_lock,
    apply_structure,
    verify_structure,
):
    base = "/projects/{project_id}/sources/{source_id}/manuscript"

    def run(project_id, source_id, action=None):
        require_permission(AgentPermissionLevel.FULL if action else AgentPermissionLevel.READ_ONLY)
        if not isinstance(graph, InMemoryGraphStore):
            _conflict("manuscript_backend")
        # Keep the same order as reviewed structure application and source adoption.
        with promotion_lock, graph.persistence_guard(), sources._lock, proposals._lock:
            try:
                doc = sources.get(project_id=project_id, source_id=source_id)
                if doc.language != resolve_project_output_language(graph, project_id):
                    _conflict("source_language_mismatch")
                index = scan_manuscript(doc)
                if action and index.fingerprint != action.fingerprint:
                    _conflict("source_stale")
                outline = index.outline(doc)
                validate_project_structure_output_language(
                    outline=outline, output_language=doc.language
                )
                proposal_id = "proposal_book_" + index.fingerprint[:32]
                body = json.dumps(outline, ensure_ascii=False, indent=2)
                ref = ProposalRef(
                    kind="source_document",
                    ref=source_id,
                    source_span={"manuscript_index": index.fingerprint},
                )
                try:
                    proposal = proposals.get(proposal_id)
                except ContractError:
                    proposal = None
                if proposal and (
                    proposal.project_id != project_id
                    or proposal.body != body
                    or proposal.content_language != doc.language
                    or proposal.source_refs != [ref]
                    or proposal.artifact_type != "project_structure_draft"
                    or proposal.body_format != "structured_json"
                    or proposal.status not in ("agent_revised", "accepted")
                ):
                    _conflict()
                if isinstance(action, ReviewIndex):
                    if not action.confirm_structure:
                        _conflict()
                    query = GraphQueryService(graph)
                    # Do not merge an existing book, even if chapter titles differ.
                    for kind in ("Chapter", "Scene"):
                        if any(
                            n["properties"].get("source_structure_proposal_id") != proposal_id
                            for n in query.list_project_nodes(project_id=project_id, node_type=kind)
                        ):
                            _conflict("manuscript_existing_outline")
                    reason = localized(
                        doc.language,
                        zh="作者确认本地分章目录，不含正文。",
                        en="Author approved the local chapter outline without prose.",
                    )
                    if proposal is None:
                        now = utc_now()
                        proposal = proposals.create(
                            ProposalArtifact(
                                id=proposal_id,
                                project_id=project_id,
                                content_language=doc.language,
                                artifact_type="project_structure_draft",
                                status="agent_revised",
                                title=localized(
                                    doc.language, zh="合订稿目录", en="Manuscript contents"
                                ),
                                body=body,
                                body_format="structured_json",
                                source_refs=[ref],
                                target_refs=[ProposalRef(kind="project", ref=project_id)],
                                provenance=ProposalProvenance(
                                    created_by="author", created_via="import"
                                ),
                                version=1,
                                created_at=now,
                                updated_at=now,
                            )
                        )
                    if proposal.status != "accepted":
                        proposal = proposals.review(
                            proposal_id,
                            decision="accepted",
                            reviewer=action.reviewer,
                            note=reason,
                            expected_version=proposal.version,
                        )
                    apply_structure(
                        project_id, proposal_id, action.reviewer, reason, proposal.version
                    )
                    proposal = proposals.get(proposal_id)

                applied = bool(
                    proposal
                    and proposal.status == "accepted"
                    and verify_structure(
                        graph,
                        project_id=project_id,
                        proposal=proposal,
                        outline=outline,
                        output_language=doc.language,
                    )
                )
                scene_ids = (
                    [
                        slug_id("scene", f"{project_id}_{i}_1_{ch['scenes'][0]['title']}")
                        for i, ch in enumerate(outline["chapters"], 1)
                    ]
                    if applied
                    else []
                )
                saved_count = None
                if applied:
                    with drafts._lock:
                        if isinstance(action, AdoptManuscript):
                            if (
                                not action.confirm_verbatim
                                or proposal.version != action.expected_version
                                or not 1 <= action.written_chapters <= len(index.chapters)
                            ):
                                _conflict()
                            batch = initial_drafts(
                                doc, index, scene_ids, action.written_chapters, proposal_id
                            )
                            if not batch:
                                _conflict("manuscript_empty")
                            # No binding by title alone. Check persisted order and ownership.
                            for i, scene_id in enumerate(scene_ids):
                                scene = graph.get_node(scene_id).properties
                                chapter = graph.get_node(scene["chapter_id"]).properties
                                if (
                                    chapter.get("chapter_index") != i + 1
                                    or chapter.get("title") != index.chapters[i].title
                                    or scene.get("title")
                                    != outline["chapters"][i]["scenes"][0]["title"]
                                    or scene.get("scene_index") != 1
                                ):
                                    _conflict()
                            drafts.create_initial_batch(batch)
                        for scene_id in scene_ids:
                            versions = drafts.list_versions(project_id, scene_id)
                            if versions:
                                first = versions[0].provenance or {}
                                if first.get("manuscript_index") == index.fingerprint:
                                    saved_count = first.get("written_chapters")
                                    break
                elif isinstance(action, AdoptManuscript):
                    _conflict()
                return {
                    "fingerprint": index.fingerprint,
                    "updated_at": doc.updated_at,
                    "checksum": doc.checksum_sha256,
                    "character_count": doc.character_count,
                    "preamble_chars": index.preamble_chars,
                    "chapters": [asdict(row) for row in index.chapters],
                    "suggested_written": index.written,
                    "applied_version": proposal.version if applied else None,
                    "written_chapters": saved_count,
                    "scene_ids": scene_ids,
                }
            except (ContractError, GraphStoreError, KeyError, ValueError) as exc:
                code = str(exc)
                _conflict(
                    code
                    if code
                    in {
                        "manuscript_too_many_chapters",
                        "manuscript_chapter_too_long",
                        "manuscript_unavailable",
                    }
                    else "manuscript_conflict"
                )

    @app.get(base)
    def preview_manuscript(project_id: str, source_id: str):
        return run(project_id, source_id)

    @app.post(base + "/structure")
    def confirm_manuscript_structure(project_id: str, source_id: str, request: ReviewIndex):
        return run(project_id, source_id, request)

    @app.post(base + "/drafts")
    def adopt_manuscript(project_id: str, source_id: str, request: AdoptManuscript):
        return run(project_id, source_id, request)
