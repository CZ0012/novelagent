import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from storygraph.core.config import StoryGraphSettings
from storygraph.core.errors import ContractError


def test_link_transfers_complete_journal_and_search_index_across_restart(tmp_path):
    settings = StoryGraphSettings(tmp_path)
    settings.graph_backend = "json"
    client = TestClient(create_app(settings))
    assert client.get("/projects").json()["projects"] == []
    original = client.post("/conversations", json={"title": "海上", "idea": "风暴中的船灯"}).json()[
        "session"
    ]
    sid, previous = original["id"], original["project_id"]
    store = client.app.state.authoring_store
    session = store.get(previous, sid, full=True)
    first = session["messages"][0]
    session["messages"] += [
        {**first, "id": f"msg_{index}", "role": "assistant", "content": f"原始回答 {index}"}
        for index in range(46)
    ]
    session["version"] += 1
    store.save(session, expected_version=session["version"] - 1)
    a, b = [
        client.post("/projects", json={"title": name, "language": "en-US"}).json()["project_id"]
        for name in ("Harbour", "Mountain")
    ]
    link = f"/conversations/{sid}/link"
    body = {"project_id": a, "expected_version": session["version"]}
    assert client.post(link, json={**body, "expected_version": 1}).status_code == 409
    store._active_turns[(previous, sid)] = "in-flight"
    assert client.post(link, json=body).status_code == 409
    store._active_turns.clear()
    response = client.post(link, json=body)
    assert response.status_code == 200, response.text
    assert client.post(link, json=body).json() == response.json()
    assert client.post(link, json={**body, "project_id": b}).status_code == 409
    with pytest.raises(ContractError):
        store.save(original, expected_version=0)
    client.close()
    client = TestClient(create_app(settings))
    assert client.get("/conversations").json()["sessions"] == []
    assert client.get(f"/conversations/{sid}").status_code >= 400
    book = f"/projects/{a}/authoring-sessions"
    assert [entry["id"] for entry in client.get(book).json()["sessions"]] == [sid]
    reopened = client.get(f"{book}/{sid}").json()["session"]
    assert reopened["title"] == original["title"] and reopened["content_language"] == "en-US"
    assert reopened["history_counts"]["messages"] == 47
    journal = client.get(f"{book}/{sid}/history?kind=messages&limit=100").json()
    assert journal["records"][::-1] == session["messages"]
    found = client.get(f"/projects/{a}/authoring-search", params={"query": "风暴"}).json()
    assert found["total_matches"] == 1
    assert client.get(f"/projects/{b}/authoring-sessions").json()["sessions"] == []
