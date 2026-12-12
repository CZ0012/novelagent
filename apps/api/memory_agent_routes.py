"""Explicit opt-in dispatch for the isolated narrative memory reader."""

from fastapi import HTTPException
from storygraph.core.agent_config import AgentPermissionLevel, settings_for_task
from storygraph.core.errors import ContractError, GraphStoreError
from storygraph.services.memory_agent import RankRequest, rank_evidence
from storygraph.services.project_language import resolve_project_output_language


def register_memory_agent_routes(
    app, *, settings, memory, require_permission, require_llm, provider_factory
):
    @app.post("/projects/{project_id}/narrative-memory/rank")
    def rank(project_id: str, request: RankRequest):
        require_permission(AgentPermissionLevel.READ_GENERATE)

        def selected():
            try:
                return request.resolve(memory, project_id, request.scene_id)
            except (ContractError, GraphStoreError, KeyError, ValueError):
                raise HTTPException(
                    409, detail={"category": "narrative_memory_selection_stale"}
                ) from None

        evidence = selected()
        language = resolve_project_output_language(memory.graph, project_id)
        runtime = settings_for_task(settings, "discussion")
        require_llm(runtime)
        try:
            result = rank_evidence(
                provider_factory(runtime), runtime.llm_model, language, request.query, evidence
            )
        except Exception:
            # No raw model/transport content, no automatic retry, no alternative provider.
            raise HTTPException(502, detail={"category": "narrative_memory_rank_failed"}) from None
        require_permission(AgentPermissionLevel.READ_GENERATE)
        if evidence != selected():
            raise HTTPException(409, detail={"category": "narrative_memory_selection_stale"})
        return {**result, "model_execution": runtime.model_execution, "canon": False}
