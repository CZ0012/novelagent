"""Durable standalone Main conversations; reserved local journal scope, no Graph Project."""
from typing import Literal
from fastapi import HTTPException, BackgroundTasks
from pydantic import BaseModel, ConfigDict, Field
from storygraph.core.agent_config import AgentPermissionLevel
from storygraph.core.errors import ContractError, GraphStoreError, ModelOutputError
from storygraph.services.authoring import STANDALONE_SCOPE
from storygraph.services.llm_provider import ProviderError


class StandaloneCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=500)
    idea: str = Field(min_length=1, max_length=12000)
    language: Literal["zh-CN", "en-US"] = "zh-CN"
    auto_title: bool = False


def register_standalone_conversation_routes(app, *, service, envelope, author_context, require_permission, stream_slots, prepare_title_generator=None):
    from apps.api.authoring_session_routes import AuthoringTurnRequest, AuthoringVersionRequest, AuthorTitleRequest
    project_service = service
    def service(*args, **kwargs):
        return project_service(*args, **kwargs, standalone=True)
    base = "/conversations"

    def execute(project_id, permission, operation):
        require_permission(permission)
        if project_id != STANDALONE_SCOPE:
            raise HTTPException(409, detail={"category":"authoring_standalone_scope"})
        try:
            return operation()
        except HTTPException:
            raise
        except ProviderError as exc:
            raise HTTPException(502, detail={"category":exc.category,"message":"本回合已停止；请刷新查看状态，不会自动重试。"}) from None
        except ModelOutputError:
            raise HTTPException(502, detail={"category":"authoring_invalid_model_output"}) from None
        except (ContractError, GraphStoreError, KeyError) as exc:
            category = str(exc) if str(exc).startswith("authoring_") else "authoring_scope_or_version_invalid"
            raise HTTPException(409, detail={"category":category}) from None

    def writable_session(project_id, session_id):
        session = service().get(project_id, session_id)
        if session.turn_status == "running":
            raise ContractError("authoring_turn_running")
        return session

    @app.get(base)
    def list_conversations(query: str = "", offset: int = 0, limit: int = 100):
        return execute(STANDALONE_SCOPE, AgentPermissionLevel.READ_ONLY,
            lambda: author_context.session_page(STANDALONE_SCOPE, query, offset, limit))

    @app.post(base)
    def create_conversation(request: StandaloneCreateRequest, background_tasks: BackgroundTasks):
        def operation():
            session = service().create(project_id=STANDALONE_SCOPE, content_language=request.language,
                title=request.title, idea=request.idea)
            try:
                callback = prepare_title_generator(STANDALONE_SCOPE) if request.auto_title and prepare_title_generator is not None else None
            except Exception:
                callback = None
            author_context.initialize_title(session, automatic=callback is not None)
            if callback is not None:
                background_tasks.add_task(author_context.generate_title, STANDALONE_SCOPE, session.id,
                    lambda _scope, first_message, language: callback(first_message, language),
                    lambda _scope: service().get(STANDALONE_SCOPE, session.id).content_language)
            return envelope(session)
        return execute(STANDALONE_SCOPE, AgentPermissionLevel.READ_GENERATE, operation)

    @app.get(base + "/{session_id}")
    def get_conversation(session_id: str):
        return execute(STANDALONE_SCOPE, AgentPermissionLevel.READ_ONLY,
            lambda: envelope(service().get(STANDALONE_SCOPE,session_id)))

    @app.get(base + "/{session_id}/history")
    def history(session_id: str, kind: Literal["messages","proposals"] = "messages", query: str = "", offset: int = 0, limit: int = 40):
        return execute(STANDALONE_SCOPE, AgentPermissionLevel.READ_ONLY,
            lambda: service().history(STANDALONE_SCOPE,session_id,kind=kind,query=query,offset=offset,limit=limit))

    @app.get(base + "/{session_id}/messages/{message_id}")
    def message(session_id: str, message_id: str):
        return execute(STANDALONE_SCOPE, AgentPermissionLevel.READ_ONLY,
            lambda: author_context.message(STANDALONE_SCOPE,session_id,message_id))

    @app.post(base + "/{session_id}/title")
    def rename(session_id: str, request: AuthorTitleRequest):
        return execute(STANDALONE_SCOPE, AgentPermissionLevel.READ_GENERATE,
            lambda: {"title_metadata":author_context.rename(STANDALONE_SCOPE,session_id,request.title,request.expected_version)})

    @app.post(base + "/{session_id}/turn")
    def turn(session_id: str, request: AuthoringTurnRequest):
        def operation():
            writable_session(STANDALONE_SCOPE,session_id)
            return envelope(service(True,session_id,reasoning_effort=request.reasoning_effort,
                expected_profile_id=request.expected_profile_id,expected_model=request.expected_model).turn(
                    project_id=STANDALONE_SCOPE,session_id=session_id,
                    **request.model_dump(exclude={"reasoning_effort","expected_profile_id","expected_model"})))
        return execute(STANDALONE_SCOPE,AgentPermissionLevel.READ_GENERATE,operation)

    @app.post(base + "/{session_id}/recover")
    def recover(session_id: str, request: AuthoringVersionRequest):
        return execute(STANDALONE_SCOPE,AgentPermissionLevel.READ_GENERATE,lambda:envelope(
            service().recover_turn(project_id=STANDALONE_SCOPE,session_id=session_id,**request.model_dump())))

    @app.post(base + "/{session_id}/turn/stream")
    def stream_turn(session_id: str, request: AuthoringTurnRequest):
        project_id = STANDALONE_SCOPE
        # Preflight before opening the stream; turn() still owns the exact CAS,
        # reservation, budget, language, canon and journal checks.
        svc = execute(project_id, AgentPermissionLevel.READ_GENERATE,
            lambda: (writable_session(project_id, session_id), service(True, session_id,
                reasoning_effort=request.reasoning_effort, expected_profile_id=request.expected_profile_id,
                expected_model=request.expected_model))[1])
        from apps.api.authoring_stream_response import authoring_stream_response
        return authoring_stream_response(svc=svc, stream_slots=stream_slots,
            operation=lambda: execute(project_id, AgentPermissionLevel.READ_GENERATE,
                lambda: envelope(svc.turn(project_id=project_id, session_id=session_id,
                    **request.model_dump(exclude={"reasoning_effort", "expected_profile_id", "expected_model"})))))
