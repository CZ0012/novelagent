"""LLM provider interfaces and OpenAI-compatible HTTP client."""

from __future__ import annotations

from dataclasses import dataclass, field
from http.client import HTTPException
import json
import re
from typing import Any, Protocol
from urllib import error, request
from urllib.parse import urlsplit

from storygraph.core.agent_config import ReasoningEffort, ThinkingMode, validate_thinking_mode
from storygraph.core.reasoning_capabilities import anthropic_efforts, official_endpoint, base_model_name, openai_efforts


@dataclass(frozen=True)
class LLMMessage:
    role: str
    content: str


@dataclass(frozen=True)
class LLMRequest:
    messages: list[LLMMessage]
    model: str
    temperature: float = 0.2
    max_tokens: int | None = 2048
    response_format: str | None = "json_object"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMResponse:
    content: str
    raw: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    def generate(self, request: LLMRequest) -> LLMResponse:
        ...


class ProviderError(RuntimeError):
    """Safe outcome classification; never carries provider bodies or reasons."""

    def __init__(self, category: str, *, outcome_known: bool, status: int | None = None):
        categories = {"invalid_response", "incomplete_response", "unsupported_output", "connection_error",
            "plan_not_eligible", "plan_usage_limit", "plan_usage_unavailable", "plan_permission_required",
            "invalid_credentials", "rate_limit", "endpoint_not_found", "invalid_request", "json_mode_input_required", "provider_unavailable", "request_failed"}
        self.category = category if category in categories else "request_failed"
        self.outcome_known = outcome_known is True
        self.allow_format_retry = True
        self.status = status if isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599 else None
        guidance = ("Check the provider address, network, and timeout settings, then retry."
                    if self.category == "connection_error" else "The provider did not return complete supported text.")
        if self.status is not None:
            _, guidance = _http_error_guidance(self.status)
        guidance = {
            "plan_not_eligible": "ChatGPT plan usage is unavailable for this account or workspace.",
            "plan_usage_limit": "ChatGPT plan app usage is limited. Review ChatGPT settings Usage before trying again.",
            "plan_usage_unavailable": "ChatGPT plan usage availability could not be checked. Try again later.",
            "plan_permission_required": "Sign in to the selected ChatGPT account and authorize ChatGPT plan usage.",
        }.get(self.category, guidance)
        prefix = f"LLM provider HTTP {self.status}" if self.status is not None else "LLM provider"
        super().__init__(f"{prefix} [{self.category}]: {guidance}")


class OpenAICompatibleProvider:
    """Small Chat Completions client for third-party OpenAI-compatible APIs."""

    protocol = "chat_completions"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60.0,
        json_mode: bool = True,
        thinking_mode: ThinkingMode = "provider_default",
        reasoning_effort: ReasoningEffort | None = None,
    ) -> None:
        try:
            parsed_url = urlsplit(base_url)
        except ValueError:
            raise ValueError("Invalid provider HTTP(S) address") from None
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc or parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment:
            raise ValueError("Provider address must be an HTTP(S) URL without credentials, query or fragment")
        if not base_url:
            raise ValueError("base_url is required")
        if not api_key:
            raise ValueError("api_key is required")
        if not model:
            raise ValueError("model is required")
        validate_thinking_mode(base_url, self.protocol, thinking_mode, reasoning_effort, model=model)
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.json_mode = json_mode
        self.thinking_mode = thinking_mode
        self.reasoning_effort = reasoning_effort

    def generate(self, request_payload: LLMRequest) -> LLMResponse:
        return self._generate(request_payload)

    def generate_stream(self, request_payload: LLMRequest, on_text_delta=None, on_activity=None) -> LLMResponse:
        """Callbacks are internal command fragments and finite activity signals only."""
        return self._generate(request_payload, on_text_delta, on_activity, stream=True)

    def _generate(self, request_payload: LLMRequest, on_text_delta=None, on_activity=None, *, stream=False) -> LLMResponse:
        validate_thinking_mode(self.base_url, self.protocol, self.thinking_mode, self.reasoning_effort, model=request_payload.model or self.model)
        payload: dict[str, Any] = {
            "model": request_payload.model or self.model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in request_payload.messages
            ],
            "temperature": request_payload.temperature,
        }
        if request_payload.max_tokens is not None:
            payload["max_tokens"] = request_payload.max_tokens
        _reject_extra(request_payload)
        official_openai = official_endpoint(self.base_url, "api.openai.com")
        if official_openai and openai_efforts(payload["model"]):
            payload.pop("temperature", None)
            if "max_tokens" in payload:
                payload["max_completion_tokens"] = payload.pop("max_tokens")
        if self.thinking_mode != "provider_default" and not official_openai:
            payload["thinking"] = {"type": self.thinking_mode}
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.json_mode and request_payload.response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}

        if stream:
            payload["stream"] = True
        body = json.dumps(payload).encode("utf-8")
        http_request = request.Request(
            self._chat_completions_url(),
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        if stream:
            http_request.add_header("Accept", "text/event-stream")
        parsed = self._read_stream_response(http_request, on_text_delta, on_activity) if stream else self._read_json_response(http_request)
        if not isinstance(parsed, dict) or parsed.get("error"):
            raise _invalid_response()
        try:
            choice = parsed["choices"][0]
            if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
                raise _invalid_response()
            if choice.get("finish_reason") not in (None, "stop"):
                raise _invalid_response("incomplete_response")
            if choice["message"].get("refusal") or choice["message"].get("tool_calls"):
                raise _invalid_response("unsupported_output")
            content = parsed["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise _invalid_response() from None
        if not isinstance(content, str):
            raise _invalid_response()
        if not content.strip():
            raise _invalid_response()
        return LLMResponse(content=content, raw=_safe_response_metadata(parsed, self.api_key))

    def list_models(self) -> list[dict[str, str]]:
        base = _protocol_base(self.base_url)
        http_request = request.Request(
            f"{base}/models",
            headers={**self._auth_headers(), "Accept": "application/json"},
            method="GET",
        )
        parsed = self._read_json_response(http_request)
        if not isinstance(parsed, dict) or not isinstance(parsed.get("data"), list):
            raise _invalid_response()
        identifiers = {
            item["id"] for item in parsed["data"]
            if isinstance(item, dict) and isinstance(item.get("id"), str)
            and 0 < len(item["id"]) <= 200 and not any(ord(c) < 32 for c in item["id"])
            and self.api_key not in item["id"]
        }
        if len(identifiers) > 1000:
            raise _invalid_response()
        return [{"id": identifier} for identifier in sorted(identifiers)]

    def _read_json_response(self, http_request: request.Request) -> Any:
        try:
            with request.urlopen(http_request, timeout=self.timeout_seconds) as response:
                response_bytes = response.read()
        except error.HTTPError as exc:
            # Provider bodies and error reasons may echo credentials or private prose.
            category, _ = _http_error_guidance(exc.code)
            exc.close()
            raise ProviderError(category, outcome_known=True, status=exc.code) from None
        except (error.URLError, TimeoutError, OSError, ValueError, HTTPException):
            raise ProviderError("connection_error", outcome_known=False) from None
        if not isinstance(response_bytes, (bytes, bytearray)):
            raise _invalid_response()
        try:
            response_body = response_bytes.decode("utf-8")
        except UnicodeError:
            raise _invalid_response() from None

        try:
            parsed = json.loads(response_body)
        except json.JSONDecodeError:
            raise _invalid_response() from None
        return parsed

    def _read_stream_response(self, http_request, on_text_delta, on_activity):
        try:
            with request.urlopen(http_request, timeout=self.timeout_seconds) as response:
                # Some compatible gateways answer a streaming request with one
                # complete JSON envelope. Validate that original result through
                # the regular protocol parser without making another request.
                headers = getattr(response, "headers", None)
                content_type = headers.get("Content-Type", "") if headers is not None else ""
                if content_type.split(";", 1)[0].strip().lower() == "application/json":
                    body = response.read(MAX_STREAM_BYTES + 1)
                    if len(body) > MAX_STREAM_BYTES:
                        raise ProviderError("invalid_response", outcome_known=False)
                    return json.loads(body)
                return _collect_stream(response, self.protocol, on_text_delta, on_activity)
        except error.HTTPError as exc:
            category, _ = _http_error_guidance(exc.code)
            exc.close()
            raise ProviderError(category, outcome_known=True, status=exc.code) from None
        except (error.URLError, TimeoutError, OSError, HTTPException):
            raise ProviderError("connection_error", outcome_known=False) from None
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError("invalid_response", outcome_known=False) from None

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _chat_completions_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{_protocol_base(self.base_url)}/chat/completions"


def _http_error_guidance(status: int) -> tuple[str, str]:
    if status in {401, 403}:
        return "invalid_credentials", "Check your provider API key and model access."
    if status == 429:
        return "rate_limit", "Check provider quota or wait before retrying."
    if status == 404:
        return "endpoint_not_found", "Check the provider base URL and configured model identifier."
    if status in {400, 413, 422}:
        return "invalid_request", "Check model support, JSON mode, and the selected context size."
    if status >= 500:
        return "provider_unavailable", "The provider is unavailable; retry later."
    return "request_failed", "Check provider settings and retry."


def _protocol_base(url: str) -> str:
    for suffix in ("/chat/completions", "/responses", "/messages"):
        if url.endswith(suffix):
            return url[:-len(suffix)]
    return url


def _invalid_response(category="invalid_response") -> RuntimeError:
    return ProviderError(category, outcome_known=True)


def _reject_extra(payload: LLMRequest) -> None:
    if payload.extra:
        raise ValueError("Custom provider request fields are unsupported")


def _safe_response_metadata(parsed: dict, secret: str) -> dict:
    # No provider payload, hidden thinking, tool arguments or echoed credentials escape.
    model = parsed.get("model")
    return {"model": model} if isinstance(model, str) and len(model) <= 200 and secret not in model else {}


def _enable_responses_json_object(payload):
    # Responses validates the input array separately from top-level instructions.
    if not any(re.search(r"\bjson\b", item["content"], re.IGNORECASE) for item in payload["input"]):
        payload["input"].insert(0, {"role": "developer", "content": "Return the requested JSON object."})
    payload["text"] = {"format": {"type": "json_object"}}


class ResponsesProvider(OpenAICompatibleProvider):
    """Responses text transport. No implicit tools, history storage, polling or retries."""

    protocol = "responses"

    def _generate(self, request_payload: LLMRequest, on_text_delta=None, on_activity=None, *, stream=False) -> LLMResponse:
        validate_thinking_mode(self.base_url, self.protocol, self.thinking_mode, self.reasoning_effort, model=request_payload.model or self.model)
        _reject_extra(request_payload)
        payload = {
            "model": request_payload.model or self.model,
            "instructions": "\n\n".join(m.content for m in request_payload.messages if m.role in {"system", "developer"}),
            "input": [{"role": m.role, "content": m.content} for m in request_payload.messages if m.role not in {"system", "developer"}],
            "temperature": request_payload.temperature,
            "store": False,
        }
        if request_payload.max_tokens is not None:
            payload["max_output_tokens"] = request_payload.max_tokens
        if self.json_mode and request_payload.response_format == "json_object":
            _enable_responses_json_object(payload)
        if official_endpoint(self.base_url, "api.openai.com") and openai_efforts(payload["model"]):
            payload.pop("temperature", None)
        if self.reasoning_effort is not None:
            payload.pop("temperature", None)
            payload["reasoning"] = {"effort": self.reasoning_effort}
        if stream:
            payload["stream"] = True
        http_request = request.Request(f"{_protocol_base(self.base_url)}/responses",
            data=json.dumps(payload).encode("utf-8"),
            headers={**self._auth_headers(), "Content-Type": "application/json"}, method="POST")
        if stream:
            http_request.add_header("Accept", "text/event-stream")
        parsed = self._read_stream_response(http_request, on_text_delta, on_activity) if stream else self._read_json_response(http_request)
        if not isinstance(parsed, dict) or parsed.get("error") or parsed.get("status") != "completed":
            raise _invalid_response("incomplete_response")
        output = parsed.get("output")
        if not isinstance(output, list):
            raise _invalid_response()
        texts = []
        for item in output:
            if not isinstance(item, dict):
                raise _invalid_response()
            if item.get("type") == "reasoning":
                continue
            if item.get("type") != "message" or item.get("role") != "assistant" or item.get("status", "completed") != "completed":
                raise _invalid_response("unsupported_output")
            blocks = item.get("content")
            if not isinstance(blocks, list):
                raise _invalid_response()
            for block in blocks:
                if not isinstance(block, dict) or block.get("type") != "output_text" or not isinstance(block.get("text"), str):
                    raise _invalid_response("unsupported_output")
                texts.append(block["text"])
        content = "".join(texts)
        if not content.strip():
            raise _invalid_response()
        return LLMResponse(content=content, raw=_safe_response_metadata(parsed, self.api_key))


class AnthropicMessagesProvider(OpenAICompatibleProvider):
    """Anthropic Messages transport for providers explicitly exposing that protocol."""

    protocol = "anthropic_messages"

    def _auth_headers(self) -> dict[str, str]:
        return {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}

    def _generate(self, request_payload: LLMRequest, on_text_delta=None, on_activity=None, *, stream=False) -> LLMResponse:
        validate_thinking_mode(self.base_url, self.protocol, self.thinking_mode, self.reasoning_effort, model=request_payload.model or self.model)
        _reject_extra(request_payload)
        payload = {
            "model": request_payload.model or self.model,
            "system": "\n\n".join(m.content for m in request_payload.messages if m.role in {"system", "developer"}),
            "messages": [{"role": m.role, "content": m.content} for m in request_payload.messages if m.role not in {"system", "developer"}],
            "max_tokens": request_payload.max_tokens or 2048,
            "temperature": request_payload.temperature,
        }
        if any(m["role"] not in {"user", "assistant"} for m in payload["messages"]):
            raise ValueError("Unsupported message role")
        if official_endpoint(self.base_url, "api.anthropic.com") and anthropic_efforts(payload["model"]):
            payload.pop("temperature", None)
        if self.reasoning_effort is not None:
            payload.pop("temperature", None)
            payload["output_config"] = {"effort": self.reasoning_effort}
            if base_model_name(payload["model"]) in {"claude-opus-4-6", "claude-sonnet-4-6", "claude-opus-4-7", "claude-opus-4-8"}:
                payload["thinking"] = {"type": "adaptive"}
        if stream:
            payload["stream"] = True
        http_request = request.Request(f"{_protocol_base(self.base_url)}/messages",
            data=json.dumps(payload).encode("utf-8"),
            headers={**self._auth_headers(), "Content-Type": "application/json"}, method="POST")
        if stream:
            http_request.add_header("Accept", "text/event-stream")
        parsed = self._read_stream_response(http_request, on_text_delta, on_activity) if stream else self._read_json_response(http_request)
        if not isinstance(parsed, dict) or parsed.get("type") != "message" or parsed.get("role") != "assistant":
            raise _invalid_response()
        if parsed.get("stop_reason") not in ("end_turn", "stop_sequence"):
            raise _invalid_response("incomplete_response")
        blocks = parsed.get("content")
        if not isinstance(blocks, list):
            raise _invalid_response()
        texts = []
        for block in blocks:
            if not isinstance(block, dict):
                raise _invalid_response()
            if block.get("type") in ("thinking", "redacted_thinking"):
                continue
            if block.get("type") != "text" or not isinstance(block.get("text"), str):
                raise _invalid_response("unsupported_output")
            texts.append(block["text"])
        content = "".join(texts)
        if not content.strip():
            raise _invalid_response()
        return LLMResponse(content=content, raw=_safe_response_metadata(parsed, self.api_key))

# Bound bytes before decoding or parsing provider-controlled SSE frames.
MAX_STREAM_BYTES = 8 * 1024 * 1024
MAX_STREAM_EVENT_BYTES = 1024 * 1024


def _sse_events(response):
    total = size = 0
    lines = []
    try:
        while True:
            line = response.readline(MAX_STREAM_EVENT_BYTES + 1)
            if not line:
                if lines:
                    raise ProviderError("incomplete_response", outcome_known=False)
                return
            total += len(line)
            size += len(line)
            if total > MAX_STREAM_BYTES or size > MAX_STREAM_EVENT_BYTES:
                raise ProviderError("invalid_response", outcome_known=False)
            line = line.decode("utf-8").rstrip("\r\n")
            if line:
                if line.startswith("data:"):
                    lines.append(line[5:].lstrip(" "))
                continue
            size = 0
            if not lines:
                continue
            data, lines = "\n".join(lines), []
            if data == "[DONE]":
                yield None
                return
            event = json.loads(data)
            if not isinstance(event, dict):
                raise ValueError()
            yield event
    except (ValueError, TypeError, UnicodeError):
        raise ProviderError("invalid_response", outcome_known=False) from None


def _collect_stream(response, protocol, on_text_delta=None, on_activity=None):
    texts = []
    terminal = None
    stopped = False
    done = False
    started = False
    blocks = {}

    def emit(text):
        if not isinstance(text, str):
            raise ProviderError("invalid_response", outcome_known=False)
        texts.append(text)
        if text and on_text_delta:
            on_text_delta(text)

    def thinking():
        if on_activity:
            on_activity("thinking")

    for event in _sse_events(response):
        if event is None:
            done = True
            break
        if event.get("error") or event.get("type") == "error":
            raise ProviderError("request_failed", outcome_known=True)
        if protocol == "responses":
            kind = event.get("type", "")
            if kind in {"response.failed", "response.incomplete"}:
                raise ProviderError("incomplete_response", outcome_known=True)
            if kind in {"response.refusal.delta", "response.refusal.done"}:
                raise ProviderError("unsupported_output", outcome_known=True)
            if kind == "response.output_text.delta":
                emit(event.get("delta"))
            elif kind.startswith("response.reasoning"):
                thinking()
            elif kind == "response.output_item.added":
                item = event.get("item", {})
                if not isinstance(item, dict):
                    raise ProviderError("invalid_response", outcome_known=False)
                if item.get("type") == "reasoning":
                    thinking()
                elif item.get("type") != "message":
                    raise ProviderError("unsupported_output", outcome_known=True)
            elif kind == "response.completed":
                terminal = event.get("response")
                break
        elif protocol == "chat_completions":
            choices = event.get("choices")
            if not isinstance(choices, list) or len(choices) > 1:
                raise ProviderError("invalid_response", outcome_known=False)
            if not choices:
                continue  # usage-only chunk
            choice = choices[0]
            if not isinstance(choice, dict) or choice.get("index", 0) != 0 or stopped:
                raise ProviderError("invalid_response", outcome_known=False)
            delta = choice.get("delta", {})
            if not isinstance(delta, dict):
                raise ProviderError("invalid_response", outcome_known=False)
            if delta.get("tool_calls") or delta.get("function_call") or delta.get("refusal"):
                raise ProviderError("unsupported_output", outcome_known=True)
            if delta.get("reasoning_content") or delta.get("reasoning"):
                thinking()
            if delta.get("content") is not None:
                emit(delta["content"])
            finish = choice.get("finish_reason")
            if finish is not None:
                if finish != "stop":
                    raise ProviderError("incomplete_response", outcome_known=True)
                stopped = True
                terminal = {"choices": [{"finish_reason": "stop", "message": {"content": "".join(texts)}}]}
        else:
            kind = event.get("type")
            if kind == "message_start":
                if started:
                    raise ProviderError("invalid_response", outcome_known=False)
                started = True
                message = event.get("message", {})
                if not isinstance(message, dict) or message.get("type") != "message" or message.get("role") != "assistant":
                    raise ProviderError("invalid_response", outcome_known=False)
            elif kind == "content_block_start":
                if not started or stopped:
                    raise ProviderError("invalid_response", outcome_known=False)
                block = event.get("content_block", {})
                if not isinstance(block, dict):
                    raise ProviderError("invalid_response", outcome_known=False)
                block_type = block.get("type")
                index = event.get("index")
                if not isinstance(index, int) or index in blocks:
                    raise ProviderError("invalid_response", outcome_known=False)
                blocks[index] = block_type
                if block_type == "text":
                    emit(block.get("text", ""))
                elif block_type in {"thinking", "redacted_thinking"}:
                    thinking()
                else:
                    raise ProviderError("unsupported_output", outcome_known=True)
            elif kind == "content_block_delta":
                delta = event.get("delta", {})
                if not isinstance(delta, dict) or stopped:
                    raise ProviderError("invalid_response", outcome_known=False)
                block_type = blocks.get(event.get("index"))
                if delta.get("type") == "text_delta" and block_type == "text":
                    emit(delta.get("text"))
                elif delta.get("type") in {"thinking_delta", "signature_delta"} and block_type in {"thinking", "redacted_thinking"}:
                    thinking()
                else:
                    raise ProviderError("unsupported_output", outcome_known=True)
            elif kind == "content_block_stop":
                index = event.get("index")
                if index not in blocks:
                    raise ProviderError("invalid_response", outcome_known=False)
                blocks[index] = "closed"
            elif kind == "message_delta":
                delta = event.get("delta")
                if not started or not isinstance(delta, dict):
                    raise ProviderError("invalid_response", outcome_known=False)
                stop = delta.get("stop_reason")
                if stop not in {"end_turn", "stop_sequence"}:
                    raise ProviderError("incomplete_response", outcome_known=True)
                stopped = True
            elif kind == "message_stop":
                if not stopped:
                    raise ProviderError("incomplete_response", outcome_known=False)
                terminal = {"type": "message", "role": "assistant", "stop_reason": "end_turn",
                            "content": [{"type": "text", "text": "".join(texts)}]}
                break
    if not isinstance(terminal, dict) or (protocol == "chat_completions" and not done):
        raise ProviderError("incomplete_response", outcome_known=False)
    if protocol == "responses" and texts:
        output = terminal.get("output", [])
        final = "".join(block.get("text", "") for item in output if isinstance(item, dict)
                        for block in item.get("content", []) if isinstance(block, dict) and block.get("type") == "output_text")
        if final != "".join(texts):
            raise ProviderError("invalid_response", outcome_known=True)
    return terminal
