"""Public Main streaming never exposes internal JSON, reasoning or child output."""
import json
import threading

import pytest

from storygraph.services.authoring_stream import FinishTextProjection
from storygraph.services.llm_provider import LLMResponse, ProviderError
from test_authoring_service import make_service, finish
from test_api_authoring_sessions import api as api


def project(raw, chunks):
    events = []
    parser = FinishTextProjection(events.append)
    offset = 0
    for size in chunks:
        parser.feed(raw[offset:offset + size])
        offset += size
    parser.feed(raw[offset:], final=True)
    return events


def visible(events):
    value = ""
    for event in events:
        if event["type"] == "text_reset":
            value = ""
        elif event["type"] == "text_delta":
            value += event["text"]
    return value


@pytest.mark.parametrize("args_first", [False, True])
def test_finish_path_across_every_split_and_one_character_chunks(args_first):
    text = '这是转义的引号"、反斜线\\、换行\n以及😀。' * 5
    action = {"args": {"message": text}, "tool": "finish"} if args_first else finish(text)
    raw = json.dumps(action, ensure_ascii=True)
    for split in range(len(raw) + 1):
        events = project(raw, [split])
        assert visible(events) == text
    assert visible(project(raw, [1] * len(raw))) == text


@pytest.mark.parametrize("action", [
    {"tool": "inspect_workspace", "args": {"message": "PRIVATE_CANARY"}},
    {"tool": "finish", "args": {"nested": {"message": "PRIVATE_CANARY"}}},
    {"tool": "finish", "args": [{"message": "PRIVATE_CANARY"}]},
    {"nested": {"tool": "finish", "args": {"message": "PRIVATE_CANARY"}}},
])
def test_nonfinish_and_wrong_paths_are_never_projected(action):
    raw = json.dumps(action)
    assert project(raw, [1] * len(raw)) == []


def test_bad_suffix_duplicate_and_control_reset_provisional_text():
    for suffix in [',"tool":"inspect_workspace"}', ' INVALID', ',"other": "bad\nvalue"}']:
        raw = json.dumps(finish("可见的临时内容。" * 10), ensure_ascii=False)
        prefix = raw[:-1] if suffix.startswith(',') else raw
        events = project(prefix + suffix, [len(prefix)])
        assert any(e["type"] == "text_delta" for e in events)
        assert events[-1] == {"type": "text_reset"}
        assert visible(events) == ""


class StreamingProvider:
    def __init__(self, *actions):
        self.actions = list(actions)
        self.calls = 0

    def generate(self, request):
        raise AssertionError("Main must dispatch exactly once through streaming")

    def generate_stream(self, request, on_text_delta=None, on_activity=None):
        self.calls += 1
        raw = self.actions.pop(0)
        if isinstance(raw, dict):
            raw = json.dumps(raw, ensure_ascii=False)
        for offset in range(0, len(raw), 13):
            on_text_delta(raw[offset:offset + 13])
        if self.actions and isinstance(self.actions[0], Exception):
            raise self.actions.pop(0)
        return LLMResponse(raw)


def test_main_stream_is_same_journal_budget_and_first_idea_once():
    provider = StreamingProvider({"tool": "inspect_workspace", "args": {}}, finish())
    events = []
    svc, session = make_service(provider, stream_emit=events.append)
    result = svc.turn(project_id="project", session_id=session.id,
        expected_version=1, message=session.messages[0].content, max_steps=2)
    assert provider.calls == result.turn_calls_started == 2
    assert len([m for m in result.messages if m.role == "author"]) == 1
    assert visible(events) == result.messages[-1].content
    assert [e for e in events if e["type"] == "tool_activity"] == [
        {"type": "tool_activity", "tool": "inspect_workspace", "status": "started"},
        {"type": "tool_activity", "tool": "inspect_workspace", "status": "completed"}]
    assert "text_delta" not in json.dumps(result.model_dump(mode="json"))


def test_failed_transport_resets_no_redispatch_and_records_unknown():
    provider = StreamingProvider(finish("临时消息。" * 20), ProviderError("connection_error", outcome_known=False))
    events = []
    svc, session = make_service(provider, stream_emit=events.append)
    with pytest.raises(ProviderError):
        svc.turn(project_id="project", session_id=session.id, expected_version=1, message="继续。")
    latest = svc.get("project", session.id)
    assert provider.calls == latest.turn_calls_started == 1
    assert latest.turn_status == "unknown"
    assert visible(events) == ""


def test_api_stream_terminal_matches_saved_session_and_stale_no_redispatch(api):
    client, app, provider, pid, _ = api
    base = f"/projects/{pid}/authoring-sessions"
    session = client.post(base, json={"title": "协作", "idea": "车站相遇。"}).json()["session"]
    path = base + "/" + session["id"]
    provider.actions = [finish()]
    response = client.post(path + "/turn/stream", json={"expected_version": 1, "message": "车站相遇。"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.text.splitlines()]
    assert [e["type"] for e in events if e["type"] in {"result", "error"}] == ["result"]
    assert events[-1]["result"] == client.get(path).json()
    assert len(provider.requests) == 1
    response = client.post(path + "/turn/stream", json={"expected_version": 1, "message": "继续。"})
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events == [{"type": "error", "category": "authoring_stale_version", "detail": "资料、场景或版本需要重新核对；请刷新后再操作。"}]
    assert len(provider.requests) == 1


def test_disconnected_stream_worker_finishes_budgeted_turn_and_blocks_overlap(api):
    import asyncio
    import time
    from apps.api.authoring_session_routes import AuthoringTurnRequest
    client, app, provider, pid, _ = api
    base = f"/projects/{pid}/authoring-sessions"
    session = client.post(base, json={"title": "协作", "idea": "车站相遇。"}).json()["session"]
    entered, release, completed = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def generate_stream(request, on_text_delta=None, on_activity=None):
        calls.append(request)
        entered.set()
        assert release.wait(5)
        raw = json.dumps(finish(), ensure_ascii=False)
        on_text_delta(raw)
        completed.set()
        return LLMResponse(raw)

    provider.generate_stream = generate_stream
    endpoint = next(r.endpoint for r in app.routes if getattr(r, "path", "").endswith("/{session_id}/turn/stream"))
    response = endpoint(pid, session["id"], AuthoringTurnRequest(expected_version=1, message="继续。"))

    async def disconnect():
        iterator = response.body_iterator
        first = await anext(iterator)
        assert json.loads(first)["type"] == "status"
        assert entered.wait(1)
        await iterator.aclose()

    asyncio.run(disconnect())
    # Disconnect detaches the observer; an already-dispatched call is not retried
    # or silently abandoned, and another request cannot overwrite its reservation.
    current = client.get(base + "/" + session["id"]).json()["session"]
    assert current["turn_status"] == "running"
    overlapping = client.post(base + "/" + session["id"] + "/turn/stream",
        json={"expected_version": current["version"], "message": "第二次。"})
    assert overlapping.status_code == 409
    release.set()
    assert completed.wait(2)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        saved = client.get(base + "/" + session["id"]).json()["session"]
        if saved["turn_status"] == "idle":
            break
        time.sleep(0.01)
    assert saved["turn_status"] == "idle"
    assert saved["turn_calls_started"] == len(calls) == 1
    assert saved["messages"][-1]["content"] == finish()["args"]["message"]


@pytest.mark.parametrize("failure", [ProviderError("connection_error", outcome_known=False), RuntimeError("PRIVATE_EXCEPTION_CANARY")])
def test_worker_failure_has_one_safe_terminal_and_saved_outcome(api, failure):
    client, app, provider, pid, _ = api
    base = f"/projects/{pid}/authoring-sessions"
    session = client.post(base, json={"title": "协作", "idea": "车站相遇。"}).json()["session"]
    path = base + "/" + session["id"]
    calls = []

    def broken(request, on_text_delta=None, on_activity=None):
        calls.append(request)
        on_text_delta(json.dumps(finish("临时文本。" * 20), ensure_ascii=False))
        raise failure

    provider.generate_stream = broken
    response = client.post(path + "/turn/stream", json={"expected_version": 1, "message": "继续。"})
    events = [json.loads(line) for line in response.text.splitlines()]
    terminals = [e for e in events if e["type"] in {"result", "error"}]
    assert len(terminals) == 1 and terminals[0] == events[-1]
    assert terminals[0]["type"] == "error"
    assert "PRIVATE_EXCEPTION_CANARY" not in response.text
    assert visible(events) == ""
    saved = client.get(path).json()["session"]
    assert saved["turn_status"] == "unknown"
    assert saved["turn_calls_started"] == len(calls) == 1


def test_main_override_keeps_child_provider_budget_and_provenance_separate():
    from test_authoring_service import FakeProvider, item
    from storygraph.models.authoring import AuthoringWorkspace
    main = StreamingProvider({"tool": "simulate_character", "args": {"character_id": "a", "question_kind": "next_action"}}, finish())
    child = FakeProvider({"options": [{"action": "去寻找国王留下的信。", "rationale": "我相信国王隐瞒了重要线索。"}], "uncertainties": []})
    base = {"profile_id": "default", "profile_name": "测试", "protocol": "responses", "model": "gpt-6.1-sol", "task": "discussion"}
    events = []
    svc, session = make_service(main, stream_emit=events.append, child_provider=child,
        child_model="gpt-6.1-sol", model_execution=dict(base, reasoning_effort="max"),
        child_model_execution=dict(base, reasoning_effort="low"))
    session.workspace = AuthoringWorkspace(items=[item("false", kind="character_belief", character_id="a", text="我相信国王隐瞒了重要线索。")])
    session = svc._save(session)
    result = svc.turn(project_id="project", session_id=session.id, expected_version=session.version,
        message="设计人物行动。", max_steps=3)
    assert main.calls == 2 and len(child.requests) == 1 and result.turn_calls_started == 3
    assert child.requests[0].model == "gpt-6.1-sol"
    trace = next(m for m in result.messages if m.tool_name == "simulate_character")
    assert trace.model_execution.reasoning_effort == "low"
    assert result.messages[-1].model_execution.reasoning_effort == "max"
    assert "去寻找国王留下的信。" not in json.dumps(events, ensure_ascii=False)


def test_short_provisional_sentence_is_visible_before_provider_terminal_and_checks():
    events = []
    text = "先想人物动机。"
    raw = json.dumps(finish(text), ensure_ascii=False)
    assert len(raw) < 64

    class ShortProvider:
        def generate_stream(self, request, on_text_delta=None, on_activity=None):
            on_activity("thinking")
            on_activity("thinking")
            on_activity("PRIVATE_REASONING_CANARY")
            prefix = raw[:raw.index(text) + 3]
            on_text_delta(prefix)
            assert visible(events) == text[:3]
            on_text_delta(raw[len(prefix):])
            return LLMResponse(raw)

    svc, session = make_service(ShortProvider(), stream_emit=events.append)
    svc.turn(project_id="project", session_id=session.id, expected_version=1, message="继续。")
    assert [e for e in events if e["type"] == "status"] == [
        {"type": "status", "status": "working"}, {"type": "status", "status": "thinking"}]
    assert "PRIVATE_REASONING_CANARY" not in json.dumps(events)


def test_long_one_character_frames_are_processed_once_without_prefix_reparse():
    text = "人物的选择。" * 10000
    raw = json.dumps(finish(text), ensure_ascii=False)
    emitted = []
    parser = FinishTextProjection(emitted.append)
    for char in raw:
        parser.feed(char)
    parser.feed("", final=True)
    assert parser.characters_processed == len(raw)
    assert visible(emitted) == text
    whitespace = FinishTextProjection(lambda event: pytest.fail("whitespace preview"))
    for char in json.dumps(finish(" " * 60000)):
        whitespace.feed(char)
    whitespace.feed("", final=True)
    assert not whitespace.invalid


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("effort", [None, "max", "provider_default"])
def test_both_http_turns_use_effort_snapshot_and_keep_child_configuration(api, monkeypatch, stream, effort):
    import apps.api.authoring_session_routes as routes
    from apps.api import main
    from test_authoring_service import FakeProvider
    client, app, provider, pid, _ = api
    original = routes.settings_for_task
    runtimes = []
    constructed = []

    def resolve(*args, **kwargs):
        runtime = original(*args, **kwargs)
        runtime.llm_base_url = "https://api.openai.com/v1"
        runtime.llm_protocol = "responses"
        runtime.llm_model = "gpt-6.1-sol"
        runtime.llm_reasoning_effort = "low"
        runtime.model_execution = dict(runtime.model_execution, protocol="responses", model="gpt-6.1-sol", reasoning_effort="low")
        runtimes.append(runtime)
        return runtime

    def factory(runtime):
        constructed.append((runtime.llm_reasoning_effort, dict(runtime.model_execution)))
        return FakeProvider(finish())

    monkeypatch.setattr(routes, "settings_for_task", resolve)
    monkeypatch.setattr(main, "create_llm_provider", factory)
    base = f"/projects/{pid}/authoring-sessions"
    session = client.post(base, json={"title": "协作", "idea": "车站相遇。"}).json()["session"]
    body = {"expected_version": 1, "message": "继续。", "reasoning_effort": effort,
        "expected_model": "gpt-6.1-sol", "expected_profile_id": "default"}
    response = client.post(base + "/" + session["id"] + ("/turn/stream" if stream else "/turn"), json=body)
    assert response.status_code == 200, response.text
    result = json.loads(response.text.splitlines()[-1])["result"] if stream else response.json()
    expected = "low" if effort is None else (None if effort == "provider_default" else effort)
    assert constructed[-1][0] == expected
    assert result["session"]["messages"][-1]["model_execution"].get("reasoning_effort") == expected
    assert runtimes[-1].llm_reasoning_effort == "low"
    if effort is not None:
        assert constructed[0][0] == "low" and len(constructed) == 2
    else:
        assert len(constructed) == 1


@pytest.mark.parametrize("stream", [False, True])
def test_selection_change_and_unsupported_effort_fail_before_dispatch(api, stream):
    client, app, provider, pid, _ = api
    base = f"/projects/{pid}/authoring-sessions"
    session = client.post(base, json={"title": "协作", "idea": "车站相遇。"}).json()["session"]
    path = base + "/" + session["id"] + ("/turn/stream" if stream else "/turn")
    for extra, category in [({"expected_model": "CHANGED"}, "authoring_model_selection_changed"),
                            ({"reasoning_effort": "unsupported"}, "authoring_reasoning_effort_unsupported")]:
        response = client.post(path, json={"expected_version": 1, "message": "继续。", **extra})
        assert response.status_code == 409
        assert response.json()["detail"]["category"] == category
    assert provider.requests == []


def test_rejected_finish_preview_resets_then_single_existing_format_correction():
    rejected = "拒绝的临时原文不得留档。"
    provider = StreamingProvider({"tool": "finish", "args": {"message": rejected, "unexpected": "PRIVATE_ARGUMENT_CANARY"}}, finish())
    events = []
    svc, session = make_service(provider, stream_emit=events.append)
    saved = svc.turn(project_id="project", session_id=session.id, expected_version=1, message="继续。", max_steps=2)
    assert provider.calls == saved.turn_calls_started == 2
    assert any(e["type"] == "text_reset" for e in events)
    assert visible(events) == finish()["args"]["message"]
    assert rejected not in json.dumps(saved.model_dump(mode="json"), ensure_ascii=False)
    assert "PRIVATE_ARGUMENT_CANARY" not in json.dumps(saved.model_dump(mode="json"))
    assert sum(m.tool_name == "format_correction" for m in saved.messages) == 1


@pytest.mark.parametrize("opening", ["```json\n", "```\r\n", "```json \t\r\n"])
def test_short_fenced_reply_streams_across_every_fence_split(opening):
    text = "先谈动机。"
    raw = opening + json.dumps(finish(text), ensure_ascii=False) + "\n```"
    for split in range(len(raw) + 1):
        assert visible(project(raw, [split])) == text
    events = []
    parser = FinishTextProjection(events.append)
    prefix = raw[:raw.index(text) + 2]
    for char in prefix:
        parser.feed(char)
    assert visible(events) == text[:2]  # Before closing string, fence or terminal.
    parser.feed(raw[len(prefix):], final=True)
    assert visible(events) == text and not parser.invalid
    assert parser.characters_processed == len(raw)


def test_fenced_reply_keeps_original_envelope_strictness_and_resets_bad_tail():
    raw = "```json\n" + json.dumps(finish("临时内容。"), ensure_ascii=False)
    for bad_tail in ["```", "\n```\nPRIVATE", "\n``"]:
        events = project(raw + bad_tail, [len(raw)])
        assert visible(events) == ""
    nested = "```json\n" + json.dumps(finish("不得曝光```嵌套围栏"), ensure_ascii=False) + "\n```"
    assert visible(project(nested, [1] * len(nested))) == ""


def test_public_buffer_coalesces_burst_linearly_and_bounds_backlog():
    import queue
    from storygraph.services.authoring_stream import PublicEventBuffer
    buffer = PublicEventBuffer(max_events=2, max_text=1000)
    buffer.put_nowait({"type": "status", "status": "working"})
    for _ in range(1000):
        buffer.put_nowait({"type": "text_delta", "text": "字"})
    assert len(buffer.rows) == 2 and buffer.text_size == 1000
    with pytest.raises(queue.Full):
        buffer.put_nowait({"type": "text_delta", "text": "超"})
    assert buffer.get_nowait()["type"] == "status"
    assert buffer.get_nowait() == {"type": "text_delta", "text": "字" * 1000}
    assert buffer.empty() and buffer.text_size == 0


def test_fast_single_character_sse_burst_before_first_browser_read_keeps_text(api):
    import asyncio
    from apps.api.authoring_session_routes import AuthoringTurnRequest
    client, app, provider, pid, _ = api
    base = f"/projects/{pid}/authoring-sessions"
    session = client.post(base, json={"title": "协作", "idea": "车站相遇。"}).json()["session"]
    burst_done = threading.Event()
    text = "先讨论人物的动机。" * 100
    raw = "```json\n" + json.dumps(finish(text), ensure_ascii=False) + "\n```"

    def burst(request, on_text_delta=None, on_activity=None):
        for char in raw:
            on_text_delta(char)
        burst_done.set()
        return LLMResponse(raw)

    provider.generate_stream = burst
    endpoint = next(r.endpoint for r in app.routes if getattr(r, "path", "").endswith("/{session_id}/turn/stream"))
    response = endpoint(pid, session["id"], AuthoringTurnRequest(expected_version=1, message="继续。"))
    assert burst_done.wait(3)

    async def read():
        return [json.loads(line) async for line in response.body_iterator]

    events = asyncio.run(read())
    assert not any(e["type"] == "text_reset" for e in events)
    assert visible(events) == text
    assert len([e for e in events if e["type"] == "text_delta"]) == 1
    assert events[-1]["type"] == "result"
    assert events[-1]["result"]["session"]["messages"][-1]["content"] == text
