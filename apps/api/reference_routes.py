"""Author-only exact manuscript reference queries and explicit local corrections."""

from fastapi import HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from storygraph.core.agent_config import AgentPermissionLevel
from storygraph.core.errors import ContractError, GraphStoreError
from storygraph.services.reference_store import ReferenceStoreService


class AliasCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: int = Field(ge=0)
    name: str = Field(min_length=1, max_length=100)
    character_id: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list, max_length=30)


class AttributionCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    before_scene_id: str | None = Field(default=None, min_length=1, max_length=200)
    expected_version: int = Field(ge=0)
    character_id: str | None = None
    addressee_id: str | None = None


def register_reference_routes(app, *, graph, drafts, require_permission, path=":memory:"):
    service = ReferenceStoreService(graph, drafts, path)
    app.state.reference_store = service
    base = "/projects/{project_id}/references"

    def run(operation, write=False):
        require_permission(AgentPermissionLevel.FULL if write else AgentPermissionLevel.READ_ONLY)
        try:
            return operation()
        except (ContractError, GraphStoreError, KeyError) as exc:
            raise HTTPException(
                409,
                detail={
                    "category": "reference_conflict",
                    "message": str(exc)
                    if isinstance(exc, ContractError)
                    else "Reference is unavailable.",
                },
            ) from exc

    @app.get(base)
    def status(project_id: str):
        return run(lambda: service.status(project_id))

    @app.post(base + "/refresh")
    def refresh(project_id: str):
        # Rebuilding a disposable local index grants no novel write permission.
        return run(lambda: service.refresh(project_id))

    @app.get(base + "/characters")
    def characters(
        project_id: str,
        before_scene_id: str | None = Query(default=None, min_length=1, max_length=200),
    ):
        def operation():
            snapshot = service.snapshot(project_id, before_scene_id)
            return {
                "characters": snapshot["characters"],
                "status": snapshot["status"],
                "revision": snapshot["revision"],
            }

        return run(operation)

    @app.get(base + "/usages")
    def usages(
        project_id: str,
        before_scene_id: str | None = Query(default=None, min_length=1, max_length=200),
        character_id: str | None = Query(default=None, max_length=200),
        kind: Literal["speech", "action", "mention", "recipient"] | None = None,
        query: str = Query(default="", max_length=1000),
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=40, ge=1, le=100),
    ):
        def operation():
            snapshot = service.snapshot(project_id, before_scene_id)
            rows = [
                r
                for r in snapshot["usages"]
                if (
                    not character_id
                    or character_id
                    in [r.get("character_id"), r.get("addressee_id"), *r.get("candidate_ids", [])]
                )
                and (
                    not kind
                    or r["kind"] == kind
                    or kind == "recipient"
                    and r.get("addressee_id")
                    and (not character_id or r["addressee_id"] == character_id)
                )
                and (not query or query.casefold() in r["quote"].casefold())
            ]
            stop = offset + limit
            return {
                "usages": rows[offset:stop],
                "total_matches": len(rows),
                "offset": offset,
                "more": stop < len(rows),
                "next_offset": stop if stop < len(rows) else None,
                "status": snapshot["status"],
                "revision": snapshot["revision"],
            }

        return run(operation)

    @app.put(base + "/aliases")
    def aliases(project_id: str, body: AliasCorrection):
        return run(lambda: {"character": service.save_alias(project_id, **body.model_dump())}, True)

    @app.patch(base + "/usages/{usage_id}")
    def attribution(project_id: str, usage_id: str, body: AttributionCorrection):
        return run(
            lambda: {
                "correction": service.correct_attribution(project_id, usage_id, **body.model_dump())
            },
            True,
        )

    return service
