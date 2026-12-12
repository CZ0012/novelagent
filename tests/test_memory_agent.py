"""Real HTTP scope + fake provider. No manuscript, credentials or network."""

import json

import pytest

from tests.test_api_authoring_sessions import api  # noqa: F401
from tests.test_manuscript_intake import source_payload


@pytest.fixture
def book(api):  # noqa: F811
    client, app, provider, project, _ = api
    base = "/projects/" + project
    source = client.post(
        base + "/sources",
        json=source_payload(
            "第一章 客人\n旧铜铃留在窗台。\n第二章 出门\n这个细节不能传给模型。\n第三章 返家（未）\n未来正文。"
        ),
    ).json()["document"]["id"]
    path = f"{base}/sources/{source}/manuscript"
    fp = client.get(path).json()["fingerprint"]
    structure = client.post(
        path + "/structure",
        json={"fingerprint": fp, "confirm_structure": True, "reviewer": "author"},
    ).json()
    ids = structure["scene_ids"]
    assert (
        client.post(
            path + "/drafts",
            json={
                "fingerprint": fp,
                "confirm_verbatim": True,
                "expected_version": structure["applied_version"],
                "written_chapters": 2,
            },
        ).status_code
        == 200
    )
    result = client.post(
        base + "/narrative-memory/recall", json={"scene_id": ids[2], "query": "铜铃"}
    )
    assert result.status_code == 200, result.text
    hit = result.json()["evidence"][0]
    hit.update(title="INJECTED_TITLE", reasons=["INJECTED_REASON"])
    selection = {"scene_id": ids[2], "confirm": True, "evidence": [hit]}
    return client, provider, base, ids, selection


def test_isolated_memory_rank_and_exact_inputs(book):
    client, provider, base, ids, sel = book
    url = base + "/narrative-memory/rank"
    req = {**sel, "query": "来客的铃铛有什么用？"}
    for bad in [
        {"confirm": False},
        {"evidence": sel["evidence"] * 9},
        {"evidence": [{**sel["evidence"][0], "quote": "杜撰"}]},
        {"scene_id": ids[0]},
    ]:
        assert client.post(url, json={**req, **bad}).status_code in (409, 422)
    assert not provider.requests
    provider.actions = [{"ranking": [{"index": 1, "reason": "有铜铃的原文。"}]}]
    res = client.post(url, json=req)
    assert res.status_code == 200, res.text
    assert res.json()["ranking"][0]["index"] == 1
    assert len(provider.requests) == 1
    sent = json.loads(provider.requests[0].messages[-1].content)
    assert sent["passages"] == [
        {"index": 1, "quote": "旧铜铃留在窗台。\n", "kind": "draft_evidence", "other_book": False}
    ]
    assert "INJECTED" not in str(sent)
    provider.actions = [{"ranking": [{"index": 2, "reason": "无效引用。"}]}]
    assert client.post(url, json=req).status_code == 502
    assert len(provider.requests) == 2
    client.post(base + "/scenes/" + ids[0] + "/draft", json={"text": "改动了前文。"})
    assert client.post(url, json=req).status_code == 409
    assert len(provider.requests) == 2


def test_one_turn_only_selection_does_not_pin_draft_or_expand_scope(book):
    client, provider, base, ids, sel = book
    session = client.post(
        base + "/authoring-sessions", json={"title": "小客栈", "idea": "如何呼应？"}
    ).json()["session"]
    url = base + "/authoring-sessions/" + session["id"] + "/turn"
    req = {
        "expected_version": session["version"],
        "message": "如何呼应？",
        "navigation_context": {"scene_id": ids[2]},
        "memory_selection": sel,
    }
    bad = client.post(url, json={**req, "navigation_context": {"scene_id": ids[1]}})
    assert bad.status_code in (409, 422)
    assert not provider.requests
    provider.actions = [{"tool": "finish", "args": {"message": "可以安排一个回声。"}}] * 2
    res = client.post(url, json=req)
    assert res.status_code == 200, res.text
    got = json.loads(provider.requests[-1].messages[1].content)["selected_narrative_evidence"]
    assert got[0]["quote"] == sel["evidence"][0]["quote"]
    assert "INJECTED" not in str(got) and "不能传给模型" not in str(got)
    assert not res.json()["session"]["draft_pins"]
    assert "旧铜铃" not in res.text
    again = client.post(
        url, json={"message": "再想想。", "expected_version": res.json()["session"]["version"]}
    )
    assert again.status_code == 200, again.text
    assert "旧铜铃" not in str(provider.requests[-1].messages)
    assert "selected_narrative_evidence" not in provider.requests[-1].messages[1].content


def test_world_document_selection_stale_after_archive(book):
    client, provider, base, ids, _ = book
    data = {
        **source_payload("岸上的青铜钟共有三口。"),
        "relative_path": "lore.txt",
        "title": "地名志",
    }
    doc = client.post(base + "/sources", json=data).json()["document"]
    data = {"scene_id": ids[2], "query": "青铜钟", "source_document_ids": [doc["id"]]}
    hits = client.post(base + "/narrative-memory/recall", json=data).json()["evidence"]
    item = next(e for e in hits if e["kind"] == "source_document")
    req = {"scene_id": ids[2], "query": "青铜钟", "confirm": True, "evidence": [item]}
    provider.actions = [{"ranking": []}]
    assert client.post(base + "/narrative-memory/rank", json=req).status_code == 200
    assert client.post(base + "/sources/" + doc["id"] + "/archive").status_code == 200
    assert client.post(base + "/narrative-memory/rank", json=req).status_code == 409
    assert len(provider.requests) == 1
