"""Synthetic incremental HTTP transports; never invoke an external model."""
import io
import json

import pytest

from storygraph.services.llm_provider import (
    AnthropicMessagesProvider, LLMMessage, LLMRequest, OpenAICompatibleProvider,
    ProviderError, ResponsesProvider, MAX_STREAM_EVENT_BYTES,
)
from tests.test_chatgpt_plan_provider import fixture_provider, completed, event


def frame(value):
    return b'data: ' + json.dumps(value).encode() + b'\n\n'


def request_payload():
    return LLMRequest(model='synthetic', messages=[LLMMessage('user', 'JSON')])


def install(monkeypatch, cls, body):
    calls = []
    def open_response(req, **kwargs):
        calls.append(req)
        return io.BytesIO(body)
    monkeypatch.setattr('storygraph.services.llm_provider.request.urlopen', open_response)
    return cls(base_url='https://synthetic.invalid/v1', api_key='fixture-secret', model='synthetic'), calls


def response_terminal(text='{"ok":true}'):
    return {'type': 'response.completed', 'response': {'status': 'completed', 'output': [
        {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': text}]}]}}


def test_responses_emits_before_terminal_and_hides_reasoning(monkeypatch):
    body = frame({'type': 'response.reasoning_text.delta', 'delta': 'hidden-secret'})
    body += frame({'type': 'response.output_text.delta', 'delta': '{"ok":'})
    body += frame({'type': 'response.output_text.delta', 'delta': 'true}'})
    body += frame(response_terminal())
    provider, calls = install(monkeypatch, ResponsesProvider, body)
    chunks, activity = [], []
    result = provider.generate_stream(request_payload(), chunks.append, activity.append)
    assert result.content == '{"ok":true}'
    assert chunks == ['{"ok":', 'true}'] and activity == ['thinking']
    assert len(calls) == 1 and json.loads(calls[0].data)['stream'] is True


def test_chat_incremental_and_terminal(monkeypatch):
    def chunk(delta, finish=None):
        return frame({'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]})
    body = chunk({'reasoning_content': 'hidden-secret'}) + chunk({'content': '{"ok":'})
    body += chunk({'content': 'true}'}) + chunk({}, 'stop') + b'data: [DONE]\n\n'
    provider, calls = install(monkeypatch, OpenAICompatibleProvider, body)
    chunks, activity = [], []
    assert provider.generate_stream(request_payload(), chunks.append, activity.append).content == '{"ok":true}'
    assert chunks == ['{"ok":', 'true}'] and activity == ['thinking'] and len(calls) == 1


def test_anthropic_incremental_and_hidden_thinking(monkeypatch):
    events = [
        {'type': 'message_start', 'message': {'type': 'message', 'role': 'assistant'}},
        {'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'thinking', 'thinking': 'private'}},
        {'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'thinking_delta', 'thinking': 'private'}},
        {'type': 'content_block_stop', 'index': 0},
        {'type': 'content_block_start', 'index': 1, 'content_block': {'type': 'text', 'text': ''}},
        {'type': 'content_block_delta', 'index': 1, 'delta': {'type': 'text_delta', 'text': '{"ok":true}'}},
        {'type': 'content_block_stop', 'index': 1},
        {'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'}},
        {'type': 'message_stop'},
    ]
    provider, calls = install(monkeypatch, AnthropicMessagesProvider, b''.join(map(frame, events)))
    chunks, activity = [], []
    assert provider.generate_stream(request_payload(), chunks.append, activity.append).content == '{"ok":true}'
    assert chunks == ['{"ok":true}'] and set(activity) == {'thinking'} and len(calls) == 1


@pytest.mark.parametrize('cls,body', [
    (ResponsesProvider, frame({'type': 'response.output_text.delta', 'delta': 'partial'})),
    (ResponsesProvider, frame({'type': 'response.refusal.delta', 'delta': 'private'})),
    (ResponsesProvider, frame({'type': 'response.output_text.delta', 'delta': 'mismatch'}) + frame(response_terminal())),
    (ResponsesProvider, b'data: ' + b'x' * MAX_STREAM_EVENT_BYTES),
    (OpenAICompatibleProvider, frame({'choices': [{'delta': {'content': 'partial'}, 'finish_reason': 'length'}]})),
    (OpenAICompatibleProvider, frame({'choices': [{'delta': {'tool_calls': [{'arguments': 'private'}]}}]})),
    (AnthropicMessagesProvider, frame({'type': 'message_stop'})),
], ids=["disconnect", "refusal", "mismatch", "oversize", "length", "tool", "missing-stop"])
def test_stream_failure_never_returns_or_retries(monkeypatch, cls, body):
    provider, calls = install(monkeypatch, cls, body)
    with pytest.raises(ProviderError) as caught:
        provider.generate_stream(request_payload(), lambda _: None, lambda _: None)
    assert len(calls) == 1
    assert 'private' not in str(caught.value)


def test_plan_incremental_callback_retains_terminal_validation():
    chunks, activity = [], []
    body = event('response.reasoning_text.delta', delta='hidden-secret')
    body += event('response.output_text.delta', delta='{"ok":true}') + completed()
    result = fixture_provider(body).generate_stream(request_payload(), chunks.append, activity.append)
    assert result.content == '{"ok":true}' and chunks == ['{"ok":true}'] and activity == ['thinking']

def test_callback_runs_before_reading_terminal_frame(monkeypatch):
    chunks = []
    class IncrementalResponse(io.BytesIO):
        def readline(self, size=-1):
            line = super().readline(size)
            if b'response.completed' in line:
                assert chunks == ['{"ok":true}']
            return line
    body = frame({'type': 'response.output_text.delta', 'delta': '{"ok":true}'}) + frame(response_terminal())
    monkeypatch.setattr('storygraph.services.llm_provider.request.urlopen', lambda *_a, **_k: IncrementalResponse(body))
    provider = ResponsesProvider(base_url='https://synthetic.invalid/v1', api_key='fixture', model='synthetic')
    assert provider.generate_stream(request_payload(), chunks.append).content == '{"ok":true}'

@pytest.mark.parametrize('metadata,expected', [
    ({}, None),
    ({'supported_reasoning_levels': []}, []),
    ({'supported_reasoning_levels': [{'effort': 'high'}, {'effort': 'private-secret'}]}, ['high']),
])
def test_plan_model_catalog_effort_metadata_is_safe(metadata, expected):
    body = json.dumps({'models': [{'slug': 'synthetic', 'display_name': 'Synthetic',
                                  'visibility': 'list', **metadata}]}).encode()
    model = fixture_provider(body).list_models()[0]
    if expected is None:
        assert 'reasoning_efforts' not in model
    else:
        assert model['reasoning_efforts'] == expected
    assert 'private-secret' not in json.dumps(model)

@pytest.mark.parametrize('stream', [False, True])
def test_official_openai_chat_effort_wire(monkeypatch, stream):
    captured = []
    text = '{"ok":true}'
    terminal = {'choices': [{'finish_reason': 'stop', 'message': {'content': text}}]}
    stream_body = frame({'choices': [{'index': 0, 'delta': {'content': text}, 'finish_reason': 'stop'}]}) + b'data: [DONE]\n\n'
    def open_response(req, **kwargs):
        captured.append(json.loads(req.data))
        return io.BytesIO(stream_body if stream else json.dumps(terminal).encode())
    monkeypatch.setattr('storygraph.services.llm_provider.request.urlopen', open_response)
    provider = OpenAICompatibleProvider(base_url='https://api.openai.com/v1', api_key='fixture',
                                       model='gpt-6.2-astra', reasoning_effort='high')
    req = LLMRequest(model='gpt-6.2-astra', messages=[LLMMessage('user', 'JSON')], max_tokens=777)
    result = provider.generate_stream(req) if stream else provider.generate(req)
    assert result.content == text
    wire = captured[0]
    assert wire['reasoning_effort'] == 'high' and wire['max_completion_tokens'] == 777
    assert 'max_tokens' not in wire and 'temperature' not in wire and 'thinking' not in wire


@pytest.mark.parametrize('model,adaptive', [
    ('claude-opus-4-6', True), ('claude-sonnet-4-6', True),
    ('claude-opus-4-7', True), ('claude-opus-4-8', True),
    ('claude-opus-4-6-20260205', True), ('claude-opus-5', False), ('claude-sonnet-5', False),
])
@pytest.mark.parametrize('stream', [False, True])
def test_official_anthropic_effort_wire(monkeypatch, model, adaptive, stream):
    captured = []
    terminal = {'type': 'message', 'role': 'assistant', 'stop_reason': 'end_turn',
                'content': [{'type': 'text', 'text': '{"ok":true}'}]}
    stream_body = b''.join(map(frame, [
        {'type': 'message_start', 'message': {'type': 'message', 'role': 'assistant'}},
        {'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}},
        {'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'text_delta', 'text': '{"ok":true}'}},
        {'type': 'content_block_stop', 'index': 0},
        {'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'}},
        {'type': 'message_stop'},
    ]))
    def open_response(req, **kwargs):
        captured.append(json.loads(req.data))
        return io.BytesIO(stream_body if stream else json.dumps(terminal).encode())
    monkeypatch.setattr('storygraph.services.llm_provider.request.urlopen', open_response)
    provider = AnthropicMessagesProvider(base_url='https://api.anthropic.com/v1', api_key='fixture',
                                        model=model, reasoning_effort='high')
    req = LLMRequest(model=model, messages=[LLMMessage('user', 'JSON')], max_tokens=777)
    result = provider.generate_stream(req) if stream else provider.generate(req)
    assert result.content == '{"ok":true}'
    wire = captured[0]
    assert wire['output_config'] == {'effort': 'high'} and wire['max_tokens'] == 777
    assert 'temperature' not in wire and 'reasoning_effort' not in wire
    assert wire.get('thinking') == ({'type': 'adaptive'} if adaptive else None)

def test_nonstreaming_gateway_can_finish_the_single_requested_chat_response(monkeypatch):
    class PlainJson(io.BytesIO):
        headers = {"Content-Type": "application/json; charset=utf-8"}
    calls = []
    def respond(req, **kwargs):
        calls.append(req)
        return PlainJson(b'{"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]}')
    monkeypatch.setattr("storygraph.services.llm_provider.request.urlopen",respond)
    provider=OpenAICompatibleProvider(base_url="https://synthetic.invalid",api_key="fixture",model="synthetic")
    deltas=[]
    assert provider.generate_stream(request_payload(),deltas.append,None).content == "ok"
    assert len(calls)==1 and deltas==[]

@pytest.mark.parametrize(("cls","host","model"),[
    (OpenAICompatibleProvider,"api.openai.com","gpt-6.2-astra"),
    (ResponsesProvider,"api.openai.com","gpt-6.2-sol"),
    (AnthropicMessagesProvider,"api.anthropic.com","claude-opus-4-7"),
])
def test_official_reasoning_model_default_uses_compatible_wire_without_forcing_effort(monkeypatch,cls,host,model):
    calls=[]
    class PlainJson(io.BytesIO):
        headers={"Content-Type":"application/json"}
    def respond(req,**kwargs):
        calls.append(json.loads(req.data))
        if cls is OpenAICompatibleProvider:
            body={"choices":[{"finish_reason":"stop","message":{"content":"answer"}}]}
        elif cls is ResponsesProvider:
            body=response_terminal("answer")["response"]
        else:
            body={"type":"message","role":"assistant","stop_reason":"end_turn","content":[{"type":"text","text":"answer"}]}
        return PlainJson(json.dumps(body).encode())
    monkeypatch.setattr("storygraph.services.llm_provider.request.urlopen",respond)
    provider=cls(base_url=f"https://{host}/v1",api_key="fixture",model=model)
    req=LLMRequest(model=model,messages=[LLMMessage("user","Reply")],response_format=None,max_tokens=512)
    assert provider.generate_stream(req).content=="answer"
    assert "temperature" not in calls[0]
    assert not {"reasoning","reasoning_effort","thinking","output_config"} & calls[0].keys()
    if cls is OpenAICompatibleProvider:
        assert calls[0]["max_completion_tokens"]==512 and "max_tokens" not in calls[0]
