"""Linear, ephemeral public projection of an internal Main JSON command."""
import json
import queue
import re
import threading
from collections import deque
from typing import Any, Callable, Literal, TypedDict


class StatusEvent(TypedDict):
    type: Literal["status"]
    status: Literal["working", "thinking"]


class TextDeltaEvent(TypedDict):
    type: Literal["text_delta"]
    text: str


class TextResetEvent(TypedDict):
    type: Literal["text_reset"]


class ToolActivityEvent(TypedDict):
    type: Literal["tool_activity"]
    tool: str  # Validated AuthoringToolAction.tool; never arguments/results.
    status: Literal["started", "completed"]


class ResultEvent(TypedDict):
    type: Literal["result"]
    result: dict[str, Any]  # The unchanged authoring-session HTTP envelope.


class ErrorEvent(TypedDict):
    type: Literal["error"]
    category: str
    detail: str


PublicTurnEvent = StatusEvent | TextDeltaEvent | TextResetEvent | ToolActivityEvent | ResultEvent | ErrorEvent


class PublicEventBuffer:
    """Bounded, nonblocking observer backlog; adjacent deltas merge on read.

    Appending a fragment never recopies the existing text. Both queued records
    and total text are bounded independently of the client read rate.
    """
    def __init__(self, max_events=64, max_text=120000):
        self.rows, self.lock = deque(), threading.Lock()
        self.max_events, self.max_text, self.text_size = max_events, max_text, 0

    def put_nowait(self, event):
        with self.lock:
            text = event.get("text", "") if event["type"] == "text_delta" else ""
            merge = bool(text and self.rows and self.rows[-1]["type"] == "text_delta")
            if self.text_size + len(text) > self.max_text or (not merge and len(self.rows) >= self.max_events):
                raise queue.Full
            if merge:
                self.rows[-1]["parts"].append(text)
            elif event["type"] == "text_delta":
                self.rows.append({"type": "text_delta", "parts": [text]})
            else:
                self.rows.append(event)
            self.text_size += len(text)

    def get_nowait(self):
        with self.lock:
            if not self.rows:
                raise queue.Empty
            row = self.rows.popleft()
            if row["type"] == "text_delta":
                text = "".join(row["parts"])
                self.text_size -= len(text)
                return {"type": "text_delta", "text": text}
            return row

    def empty(self):
        with self.lock:
            return not self.rows


class FinishTextProjection:
    """Incremental JSON token/path parser; only root finish.args.message is public.

    The projection is provisional, never persisted. Normal schema, tool, scope and
    language checks still decide the canonical response. Invalid prefixes reset it.
    """
    def __init__(self, emit: Callable[[PublicTurnEvent], None]):
        self.emit = emit
        self.chunks, self.length = [], 0
        self.stack, self.root = [], "value"
        self.mode, self.path = None, ()
        self.string_chars, self.literal = [], []
        self.escape, self.unicode_digits, self.high = False, None, None
        self.tool, self.message, self.shown = None, [], 0
        self.meaningful = False
        self.invalid = False
        self.characters_processed = 0
        self.envelope, self.header = "leading", []
        self.last_json_char, self.backticks, self.closing_ticks = "", 0, 0

    @property
    def raw(self):
        return "".join(self.chunks)

    def reset(self):
        if self.shown:
            self.emit({"type": "text_reset"})
        self.shown = 0

    def feed(self, delta, *, final=False):
        if self.invalid:
            return
        self.chunks.append(delta)
        self.length += len(delta)
        if self.length > 120000:
            self.invalid = True
            self.reset()
            return
        try:
            for char in delta:
                self.characters_processed += 1
                self._envelope_char(char)
            if final:
                if self.mode == "literal":
                    self._end_literal()
                if self.mode is not None or self.stack or self.root != "end":
                    raise ValueError("incomplete")
                if self.envelope not in {"plain", "closed"}:
                    raise ValueError("incomplete_fence")
        except (ValueError, RecursionError):
            self.invalid = True
            self.reset()
            return
        if self.tool == "finish" and self.meaningful and len(self.message) > self.shown:
            suffix = "".join(self.message[self.shown:])
            # Whitespace alone is not a meaningful public preview.
            if suffix.strip() or self.shown:
                self.emit({"type": "text_delta", "text": suffix})
                self.shown = len(self.message)

    def _envelope_char(self, char):
        if self.envelope == "leading":
            if char in " \t\r\n":
                return
            if char == "`":
                self.envelope = "header"
                self.header.append(char)
                return
            self.envelope = "plain"
        if self.envelope == "header":
            self.header.append(char)
            if char == "\n":
                if re.fullmatch(r"```(?:json)?[ \t]*\r?\n", "".join(self.header)) is None:
                    raise ValueError("fence_header")
                self.envelope = "fenced"
            return
        if self.envelope == "closed":
            if char not in " \t\r\n":
                raise ValueError("fence_trailing")
            return
        if self.envelope == "closing":
            if char != "`":
                raise ValueError("fence_close")
            self.closing_ticks += 1
            if self.closing_ticks == 3:
                self.envelope = "closed"
            return
        if self.envelope == "fenced":
            if char == "`" and self.root == "end" and not self.stack and self.mode is None:
                if self.last_json_char != "\n":
                    raise ValueError("fence_newline")
                self.envelope, self.closing_ticks = "closing", 1
                return
            self.backticks = self.backticks + 1 if char == "`" else 0
            if self.backticks == 3:
                raise ValueError("nested_fence")
            self.last_json_char = char
        self._char(char)

    def _done_value(self):
        if not self.stack:
            self.root = "end"
        else:
            self.stack[-1]["expect"] = "comma"

    def _value_path(self):
        if not self.stack:
            return ()
        frame = self.stack[-1]
        return frame["path"] + (frame.get("key") if frame["kind"] == "{" else None,)

    def _start_string(self, path, *, key=False):
        self.mode, self.path = "key" if key else "string", path
        self.string_chars = []
        self.escape, self.unicode_digits, self.high = False, None, None

    def _append_string(self, char):
        point = ord(char)
        if self.high is not None:
            if not 0xDC00 <= point <= 0xDFFF:
                raise ValueError("surrogate")
            char = chr(0x10000 + ((self.high - 0xD800) << 10) + point - 0xDC00)
            self.high = None
        elif 0xD800 <= point <= 0xDBFF:
            self.high = point
            return
        elif 0xDC00 <= point <= 0xDFFF:
            raise ValueError("surrogate")
        if self.mode == "key" or self.path == ("tool",):
            self.string_chars.append(char)
        elif self.path == ("args", "message"):
            self.message.append(char)
            if char.strip():
                self.meaningful = True

    def _string_char(self, char):
        if self.unicode_digits is not None:
            if char not in "0123456789abcdefABCDEF":
                raise ValueError("unicode")
            self.unicode_digits += char
            if len(self.unicode_digits) == 4:
                self._append_string(chr(int(self.unicode_digits, 16)))
                self.unicode_digits = None
            return
        if self.escape:
            self.escape = False
            if char == "u":
                self.unicode_digits = ""
            else:
                escapes = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
                if char not in escapes:
                    raise ValueError("escape")
                self._append_string(escapes[char])
            return
        if char == "\\":
            self.escape = True
        elif char == '"':
            if self.high is not None:
                raise ValueError("surrogate")
            if self.mode == "key":
                frame = self.stack[-1]
                key = "".join(self.string_chars)
                if key in frame["seen"]:
                    raise ValueError("duplicate")
                frame["seen"].add(key)
                frame["key"], frame["expect"] = key, "colon"
            else:
                if self.path == ("tool",):
                    self.tool = "".join(self.string_chars)
                self._done_value()
            self.mode = None
        else:
            if ord(char) < 32:
                raise ValueError("control")
            self._append_string(char)

    def _end_literal(self):
        token = "".join(self.literal)
        value = json.loads(token, parse_constant=lambda value: (_ for _ in ()).throw(ValueError("constant")))
        if isinstance(value, (list, dict, str)):
            raise ValueError("literal")
        self.mode = None
        self._done_value()

    def _char(self, char):
        if self.mode in {"string", "key"}:
            self._string_char(char)
            return
        if self.mode == "literal":
            if char not in ",]} \t\r\n":
                self.literal.append(char)
                return
            self._end_literal()
            # The delimiter still belongs to the enclosing structural grammar.
        if char in " \t\r\n":
            return
        if not self.stack:
            if self.root == "end":
                raise ValueError("trailing")
            expect = "value"
        else:
            frame = self.stack[-1]
            expect = frame["expect"]
            if expect in {"key", "key_or_end"}:
                if char == "}" and expect == "key_or_end":
                    self.stack.pop()
                    self._done_value()
                elif char == '"':
                    self._start_string((), key=True)
                else:
                    raise ValueError("key")
                return
            if expect == "colon":
                if char != ":":
                    raise ValueError("colon")
                frame["expect"] = "value"
                return
            if expect == "comma":
                closing = "}" if frame["kind"] == "{" else "]"
                if char == closing:
                    self.stack.pop()
                    self._done_value()
                elif char == ",":
                    frame["expect"] = "key" if frame["kind"] == "{" else "value"
                else:
                    raise ValueError("separator")
                return
            if expect == "value_or_end" and char == "]":
                self.stack.pop()
                self._done_value()
                return
        path = self._value_path()
        if char in "{[":
            if len(self.stack) >= 64:
                raise ValueError("depth")
            self.stack.append({"kind": char, "path": path,
                "expect": "key_or_end" if char == "{" else "value_or_end", "seen": set()})
        elif char == '"':
            self._start_string(path)
        elif char in "-0123456789tfn":
            self.mode, self.literal = "literal", [char]
        else:
            raise ValueError("value")
