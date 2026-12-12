"""Ordinary, explicit writing proposals from a reviewed reference preview."""

from fastapi import HTTPException, Query, Request
from apps.api.chatgpt_routes import require_local_plan
from apps.api.reference_trial_host import local_trial
from storygraph.core.agent_config import AgentPermissionLevel, settings_for_task
from storygraph.core.errors import ContractError, GraphStoreError, ModelOutputError
from storygraph.services.canon_snapshot import canonical_json, content_hash
from storygraph.services.graph_query import GraphQueryService
from storygraph.services.llm_provider import ProviderError
from storygraph.services.reference_context import (
    ReferenceGenerate,
    ReferenceWritingInput,
    passage_rhythm,
    prepare,
    relationship_evidence,
)
from storygraph.services.project_language import resolve_project_output_language
from storygraph.services.reference_writing import ReferenceWriter, plan_writing


def register_reference_writing_routes(
    app,
    *,
    settings,
    graph,
    drafts,
    sources,
    proposals,
    context_builder,
    visibility_store,
    require_permission,
    require_llm,
    provider_factory,
    allowed_origins,
):
    base = "/projects/{project_id}/scenes/{scene_id}/reference-writing"
    queries = GraphQueryService(graph)
    writer = ReferenceWriter(proposals)

    @app.get("/reference-writing/hosts")
    def hosts(http: Request):
        require_permission(AgentPermissionLevel.READ_ONLY)
        require_local_plan(http, allowed_origins)
        host = local_trial()
        return {
            "codex_trial": bool(host),
            "model": "gpt-6.3-astra" if host else None,
            "global_instructions": bool(host and host.instructions_digest),
        }

    def check_local(http, request):
        if request.host == "codex_trial":
            require_local_plan(http, allowed_origins)
            if (
                http.headers.get("content-type", "").split(";")[0].strip().lower()
                != "application/json"
            ):
                raise HTTPException(415, detail={"category": "chatgpt_json_required"})

    def guarded(project, scene):
        node = queries.scene_node(project_id=project, scene_id=scene)
        book = queries.get_node(project_id=project, node_id=project)
        return bool(
            book.properties.get("require_semantic_review")
            or book.properties.get("longform_blueprint_id")
            or node["properties"].get("require_semantic_review")
            or app.state.authoring_scene_requires_review(project, scene)
            or visibility_store.effective(project, scene)
        )

    def resolve(project_id, scene_id, request):
        require_permission(AgentPermissionLevel.READ_ONLY)
        return prepare(
            graph=graph,
            drafts=drafts,
            sources=sources,
            proposals=proposals,
            query_service=queries,
            memory=app.state.narrative_memory,
            references=app.state.reference_store,
            context_builder=context_builder,
            project_id=project_id,
            scene_id=scene_id,
            request=request,
            guarded=guarded,
        )

    def plan(project_id, scene_id, request):
        pack = resolve(project_id, scene_id, request)
        if request.host == "codex_trial":
            host = local_trial()
            if not host:
                raise ContractError("reference_local_host_unavailable")
            execution = {
                role: {"host": "codex_app_server_trial", "model": "gpt-6.3-astra"}
                for role in ("main", "writer")
            }
            return plan_writing(pack, request, execution, runtime_binding=host.fingerprint()), host
        runtime = {
            "main": settings_for_task(settings, "discussion"),
            "writer": settings_for_task(
                settings, "revision" if request.mode == "rewrite" else "writing"
            ),
        }
        scope = {
            k: [s.llm_base_url, s.llm_chatgpt_account_id, s.llm_json_mode]
            for k, s in runtime.items()
        }
        execution = {k: s.model_execution for k, s in runtime.items()}
        return plan_writing(
            pack, request, execution, runtime_binding=content_hash(canonical_json(scope))
        ), runtime

    def safe(operation):
        try:
            return operation()
        except ProviderError as exc:
            raise HTTPException(
                502,
                detail={
                    "category": "reference_provider_failed",
                    "outcome_known": exc.outcome_known,
                },
            ) from None
        except ModelOutputError:
            raise HTTPException(502, detail={"category": "reference_invalid_output"}) from None
        except (ContractError, GraphStoreError, KeyError, ValueError) as exc:
            code = str(exc)
            if code not in {
                "reference_protected_writer",
                "reference_index_not_ready",
                "reference_preview_stale",
                "reference_target_too_large",
                "reference_request_already_started",
                "reference_missing_style",
                "reference_intake_changed",
                "reference_intake_target",
                "reference_critical_context",
                "reference_local_host_unavailable",
            }:
                code = "reference_scope_or_version"
            raise HTTPException(409, detail={"category": code}) from None

    @app.post(base + "/preview")
    def preview(project_id: str, scene_id: str, request: ReferenceWritingInput, http: Request):
        check_local(http, request)
        return safe(lambda: plan(project_id, scene_id, request)[0].preview())

    @app.get(base + "/status")
    def status(project_id: str, scene_id: str, fingerprint: str):
        require_permission(AgentPermissionLevel.READ_ONLY)

        def read():
            queries.scene_node(project_id=project_id, scene_id=scene_id)
            return writer.runs.status(project_id, scene_id, fingerprint)

        return safe(read)

    @app.get(base + "/recent")
    def recent(project_id: str, scene_id: str):
        require_permission(AgentPermissionLevel.READ_ONLY)

        def read():
            if guarded(project_id, scene_id):
                raise ContractError("reference_protected_writer")
            return {"runs": writer.runs.recent(project_id, scene_id)}

        return safe(read)

    def review_proposal(project_id, scene_id, proposal_id, expected_version):
        """A local reread. The saved Proposal remains usable even if this check is stale."""
        require_permission(AgentPermissionLevel.READ_ONLY)
        if guarded(project_id, scene_id):
            raise ContractError("reference_protected_writer")
        proposal = proposals.get(proposal_id)
        language = resolve_project_output_language(graph, project_id)
        if (
            proposal.project_id != project_id
            or proposal.version != expected_version
            or proposal.status != "agent_revised"
            or proposal.artifact_type != "scene_draft"
            or proposal.content_language != language
            or [(r.kind, r.ref) for r in proposal.target_refs] != [("scene", scene_id)]
            or len(proposal.body) > 80000
        ):
            raise ContractError("reference_proposal_scope")
        refs = [r for r in proposal.source_refs if r.kind == "reference_writing"]
        if len(refs) != 1 or not refs[0].source_span:
            raise ContractError("reference_proposal_scope")
        fingerprint = refs[0].source_span.get("fingerprint")
        performances = writer.performances(project_id, scene_id, fingerprint, proposal_id, language)
        store = app.state.reference_store
        snapshot = store.snapshot(project_id, scene_id)
        leads = relationship_evidence(
            proposal.body, snapshot, lambda sid: drafts.latest_for_scene(project_id, sid), language
        )
        status = store.status(project_id)
        if (
            status["state"] != "ready"
            or status["revision"] != snapshot["status"]["revision"]
            or proposals.get(proposal_id).version != expected_version
            or guarded(project_id, scene_id)
        ):
            raise ContractError("reference_evidence_stale")
        return {
            "proposal_id": proposal.id,
            "version": proposal.version,
            "text_sha256": content_hash(proposal.body),
            "reference_revision": snapshot["revision"],
            "relationships": leads,
            "rhythm": passage_rhythm([proposal.body]),
            "fingerprint": fingerprint,
            "performances": performances,
            "canon": False,
        }

    @app.get(base + "/review")
    def review(
        project_id: str,
        scene_id: str,
        proposal_id: str = Query(min_length=1, max_length=200),
        expected_version: int = Query(ge=1),
    ):
        return safe(lambda: review_proposal(project_id, scene_id, proposal_id, expected_version))

    @app.post(base + "/generate")
    def generate(project_id: str, scene_id: str, request: ReferenceGenerate, http: Request):
        check_local(http, request)
        require_permission(AgentPermissionLevel.READ_GENERATE)

        def run():
            if not request.confirm:
                raise ContractError("reference_confirmation_required")
            inputs = ReferenceWritingInput.model_validate(
                request.model_dump(
                    exclude={"expected_fingerprint", "confirm", "resume_run_id", "authorize_retry"}
                )
            )
            prepared, runtime = plan(project_id, scene_id, inputs)
            if request.expected_fingerprint != prepared.fingerprint:
                raise ContractError("reference_preview_stale")

            def revalidate():
                require_permission(AgentPermissionLevel.READ_GENERATE)
                current, _ = plan(project_id, scene_id, inputs)
                if current.fingerprint != prepared.fingerprint:
                    raise ContractError("reference_preview_stale")

            if request.host == "codex_trial":
                provider = runtime.provider()
                return writer.generate(
                    prepared,
                    providers={"main": provider, "writer": provider},
                    validate=revalidate,
                    host="codex_app_server_trial",
                    resume_run_id=request.resume_run_id,
                    authorize_retry=request.authorize_retry,
                )
            for connection in runtime.values():
                require_llm(connection)
            providers = {key: provider_factory(s) for key, s in runtime.items()}
            return writer.generate(
                prepared,
                providers=providers,
                validate=revalidate,
                resume_run_id=request.resume_run_id,
                authorize_retry=request.authorize_retry,
            )

        return safe(run)

    # Host-neutral local entry point for the opt-in CLI trial; not a network route.
    app.state.prepare_reference_writing = resolve
    app.state.reference_writer = writer
    app.state.review_reference_proposal = review_proposal
