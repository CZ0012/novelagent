"""Standalone Main conversations are durable local journals, never hidden novels."""

import json
from tests.test_api_authoring_sessions import api  # noqa: F401


def create(client, language="zh-CN"):
    response = client.post(
        "/conversations", json={"title": "独立对话", "idea": "讨论一个问题。", "language": language}
    )
    assert response.status_code == 200, response.text
    return response.json()["session"]


def test_standalone_durable_scope_no_fake_project_and_tools(api):  # noqa: F811
    client, app, provider, project, _ = api
    before = client.get("/projects").json()
    session = create(client)
    identity = session["id"]
    path = "/conversations/" + identity
    assert session["project_id"] == "__standalone_main__" and not provider.requests
    assert client.get("/projects").json() == before
    assert any(s["id"] == identity for s in client.get("/conversations").json()["sessions"])
    assert not client.get(f"/projects/{project}/authoring-sessions").json()["sessions"]
    assert client.get(f"/projects/{project}/authoring-sessions/{identity}").status_code == 409
    provider.actions = [
        {"tool": "open_workflow", "args": {"target": "work_folder"}},
        {"tool": "finish", "args": {"message": "可以打开目录。"}},
    ]
    response = client.post(path + "/turn", json={"expected_version": 1, "message": "打开目录"})
    assert response.status_code == 200, response.text
    saved = response.json()["session"]
    context = json.loads(provider.requests[0].messages[1].content)
    assert context["conversation_scope"]["kind"] == "standalone"
    assert "project_overview" not in context
    schema = provider.requests[0].messages[0].content
    assert "No Project exists" in schema
    assert client.get(path).json()["session"] == saved
    assert client.get(path + "/history").status_code == 200
    assert client.get("/projects").json() == before
    assert (
        app.state.authoring_store.get("__standalone_main__", identity)["version"]
        == saved["version"]
    )


def test_standalone_stream_and_forbidden_project_access(api):  # noqa: F811
    client, _, provider, project, _ = api
    session = create(client, "en-US")
    path = "/conversations/" + session["id"]
    # A project ID/focus cannot become authority for standalone source access.
    denied = client.post(
        path + "/turn",
        json={
            "expected_version": 1,
            "message": "Read scene",
            "navigation_context": {"scene_id": "foreign"},
        },
    )
    assert denied.status_code == 409 and not provider.requests
    provider.actions = [
        {
            "tool": "finish",
            "args": {"message": "A standalone conversation can continue without a book."},
        }
    ]
    response = client.post(
        path + "/turn/stream", json={"expected_version": 1, "message": "Discuss freely."}
    )
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[-1]["type"] == "result", events
    saved = events[-1]["result"]["session"]
    assert saved["content_language"] == "en-US"
    assert client.get(path).json()["session"] == saved
    calls = len(provider.requests)
    provider.actions = [{"tool": "inspect_canon", "args": {}}]
    denied = client.post(
        path + "/turn", json={"expected_version": saved["version"], "message": "Read project facts"}
    )
    assert denied.status_code == 409, denied.text
    assert len(provider.requests) == calls + 1
    assert client.get("/projects").json()["projects"][0]["id"] == project
    forbidden = client.post(
        "/conversations", json={"title": "Bad", "idea": "Read", "source_document_ids": ["secret"]}
    )
    assert forbidden.status_code == 422


def test_standalone_chats_never_cross_seed_notebook_or_history(api):  # noqa: F811
    client, app, provider, project, _ = api
    a = client.post("/conversations", json={"title": "A", "idea": "ONLY_CHAT_A_CANARY"}).json()[
        "session"
    ]
    b = client.post("/conversations", json={"title": "B", "idea": "只讨论自己的问题。"}).json()[
        "session"
    ]
    context_store = app.state.author_context_store
    context_store.instructions("__standalone_main__", "SHARED_NOTEBOOK_CANARY", 0)
    context_store.record(
        "__standalone_main__",
        a["id"],
        text="ONLY_MEMORY_A_CANARY",
        kind="preference",
        source_message_id=a["messages"][0]["id"],
        evidence="ONLY_CHAT_A_CANARY",
        status="active",
    )
    provider.actions = [
        {
            "tool": "finish",
            "args": {
                "message": "只回应这段独立对话。",
                "author_memories": [{"text": "UNWANTED_MEMORY"}],
            },
        }
    ]
    response = client.post(
        "/conversations/" + b["id"] + "/turn",
        json={"expected_version": 1, "message": "继续独立讨论。"},
    )
    assert response.status_code == 200, response.text
    sent = str(provider.requests)
    for forbidden in ("ONLY_CHAT_A_CANARY", "SHARED_NOTEBOOK_CANARY", "ONLY_MEMORY_A_CANARY"):
        assert forbidden not in sent
    assert len(context_store.memories("__standalone_main__")["records"]) == 1
    records = client.get("/conversations/" + b["id"] + "/history").json()["records"]
    assert "ONLY_CHAT_A_CANARY" not in str(records)
    # Same scope is insufficient: an exact foreign chat ID is still inaccessible.
    assert client.get(f"/projects/{project}/authoring-sessions/" + b["id"]).status_code == 409
