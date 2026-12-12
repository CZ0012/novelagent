"""Independent synthetic HTTP checks; no provider transport or author data."""

import json

import pytest
from fastapi.testclient import TestClient

from apps.api import main
from storygraph.core.config import StoryGraphSettings
from storygraph.services.canon_snapshot import content_hash
from storygraph.services.llm_provider import LLMResponse, ProviderError
from storygraph.services.text_span import utf16_span
from test_manuscript_intake import adopt, base, import_book, review


class ScriptedWritingProvider:
    def __init__(self):
        self.requests = []
        self.stages = []
        self.fail_at = None
        self.on_call = None
        self.actor_override = None
        self.writer_override = None

    def generate(self, request):
        index = len(self.requests)
        self.requests.append(request)
        system = request.messages[0].content
        if "planning Main Agent" in system:
            stage = "main"
            value = {
                "viewpoint": "第三人称有限视角",
                "emotional_sequence": ["担忧", "克制"],
                "changes": ["保留两人的选择"],
                "continuity": ["保持原稿结局"],
                "style": ["具体而简练"],
            }
        elif "ONE fictional character" in system:
            stage = "actor"
            value = {
                "intention": "先确认对方是否安全",
                "withheld": "不愿透露担忧",
                "response": "没有立即回答",
                "gesture": "扶住门框",
                "line": "再等一会儿。",
            }
            if self.actor_override:
                value = self.actor_override
        else:
            assert "sole prose Writer" in system
            stage = "writer"
            value = "林舟停在窗边，等苏晴将绷带系好。\n\n“先别动。”她按住他抬起的手。他没有再争辩，只把椅子往门旁挪了半尺。"
        self.stages.append(stage)
        if stage == "writer" and self.writer_override:
            value = self.writer_override
        if self.on_call:
            self.on_call(index, request)
        if self.fail_at == index:
            raise ProviderError("connection_error", outcome_known=False)
        return LLMResponse(value if stage == "writer" else json.dumps(value, ensure_ascii=False))


@pytest.fixture
def writing(tmp_path, monkeypatch):
    settings = StoryGraphSettings(tmp_path)
    settings.graph_backend = "json"
    settings.graph_backend_explicit = True
    settings.llm_base_url = "https://synthetic.invalid/v1"
    settings.llm_api_key = "fixture-only-not-a-real-key"
    settings.llm_model = "offline-fixture-model"
    settings.scene_writer = "llm"
    provider = ScriptedWritingProvider()
    factories = []

    def factory(runtime):
        factories.append(runtime.resolved_task)
        return provider

    monkeypatch.setattr(main, "create_llm_provider", factory)
    app = main.create_app(settings)
    client = TestClient(app)
    project = client.post(
        "/projects", json={"title": "独立引用写作合成测试", "language": "zh-CN"}
    ).json()["project_id"]
    source = import_book(
        client,
        project,
        "第一章 雨窗\n😀林舟说：“林舟独有甲句，先把窗户关上。”\n"
        "苏晴说：“苏晴独有乙句，我想再等一会儿。”\n林舟扶住窗框。\n"
        "第二章 旧约\n林舟说：“林舟独有甲句，我会按时回来。”\n"
        "苏晴说：“苏晴独有乙句，伤口没好就别乱动。”\n苏晴检查绷带。\n"
        "第三章 门前\n林舟和苏晴停在门前。原稿私有标记TARGET_RAW_ONLY。\n"
        "第四章 未到\n未来私有标记FUTURE_SOURCE_ONLY不得进入先前写作。\n",
    )
    url = base(project, source)
    approved = review(client, url, client.get(url).json())
    assert adopt(client, url, approved, 3).status_code == 200
    scenes = approved["scene_ids"]
    assert (
        client.put(
            f"/projects/{project}/author-context",
            json={"expected_version": 0, "instructions": "作者笔记私有标记AUTHOR_NOTE_ONLY"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/projects/{project}/authoring-sessions",
            json={"title": "隐藏讨论", "idea": "作者聊天私有标记AUTHOR_CHAT_ONLY"},
        ).status_code
        == 200
    )
    hidden = import_book(client, project, "未选择资料私有标记HIDDEN_DOCUMENT_ONLY。")
    assert hidden != source
    assert client.post(f"/projects/{project}/references/refresh").status_code == 200
    target = client.get(f"/projects/{project}/scenes/{scenes[2]}/draft").json()["draft"]
    body = {
        "instruction": "作者指令私有标记AUTHOR_INSTRUCTION_ONLY：保留林舟和苏晴的选择，重写门前场景。",
        "mode": "rewrite",
        "expected_current_draft_id": target["id"],
        "style_scene_ids": scenes[:2],
        "separate_actors": True,
    }
    state = {
        "client": client,
        "app": app,
        "provider": provider,
        "project": project,
        "source": source,
        "hidden": hidden,
        "scenes": scenes,
        "body": body,
        "factories": factories,
        "settings": settings,
    }
    yield state
    app.state.reference_store.close()


def route(state, scene=None):
    return f"/projects/{state['project']}/scenes/{scene or state['scenes'][2]}/reference-writing"


def preview(state, **changes):
    response = state["client"].post(route(state) + "/preview", json={**state["body"], **changes})
    assert response.status_code == 200, response.text
    return response.json()


def generate(state, plan, **changes):
    return state["client"].post(
        route(state) + "/generate",
        json={
            **state["body"],
            "expected_fingerprint": plan["fingerprint"],
            "confirm": True,
            **changes,
        },
    )


def test_preview_exact_pins_actor_isolation_and_no_dispatch(writing):
    state = writing
    plan = preview(state)
    assert not state["provider"].requests and not state["factories"]
    assert len(plan["actors"]) == 2 and plan["calls"] == 4
    assert {r["scene_id"] for r in plan["rhythm_sources"]} == set(state["scenes"][:2])
    assert plan["style_rhythm"]["paragraphs"] == 6
    assert not preview(state, style_scene_ids=[])["style_rhythm"]
    drafts = state["app"].state.reference_store.drafts
    for row in [
        *plan["style_examples"],
        *plan["references"],
        *(u for actor in plan["actors"] for u in actor["examples"]),
    ]:
        draft = drafts.get_draft(row["draft_id"])
        assert row["version"] == draft.version
        assert row["text_sha256"] == content_hash(draft.text)
        assert row["scene_id"] in state["scenes"][:2]
        utf16_span(draft.text, row["start"], row["end"], row["quote"])
    for actor, messages in zip(plan["actors"], plan["messages"]["actors"], strict=True):
        payload = json.loads(messages[-1]["content"])
        assert set(payload) == {"character", "situation_cues", "examples"}
        assert payload["character"] == actor["name"]
        serialized = json.dumps(payload, ensure_ascii=False)
        opposite = "苏晴独有乙句" if actor["name"] == "林舟" else "林舟独有甲句"
        assert opposite not in serialized
        for canary in (
            "TARGET_RAW_ONLY",
            "AUTHOR_INSTRUCTION_ONLY",
            "AUTHOR_NOTE_ONLY",
            "AUTHOR_CHAT_ONLY",
            "HIDDEN_DOCUMENT_ONLY",
            "FUTURE_SOURCE_ONLY",
        ):
            assert canary not in serialized
    all_messages = json.dumps(plan["messages"], ensure_ascii=False)
    assert "TARGET_RAW_ONLY" in all_messages and "AUTHOR_INSTRUCTION_ONLY" in all_messages
    for canary in (
        "AUTHOR_NOTE_ONLY",
        "AUTHOR_CHAT_ONLY",
        "HIDDEN_DOCUMENT_ONLY",
        "FUTURE_SOURCE_ONLY",
    ):
        assert canary not in all_messages


def test_confirmed_main_actors_writer_creates_only_pending_proposal(writing):
    state = writing
    client, project = state["client"], state["project"]
    before_graph = client.get(f"/projects/{project}/graph/preview").json()
    before_facts = client.get(f"/projects/{project}/facts/pending").json()
    before_draft = client.get(f"/projects/{project}/scenes/{state['scenes'][2]}/draft").json()
    plan = preview(state)
    response = generate(state, plan)
    assert response.status_code == 200, response.text
    value = response.json()
    assert state["provider"].stages == ["main", "actor", "actor", "writer"]
    assert value["calls"] == plan["calls"] == len(value["receipts"])
    proposal = value["proposal"]
    assert proposal["artifact_type"] == "scene_draft" and proposal["status"] == "agent_revised"
    assert proposal["review_decision"]["status"] == "none"
    params = {"proposal_id": proposal["id"], "expected_version": proposal["version"]}
    reread = client.get(route(state) + "/review", params=params).json()
    assert reread["fingerprint"] == plan["fingerprint"]
    assert reread["performances"] == [row["options"] for row in value["performances"]]
    assert reread["rhythm"]["paragraphs"] == 2
    assert "writer" not in reread and "messages" not in reread
    recent = client.get(route(state) + "/recent").json()["runs"]
    assert len(recent) == 1 and recent[0]["fingerprint"] == plan["fingerprint"]
    assert recent[0]["rhythm"] == plan["style_rhythm"]
    assert recent[0]["names"] == [a["name"] for a in plan["actors"]]
    assert set(recent[0]["receipts"][0]) == {"stage", "status", "model"}
    assert client.get(route(state, state["scenes"][1]) + "/recent").json()["runs"] == []
    for forbidden in ("TARGET_RAW_ONLY", "AUTHOR_INSTRUCTION_ONLY", "苏晴独有乙句", "input_hash"):
        assert forbidden not in str(recent)
    assert client.get(f"/projects/{project}/graph/preview").json() == before_graph
    assert client.get(f"/projects/{project}/facts/pending").json() == before_facts
    assert (
        client.get(f"/projects/{project}/scenes/{state['scenes'][2]}/draft").json() == before_draft
    )
    assert any(r["kind"] == "reference_writing" for r in proposal["source_refs"])
    source_draft = next(r for r in proposal["source_refs"] if r["kind"] == "draft")
    assert source_draft["ref"] == before_draft["draft"]["id"]
    assert source_draft["source_span"] == {
        "version": before_draft["draft"]["version"],
        "text_sha256": content_hash(before_draft["draft"]["text"]),
    }
    for request in state["provider"].requests[1:3]:
        assert "editorial_suggestions_not_canon" not in request.messages[-1].content
        assert "independent_performances_not_canon" not in request.messages[-1].content
    writer_extra = json.loads(state["provider"].requests[-1].messages[-1].content)
    assert set(writer_extra) == {
        "editorial_suggestions_not_canon",
        "independent_performances_not_canon",
    }
    replay = generate(state, plan)
    assert replay.status_code == 409
    assert replay.json()["detail"]["category"] == "reference_request_already_started"
    assert len(state["provider"].requests) == 4


def test_opt_out_skips_actor_calls_and_unconfirmed_never_dispatches(writing):
    state = writing
    state["body"]["separate_actors"] = False
    plan = preview(state)
    assert plan["calls"] == 2 and plan["messages"]["actors"] == []
    response = generate(state, plan, confirm=False)
    assert response.status_code == 409 and not state["provider"].requests
    response = generate(state, plan)
    assert response.status_code == 200, response.text
    assert state["provider"].stages == ["main", "writer"]


def test_disabled_generation_and_protected_scope_fail_before_provider(writing):
    state = writing
    plan = preview(state)
    response = state["client"].put("/settings/agent", json={"permission_level": "read_only"})
    assert response.status_code == 200
    assert generate(state, plan).status_code == 403
    assert not state["provider"].requests
    assert (
        state["client"].put("/settings/agent", json={"permission_level": "full"}).status_code == 200
    )
    graph = state["app"].state.reference_store.graph
    node = graph.nodes[state["scenes"][2]]
    graph.nodes[node.id] = node.model_copy(
        update={"properties": {**node.properties, "require_semantic_review": True}}
    )
    response = state["client"].post(route(state) + "/preview", json=state["body"])
    assert response.status_code == 409
    assert response.json()["detail"]["category"] == "reference_protected_writer"
    assert generate(state, plan).status_code == 409
    assert not state["provider"].requests


def test_wrong_future_style_source_and_current_draft_are_rejected(writing):
    state = writing
    for changes in (
        {"style_scene_ids": [state["scenes"][3]]},
        {"expected_current_draft_id": "foreign-draft"},
        {"source_document_id": state["hidden"]},
    ):
        response = state["client"].post(
            route(state) + "/preview", json={**state["body"], **changes}
        )
        assert response.status_code == 409
    blank = {
        **state["body"],
        "expected_current_draft_id": None,
        "source_document_id": state["hidden"],
    }
    response = state["client"].post(route(state, state["scenes"][3]) + "/preview", json=blank)
    assert response.status_code == 409
    foreign_project = (
        state["client"]
        .post("/projects", json={"title": "外部合成项目", "language": "zh-CN"})
        .json()["project_id"]
    )
    foreign_source = import_book(state["client"], foreign_project, "第一章 外部\n跨书正文。")
    response = state["client"].post(
        route(state, state["scenes"][3]) + "/preview",
        json={**blank, "source_document_id": foreign_source},
    )
    assert response.status_code == 409
    assert not state["provider"].requests


def test_saved_revision_after_preview_is_stale_even_when_draft_id_unchanged(writing):
    state = writing
    plan = preview(state)
    store = state["app"].state.reference_store
    draft = store.drafts.latest_for_scene(state["project"], state["scenes"][2])
    store.drafts.update_draft(draft.id, text=draft.text + "作者新增一段。")
    assert generate(state, plan).status_code == 409
    store.refresh(state["project"])
    response = generate(state, plan)
    assert (
        response.status_code == 409
        and response.json()["detail"]["category"] == "reference_preview_stale"
    )
    assert not state["provider"].requests


def test_after_main_provider_failure_has_no_fallback_or_same_request_redispatch(writing):
    state = writing
    plan = preview(state)
    state["provider"].fail_at = 1
    response = generate(state, plan)
    assert response.status_code == 502
    assert response.json()["detail"] == {
        "category": "reference_provider_failed",
        "outcome_known": False,
    }
    assert state["provider"].stages == ["main", "actor"]
    response = generate(state, plan)
    assert response.status_code == 409
    assert response.json()["detail"]["category"] == "reference_request_already_started"
    assert state["provider"].stages == ["main", "actor"]


def test_mid_run_saved_change_stops_before_any_actor_or_writer(writing):
    state = writing
    plan = preview(state)

    def change_after_main(index, request):
        if index == 0:
            store = state["app"].state.reference_store
            draft = store.drafts.latest_for_scene(state["project"], state["scenes"][0])
            store.drafts.update_draft(draft.id, text=draft.text + "历史正文发生修改。")

    state["provider"].on_call = change_after_main
    response = generate(state, plan)
    assert response.status_code == 409
    assert state["provider"].stages == ["main"]


def test_exact_reviewed_source_chapter_can_rewrite_but_blank_create_keeps_gate(writing):
    state = writing
    client = state["client"]
    url = route(state, state["scenes"][3])
    body = {
        **state["body"],
        "expected_current_draft_id": None,
        "source_document_id": state["source"],
    }
    response = client.post(url + "/preview", json=body)
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan["target"]["kind"] == "source_document"
    assert plan["target"]["source_document_id"] == state["source"]
    assert "FUTURE_SOURCE_ONLY" in plan["target"]["text"]
    assert "TARGET_RAW_ONLY" not in plan["target"]["text"]
    assert all(
        "FUTURE_SOURCE_ONLY" not in json.dumps(m, ensure_ascii=False)
        for m in plan["messages"]["actors"]
    )
    blank = {**state["body"], "mode": "create", "expected_current_draft_id": None}
    response = client.post(url + "/preview", json=blank)
    assert response.status_code == 409
    assert response.json()["detail"]["category"] == "reference_critical_context"
    assert not state["provider"].requests


def test_actor_claims_are_isolated_suggestions_and_never_canon(writing):
    state = writing
    client, project = state["client"], state["project"]
    before = client.get(f"/projects/{project}/graph/preview").json()
    state["provider"].actor_override = {
        "intention": "想要得到答复",
        "withheld": "未经证实的他人秘密——月下遗嘱",
        "response": "沉默片刻",
        "gesture": "握住窗框",
        "line": "先等等。",
    }
    response = generate(state, preview(state))
    assert response.status_code == 200, response.text
    requests = state["provider"].requests
    for actor in requests[1:3]:
        assert "月下遗嘱" not in json.dumps([m.content for m in actor.messages], ensure_ascii=False)
    extra = json.loads(requests[-1].messages[-1].content)
    assert "月下遗嘱" in json.dumps(extra["independent_performances_not_canon"], ensure_ascii=False)
    assert client.get(f"/projects/{project}/graph/preview").json() == before
    assert response.json()["proposal"]["review_decision"]["status"] == "none"


def test_invalid_actor_schema_stops_without_writer_or_retry(writing):
    state = writing
    state["provider"].actor_override = {
        "intention": "只想确认安全",
        "withheld": "",
        "response": "等候",
        "gesture": "握住窗框",
        "line": "先等等。",
        "canon_facts": ["试图越界的事实"],
    }
    plan = preview(state)
    response = generate(state, plan)
    assert response.status_code == 502
    assert response.json()["detail"]["category"] == "reference_invalid_output"
    assert state["provider"].stages == ["main", "actor"]
    assert generate(state, plan).status_code == 409
    assert state["provider"].stages == ["main", "actor"]


def test_connection_model_change_invalidates_confirmed_preview_before_dispatch(writing):
    state = writing
    plan = preview(state)
    response = state["client"].put("/settings/agent", json={"llm_model": "new-offline-fixture"})
    assert response.status_code == 200, response.text
    response = generate(state, plan)
    assert response.status_code == 409
    assert response.json()["detail"]["category"] == "reference_preview_stale"
    assert not state["provider"].requests


def test_local_trial_is_explicit_scope_bound_and_never_uses_default_connections(
    writing, monkeypatch
):
    from apps.api import reference_writing_routes as routes
    from types import SimpleNamespace

    state = writing
    client = state["client"]
    assert client.get("/reference-writing/hosts").status_code == 403
    url = route(state)
    body = {**state["body"], "host": "codex_trial"}
    assert client.post(url + "/preview", json=body).status_code == 403

    # Make only this synthetic ASGI test peer a real loopback client.
    async def local_peer(scope, receive, send):
        await state["app"]({**scope, "client": ("127.0.0.1", 32555)}, receive, send)

    local = TestClient(local_peer, base_url="http://127.0.0.1:8000")
    monkeypatch.setattr(routes, "local_trial", lambda: None)
    assert local.post(url + "/preview", json=body).status_code == 409
    fake = ScriptedWritingProvider()
    runtime = SimpleNamespace(
        provider=lambda: fake, instructions_digest="approved", fingerprint=lambda: "fixture01"
    )
    monkeypatch.setattr(routes, "local_trial", lambda: runtime)
    assert local.get("/reference-writing/hosts").json()["codex_trial"]
    assert (
        local.post(
            url + "/preview", json=body, headers={"Origin": "https://example.invalid"}
        ).status_code
        == 403
    )
    rendered = local.post(url + "/preview", json=body).json()
    assert rendered["model_execution"]["writer"]["model"] == "gpt-6.3-astra"
    assert not fake.requests and not state["provider"].requests
    request = {**body, "expected_fingerprint": rendered["fingerprint"], "confirm": True}
    assert local.post(url + "/generate", json={**request, "host": "configured"}).status_code == 409
    assert local.post(url + "/generate", json={**request, "confirm": False}).status_code == 409
    runtime.fingerprint = lambda: "changed"
    assert local.post(url + "/generate", json=request).status_code == 409
    runtime.fingerprint = lambda: "fixture01"
    generated = local.post(url + "/generate", json=request)
    assert generated.status_code == 200, generated.text
    assert generated.json()["proposal"]["provenance"]["model_execution"] is None
    assert generated.json()["proposal"]["provenance"]["model_ref"] == "gpt-6.3-astra"
    assert fake.stages == ["main", "actor", "actor", "writer"] and not state["provider"].requests
    assert local.post(url + "/generate", json=request).status_code == 409
    assert len(fake.requests) == 4


def test_explicit_resume_reuses_verified_plan_and_actor_outputs_once(writing):
    state = writing
    provider = state["provider"]
    plan = preview(state)
    url = route(state) + "/status"

    def status():
        return state["client"].get(url, params={"fingerprint": plan["fingerprint"]}).json()

    assert status()["state"] == "new"
    provider.fail_at = 3
    assert generate(state, plan).status_code == 502
    failure = status()
    assert failure["state"] == "unknown"
    assert failure["completed_stages"] == ["main", "actor_1", "actor_2"]
    assert failure["remaining_calls"] == 1
    assert generate(state, plan, resume_run_id=failure["run_id"]).status_code == 409
    assert generate(state, plan, authorize_retry=True).status_code == 409
    assert generate(state, plan, resume_run_id="foreign", authorize_retry=True).status_code == 409
    assert len(provider.requests) == 4
    provider.fail_at = None
    retry = generate(state, plan, resume_run_id=failure["run_id"], authorize_retry=True)
    assert retry.status_code == 200, retry.text
    assert retry.json()["calls"] == 1
    assert [item["status"] for item in retry.json()["receipts"]] == ["reused"] * 3 + ["completed"]
    assert provider.stages == ["main", "actor", "actor", "writer", "writer"]
    assert provider.requests[3].messages == provider.requests[4].messages
    finished = status()
    assert finished["proposal_id"] == retry.json()["proposal"]["id"]
    assert finished["state"] == "completed" and finished["remaining_calls"] == 0
    assert finished["run_id"] != failure["run_id"]
    assert (
        generate(state, plan, resume_run_id=failure["run_id"], authorize_retry=True).status_code
        == 409
    )
    assert len(provider.requests) == 5


def test_damaged_checkpoint_never_replayed_or_replaced(writing):
    state = writing
    plan = preview(state)
    provider = state["provider"]
    provider.fail_at = 1
    assert generate(state, plan).status_code == 502
    db = state["app"].state.reference_writer.store._connection
    with db:
        previous = db.execute(
            "SELECT id FROM reference_writing_runs WHERE fingerprint=?", (plan["fingerprint"],)
        ).fetchone()[0]
        db.execute("UPDATE reference_checkpoints SET output_text='{}' WHERE stage='main'")
    assert generate(state, plan, resume_run_id=previous, authorize_retry=True).status_code == 409
    assert len(provider.requests) == 2


def test_run_status_is_project_scene_scoped(writing):
    state = writing
    plan = preview(state)
    assert generate(state, plan).status_code == 200
    url = route(state, state["scenes"][0]) + "/status"
    resp = state["client"].get(url, params={"fingerprint": plan["fingerprint"]})
    assert resp.json()["state"] == "new" and resp.json()["proposal_id"] is None


def test_review_resolves_exact_earlier_relationship_without_disclosing_to_actors(writing):
    store = writing["app"].state.reference_store
    project, scenes = writing["project"], writing["scenes"]
    for pos, addition in [
        (0, "林舟是苏晴的弟弟。"),
        (2, "林舟来了。苏晴忙道：“哥哥，你怎么来了？”"),
    ]:
        draft = store.drafts.latest_for_scene(project, scenes[pos])
        store.drafts.update_draft(draft.id, text=draft.text + "\n" + addition)
    store.refresh(project)
    assert not store.snapshot(project, scenes[0])["relations"]
    plan = preview(writing)
    leads = [e for e in plan["references"] if e.get("purpose") == "relationship"]
    assert len(leads) == 1
    assert leads[0]["source_term"] == "弟弟" and leads[0]["target"]["term"] == "哥哥"
    assert "possible_relationship_mismatch" in plan["messages"]["main"][1]["content"]
    assert "possible_relationship_mismatch" in plan["messages"]["writer"][1]["content"]
    assert "possible_relationship_mismatch" not in str(plan["messages"]["actors"])
    writing["provider"].writer_override = "林舟推开窗，看了看天色。苏晴拉着他：“哥哥，别等了。”"
    result = generate(writing, plan)
    assert result.status_code == 200, result.text
    proposal = result.json()["proposal"]
    params = {"proposal_id": proposal["id"], "expected_version": 1}
    calls = len(writing["provider"].requests)
    url = route(writing) + "/review"
    client = writing["client"]
    response = client.get(url, params=params)
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["text_sha256"] == content_hash(proposal["body"])
    assert review["canon"] is False and len(review["relationships"]) == 1
    lead = review["relationships"][0]
    assert lead["confidence"] == "possible" and lead["scene_id"] == scenes[0]
    target = lead["target"]
    utf16_span(proposal["body"], target["start"], target["end"], target["quote"])
    assert client.get(url, params={**params, "expected_version": 2}).status_code == 409
    assert client.get(route(writing, scenes[1]) + "/review", params=params).status_code == 409
    before = store.drafts.latest_for_scene(project, scenes[0])
    store.drafts.update_draft(before.id, text="林舟回家了。")
    assert client.get(url, params=params).status_code == 409
    store.refresh(project)
    assert not client.get(url, params=params).json()["relationships"]
    assert len(writing["provider"].requests) == calls


def test_passage_rhythm_is_descriptive_not_an_acceptance_gate():
    from storygraph.services.reference_context import passage_rhythm

    assert not passage_rhythm(["——\n---\n　　"])
    assert passage_rhythm(["“吃饭了。”\n他应声。\n　　“好。”他伸了个懒腰。\n", "“又是我？”"]) == {
        "paragraphs": 4,
        "median_paragraph_characters": 6.0,
        "single_quoted_line_pct": 50.0,
        "quotes_with_other_text_pct": 25.0,
        "at_most_fifteen_characters_pct": 100.0,
    }


def test_completed_actor_options_require_validated_checkpoints(writing):
    proposal = generate(writing, preview(writing)).json()["proposal"]
    db = writing["app"].state.reference_writer.store._connection
    with db:
        db.execute("UPDATE reference_checkpoints SET output_text='{}' WHERE stage='actor_1'")
    response = writing["client"].get(
        route(writing) + "/review", params={"proposal_id": proposal["id"], "expected_version": 1}
    )
    assert response.status_code == 409 and "performances" not in response.text


def test_language_change_excludes_automatic_predecessor_and_rejects_explicit_style(writing):
    store = writing["app"].state.reference_store
    project, scenes = writing["project"], writing["scenes"]
    older = store.drafts.create_draft(
        project_id=project,
        scene_id=scenes[0],
        content_language="en-US",
        text="OTHER_LANGUAGE_ONLY 林舟 checked the door and waited for 苏晴.",
    )
    store.refresh(project)
    plan = preview(writing, style_scene_ids=[scenes[1]])
    assert plan["previous_excerpt"]
    assert older.text not in str(plan) and "OTHER_LANGUAGE_ONLY" not in str(plan["messages"])
    assert all(r["scene_id"] != scenes[0] for r in plan["references"])
    assert (
        writing["client"].post(route(writing) + "/preview", json=writing["body"]).status_code == 409
    )
    assert not writing["provider"].requests
    # The immediate predecessor is part of the existing required context.
    # Its critical language gap must still block this alternative Writer route.
    store.drafts.create_draft(
        project_id=project, scene_id=scenes[1], content_language="en-US", text=older.text
    )
    store.refresh(project)
    result = writing["client"].post(
        route(writing) + "/preview", json={**writing["body"], "style_scene_ids": []}
    )
    assert result.status_code == 409
    assert result.json()["detail"]["category"] == "reference_critical_context"
