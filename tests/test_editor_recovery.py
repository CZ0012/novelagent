from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.editor_recovery_routes import register_editor_recovery_routes
from storygraph.core.config import StoryGraphSettings
from storygraph.core.errors import ContractError


class Scenes:
    def scene_node(self, *, project_id, scene_id):
        if project_id != "book" or scene_id not in {"one", "two"}:
            raise ContractError("missing scene")


def client(root):
    app = FastAPI()
    register_editor_recovery_routes(
        app,
        settings=StoryGraphSettings(root),
        graph_query=Scenes(),
        require_permission=lambda _: None,
    )
    return TestClient(app)


def test_recovery_restart_scope_and_explicit_clear(tmp_path):
    api = client(tmp_path / "a")
    url = "/projects/book/scenes/one/editor-recovery"
    workspace = api.get(url).json()["workspace_id"]
    payload = dict(
        workspace_id=workspace,
        base_draft_id="draft-old",
        base_version=3,
        text="unsaved synthetic prose",
        summary="unsaved summary",
    )
    assert api.post(url, json=payload).status_code == 200
    restarted = client(tmp_path / "a")
    cached = restarted.get(url).json()["recovery"]
    assert cached["text"] == payload["text"]
    assert cached["summary"] == payload["summary"]
    assert cached["base_draft_id"] == "draft-old"
    assert cached["base_version"] == 3
    assert api.get(url.replace("/one/", "/two/")).json()["recovery"] is None
    other = client(tmp_path / "b")
    assert other.get(url).json()["recovery"] is None
    assert other.post(url, json=payload).status_code == 409
    assert api.post(url, json={**payload, "clear": True}).status_code == 200
    assert restarted.get(url).json()["recovery"] is None
    assert not (tmp_path / "a" / "drafts.sqlite").exists()
    assert not (tmp_path / "a" / "graph.json").exists()


def test_recovery_rejects_foreign_scene_and_unknown_fields(tmp_path):
    api = client(tmp_path)
    assert api.get("/projects/foreign/scenes/one/editor-recovery").status_code == 404
    assert (
        api.post(
            "/projects/book/scenes/one/editor-recovery",
            json={"workspace_id": "bad", "text": "x", "summary": "", "extra": "no"},
        ).status_code
        == 422
    )


def test_demo_cache_is_memory_only_and_write_needs_permission(tmp_path):
    from fastapi import HTTPException
    from storygraph.core.agent_config import AgentPermissionLevel

    app = FastAPI()

    def permission(level):
        if level == AgentPermissionLevel.READ_GENERATE:
            raise HTTPException(403, "read only")

    register_editor_recovery_routes(
        app, settings=None, graph_query=Scenes(), require_permission=permission
    )
    api = TestClient(app)
    url = "/projects/book/scenes/one/editor-recovery"
    workspace = api.get(url).json()["workspace_id"]
    assert api.post(url, json=dict(workspace_id=workspace, text="x", summary="")).status_code == 403
