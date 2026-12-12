"""Synthetic app-server events only; never starts Codex or contacts a provider."""

import copy
import json
from unittest.mock import patch

import pytest

from apps.cli.codex_writing_provider import CodexWritingProvider, _Stdio
from storygraph.services.llm_provider import LLMMessage, LLMRequest, ProviderError

MODEL = "gpt-6.3-astra"


class FakeTransport:
    instances = []
    mutation = None
    content = '{"ok":true}'

    def __init__(self, cwd, timeout):
        self.cwd = cwd
        self.events = []
        self.sent = []
        self.closed = False
        self.instances.append(self)

    def send(self, event):
        self.sent.append(copy.deepcopy(event))
        method = event["method"]
        result = {}
        if method == "initialized":
            return
        if method == "model/list":
            result = {"data": [{"id": MODEL, "model": MODEL, "hidden": False}]}
        if method == "thread/start":
            result = {
                "thread": {"id": "thread-synthetic"},
                "cwd": self.cwd,
                "model": MODEL,
                "modelProvider": "openai",
                "approvalPolicy": "never",
                "sandbox": {"type": "readOnly", "networkAccess": False},
                "instructionSources": [],
            }
        if method == "turn/start":
            result = {"turn": {"id": "turn-synthetic"}}
        if type(self).mutation:
            type(self).mutation(method, result, self)
        self.events.append({"id": event["id"], "result": result})
        if method == "turn/start":
            self.events.extend(
                [
                    {
                        "method": "thread/tokenUsage/updated",
                        "params": {
                            "threadId": "thread-synthetic",
                            "turnId": "turn-synthetic",
                            "tokenUsage": {
                                "total": {
                                    "inputTokens": 12,
                                    "outputTokens": 5,
                                    "secret": "do not retain",
                                }
                            },
                        },
                    },
                    {
                        "method": "turn/completed",
                        "params": {
                            "threadId": "thread-synthetic",
                            "turn": {
                                "id": "turn-synthetic",
                                "status": "completed",
                                "items": [
                                    {
                                        "id": "answer",
                                        "type": "agentMessage",
                                        "phase": "final_answer",
                                        "text": type(self).content,
                                    }
                                ],
                            },
                        },
                    },
                ]
            )

    def receive(self):
        if not self.events:
            raise TimeoutError("private upstream error")
        return self.events.pop(0)

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def fake_transport():
    FakeTransport.instances = []
    FakeTransport.mutation = None
    FakeTransport.content = '{"ok":true}'
    with patch("apps.cli.codex_writing_provider._Stdio", FakeTransport):
        yield


def request(**kwargs):
    return LLMRequest(
        messages=[
            LLMMessage("system", "Synthetic task contract"),
            LLMMessage("user", "Synthetic input"),
        ],
        model=MODEL,
        **kwargs,
    )


def test_json_receipt_and_ephemeral_scope():
    provider = CodexWritingProvider()
    response = provider.generate(request())
    assert json.loads(response.content) == {"ok": True}
    assert response.raw["selected_model"] == MODEL
    assert response.raw["selected_provider"] == "openai"
    assert response.raw["call_count"] == 1
    assert response.raw["usage"] == {"inputTokens": 12, "outputTokens": 5}
    transport = FakeTransport.instances[0]
    start = next(e["params"] for e in transport.sent if e["method"] == "thread/start")
    assert start["ephemeral"] is True and start["sandbox"] == "read-only"
    assert start["approvalPolicy"] == "never"
    assert "Synthetic task contract" in start["developerInstructions"]
    assert transport.closed
    provider.generate(request())
    assert FakeTransport.instances[1].cwd != transport.cwd
    assert provider.call_count == 2


def test_plain_and_schema_forwarding():
    FakeTransport.content = "synthetic final text"
    assert (
        CodexWritingProvider().generate(request(response_format=None)).content
        == FakeTransport.content
    )
    FakeTransport.content = '{"ok":true}'
    schema = {
        "type": "object",
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
        "additionalProperties": False,
    }
    CodexWritingProvider().generate(request(extra={"output_schema": schema}))
    turn = next(e for e in FakeTransport.instances[-1].sent if e["method"] == "turn/start")
    assert turn["params"]["outputSchema"] == schema


@pytest.mark.parametrize(
    "field,value",
    [
        ("model", "other"),
        ("modelProvider", "other"),
        ("approvalPolicy", "on-request"),
        ("instructionSources", ["private instruction"]),
        ("sandbox", {"type": "workspaceWrite"}),
        ("sandbox", {"type": "readOnly", "networkAccess": True}),
    ],
)
def test_preflight_rejects_host_drift(field, value):
    FakeTransport.mutation = lambda method, result, transport: (
        result.update({field: value}) if method == "thread/start" else None
    )
    provider = CodexWritingProvider()
    with pytest.raises(ProviderError) as exc:
        provider.generate(request())
    assert exc.value.allow_format_retry is False
    assert provider.call_count == 0
    assert not any(e["method"] == "turn/start" for e in FakeTransport.instances[0].sent)


def test_unavailable_model_does_not_dispatch():
    FakeTransport.mutation = lambda method, result, transport: (
        result.update(data=[]) if method == "model/list" else None
    )
    with pytest.raises(ProviderError):
        CodexWritingProvider().generate(request())
    assert not any(e["method"] == "thread/start" for e in FakeTransport.instances[0].sent)


@pytest.mark.parametrize(
    "event",
    [
        {"method": "model/rerouted", "params": {"toModel": "other"}},
        {
            "method": "item/started",
            "params": {"item": {"type": "commandExecution", "command": "private"}},
        },
        {"method": "item/started", "params": {"item": {"type": "mcpToolCall"}}},
        {"id": "server-request", "method": "item/tool/requestUserInput", "params": {}},
    ],
)
def test_tool_and_reroute_fail_closed(event):
    def mutate(method, result, transport):
        if method == "turn/start":
            transport.events.append(event)

    FakeTransport.mutation = mutate
    provider = CodexWritingProvider()
    with pytest.raises(ProviderError) as exc:
        provider.generate(request())
    assert "private" not in str(exc.value)
    assert provider.call_count == 1 and provider.last_call["status"] == "failed"
    assert FakeTransport.instances[0].closed


def test_timeout_is_safe_and_never_retries():
    with patch.object(FakeTransport, "receive", side_effect=TimeoutError("SECRET")):
        with pytest.raises(ProviderError) as exc:
            CodexWritingProvider().generate(request())
    assert "SECRET" not in str(exc.value)
    assert len(FakeTransport.instances) == 1


@pytest.mark.parametrize("content", ["[]", "not JSON", "", '{"ok":true} trailing'])
def test_invalid_json_stops(content):
    FakeTransport.content = content
    with pytest.raises(ProviderError):
        CodexWritingProvider().generate(request())
    assert len(FakeTransport.instances) == 1


def test_mismatched_request_model_is_rejected_without_process():
    with pytest.raises(ProviderError):
        CodexWritingProvider().generate(LLMRequest([LLMMessage("user", "x")], "other"))
    assert FakeTransport.instances == []


def test_real_transport_launch_is_stdio_and_no_shell():
    process = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    process.stdout.readline.return_value = ""
    process.poll.return_value = None
    with (
        patch("apps.cli.codex_writing_provider.shutil.which", return_value="codex.exe"),
        patch("apps.cli.codex_writing_provider.subprocess.Popen", return_value=process) as launch,
    ):
        transport = _Stdio("D:/synthetic-empty", 1)
        transport.close()
    args = launch.call_args.args[0]
    assert args[-3:] == ["app-server", "--listen", "stdio://"]
    assert "features.shell_tool=false" in args
    assert "features.hooks=false" in args
    assert "mcp_servers={}" in args
    assert "plugins={}" in args
    assert launch.call_args.kwargs["cwd"] == "D:/synthetic-empty"
    assert "shell" not in launch.call_args.kwargs
    process.kill.assert_called_once()


def test_only_final_public_output_deltas_are_checkpointed():
    provider = CodexWritingProvider()
    partial = []
    provider.on_partial = partial.append

    def insert(method, result, transport):
        if method != "turn/start":
            return
        common = {"threadId": "thread-synthetic", "turnId": "turn-synthetic"}
        for item, phase in (("cot", "commentary"), ("answer", "final_answer")):
            transport.events.extend(
                [
                    {
                        "method": "item/started",
                        "params": {
                            **common,
                            "item": {"type": "agentMessage", "id": item, "phase": phase},
                        },
                    },
                    {
                        "method": "item/agentMessage/delta",
                        "params": {
                            **common,
                            "itemId": item,
                            "delta": "visible" if item == "answer" else "omit",
                        },
                    },
                ]
            )

    FakeTransport.mutation = insert
    FakeTransport.content = "visible"
    assert provider.generate(request(response_format=None)).content == "visible"
    assert partial == ["visible"]


def test_global_instructions_need_exact_explicit_digest(tmp_path, monkeypatch):
    import hashlib
    from pathlib import Path

    policy = tmp_path / ".codex" / "AGENTS.md"
    policy.parent.mkdir()
    policy.write_bytes(b"synthetic generic host policy")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert not CodexWritingProvider()._approved_sources([str(policy)])
    hashed = hashlib.sha256(policy.read_bytes()).hexdigest()
    approved = CodexWritingProvider(approved_global_instructions_sha256=hashed)
    assert approved._approved_sources([str(policy)])
    assert not approved._approved_sources([str(policy), str(policy)])
    policy.write_bytes(b"changed")
    assert not approved._approved_sources([str(policy)])
