"""Per-turn effort is scoped to the actual protocol, account and selected model."""
from copy import copy

import pytest

from storygraph.core.agent_config import AgentRuntimeConfig, ConnectionProfile, apply_agent_config, settings_for_task
from storygraph.core.config import StoryGraphSettings
from storygraph.core.errors import ContractError
from storygraph.core.reasoning_capabilities import catalog_efforts
from storygraph.services.author_connections import TitleModelCatalog, runtime_scope
from storygraph.services.discussion_effort import apply_discussion_effort, discussion_efforts
from storygraph.services.generation_budget import completion_budget
from storygraph.stores.proposal_store import SQLiteProposalStore


def resolved(tmp_path, *, plan=False, url="", model="gpt-6.2-astra", protocol="responses"):
    profile = ConnectionProfile(
        id="discussion", name="Local author", model=model, protocol=protocol,
        auth_mode="chatgpt_plan" if plan else "api_key",
        chatgpt_account_id="fixture-a" if plan else None, base_url=url,
    )
    config = AgentRuntimeConfig(connection_profiles=[profile],task_assignments={"discussion":"discussion"})
    settings = StoryGraphSettings(tmp_path)
    apply_agent_config(settings,config)
    return settings_for_task(settings,"discussion")


def test_offline_catalog_scoped_restrictions_override_builtin_and_never_escalate(tmp_path):
    a = resolved(tmp_path,plan=True)
    store = SQLiteProposalStore(tmp_path/"test.sqlite")
    a.discussion_model_catalog = TitleModelCatalog(store)
    assert "high" in discussion_efforts(a)
    a.discussion_model_catalog.record(runtime_scope(a), [{"id":a.llm_model, "reasoning_efforts":["low","ultra","bogus"]}])
    assert discussion_efforts(a) == ["low","ultra"]
    b = copy(a)
    b.llm_chatgpt_account_id = "fixture-b"
    assert "ultra" not in discussion_efforts(b)
    changed = copy(a)
    apply_discussion_effort(changed,"ultra")
    assert changed.model_execution["reasoning_effort"] == "ultra"
    assert a.model_execution.get("reasoning_effort") is None
    a.discussion_model_catalog.record(runtime_scope(a), [{"id":a.llm_model, "reasoning_efforts":[]}])
    assert discussion_efforts(a) == []
    with pytest.raises(ContractError, match="unsupported"):
        apply_discussion_effort(a,"low")
    assert catalog_efforts({"supported_reasoning_levels":[{"effort":"high","description":"private"}, None,{}]})==["high"]


@pytest.mark.parametrize(("url","model","protocol","wanted","can_adjust"), [
    ("https://api.openai.com/v1","gpt-6.2-astra","responses","medium",True),
    ("https://api.openai.com/v1","gpt-6.2-astra-2026-11-01","chat_completions","high",True),
    ("https://api.anthropic.com","claude-sonnet-4-6","anthropic_messages","medium",True),
    ("https://api.deepseek.com/v1","deepseek-v4-pro","chat_completions","max",True),
    ("https://api.openai.com.example/v1","gpt-6.2-astra","responses","high",False),
    ("https://api.anthropic.com","unlisted","anthropic_messages","high",False),
    ("https://api.openai.com/v1","gpt-6.2-astra","responses","none",False),
])
def test_route_and_model_caps(tmp_path,url,model,protocol,wanted,can_adjust):
    runtime = resolved(tmp_path,url=url,model=model,protocol=protocol)
    if not can_adjust:
        with pytest.raises(ContractError, match="unsupported"):
            apply_discussion_effort(runtime,wanted)
        return
    apply_discussion_effort(runtime,wanted)
    assert runtime.model_execution["reasoning_effort"] == wanted
    assert (runtime.llm_thinking_mode == "enabled") == ("deepseek" in url)


def test_none_and_new_reasoning_levels_are_valid_in_completion_budget():
    class Stub:
        thinking_mode="provider_default"
    provider=Stub()
    for effort in ("none","medium","xhigh","ultra"):
        provider.reasoning_effort=effort
        ceiling=completion_budget(provider,6000)
        assert ceiling==6000 if effort=="none" else 6000 < ceiling <= 65536

def test_actual_plan_stream_uses_main_effort_and_safe_progress(tmp_path, monkeypatch):
    import io
    import json
    from apps.api.main import create_app
    from tests.test_api_chatgpt_handoff import local_client, LocalLogin

    settings = StoryGraphSettings(tmp_path)
    settings.chatgpt_login = LocalLogin()
    settings.chatgpt_login.access_token = lambda account_id: "synthetic" if account_id == "local-registration" else None
    api = local_client(create_app(settings))
    saved = api.post("/settings/agent/connections", json={
        "use_for_main_agent": True,
        "profile": {"id":"test-plan", "name":"Plan", "auth_mode":"chatgpt_plan",
                    "protocol":"responses","chatgpt_account_id":"local-registration","model":"gpt-6.2-astra"},
    })
    assert saved.status_code == 200
    cap = api.get("/settings/agent/discussion-effort").json()
    assert cap["profile_id"] == "test-plan" and "medium" in cap["options"]
    text = "可以，从你的想法开始。"
    raw = json.dumps({"tool":"finish","args":{"message":text}}, ensure_ascii=False)
    split = raw.index("，")+1
    def frame(kind, **fields):
        return ("data: "+json.dumps({"type":kind,**fields},ensure_ascii=False)+"\n\n").encode()
    captured = []
    class Wire:
        def open(self, req, timeout):
            assert req.full_url == "https://api.openai.com/v1/responses"
            body = json.loads(req.data)
            captured.append(body)
            data = frame("response.output_item.added",item={"type":"reasoning","summary":[]})
            data += frame("response.reasoning_summary_text.delta",delta="private-fixture")
            data += frame("response.output_text.delta",delta=raw[:split])
            data += frame("response.output_text.delta",delta=raw[split:])
            data += frame("response.completed",response={"status":"completed","output":[{
                "type":"message","role":"assistant","status":"completed",
                "content":[{"type":"output_text","text":raw}]}]})
            return io.BytesIO(data)
    monkeypatch.setattr("storygraph.services.chatgpt_plan_provider.request.build_opener", lambda *_: Wire())
    project = api.post("/projects",json={"title":"流式验证","language":"zh-CN"}).json()["project_id"]
    path=f"/projects/{project}/authoring-sessions"
    session=api.post(path,json={"title":"聊天","idea":"请问候我。","auto_title":False}).json()["session"]
    events=api.post(f"{path}/{session['id']}/turn/stream",json={
        "expected_version":session["version"],"message":"请问候我。","max_steps":1,
        "expected_profile_id":cap["profile_id"],"expected_model":cap["model"],"reasoning_effort":"medium",
    })
    assert events.status_code == 200
    parsed=[json.loads(line) for line in events.text.splitlines()]
    assert {"type":"status","status":"thinking"} in parsed
    assert "".join(e["text"] for e in parsed if e["type"]=="text_delta") == text
    assert "private-fixture" not in events.text
    assert len(captured)==1 and captured[0]["reasoning"]=={"effort":"medium"}
    assert not {"temperature","max_output_tokens"} & captured[0].keys()
    assert parsed[-1]["result"]["session"]["messages"][-1]["model_execution"]["reasoning_effort"]=="medium"
    assert api.get("/settings/agent/discussion-effort").json()["configured"] is None
