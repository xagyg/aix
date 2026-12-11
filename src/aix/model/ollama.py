"""A local model as the thinking unit, through Ollama's chat API (https://ollama.com).

Needs Ollama running (it listens on http://localhost:11434 by default; set ``OLLAMA_HOST`` to change that) and a
model that supports tool calling, such as ``qwen3-coder`` (``ollama pull qwen3-coder``). Uses only the standard
library, so no extra package is needed. Nothing leaves the machine.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Optional, Sequence

from . import ModelTurn, ToolCall, ToolResult, ToolSpec
from .claude import system_prompt

DEFAULT_MODEL = "qwen3-coder"
DEFAULT_HOST = "http://localhost:11434"

# Small local models drift into plain text instead of calling a tool; this nudges them.
LOCAL_HINT = """
- To act, call a tool. Do not describe a tool call in plain text or write out its JSON."""


class OllamaError(RuntimeError):
    pass


# Some models (qwen3-coder among them) sometimes write a tool call into the text instead of returning it as a
# structured call, either as XML-like markup or as JSON inside <tool_call> tags. These patterns recover them.
_XML_CALL = re.compile(r"<function=([\w.\-]+)>(.*?)(?:</function>|$)", re.S)
_XML_PARAM = re.compile(r"<parameter=([\w.\-]+)>\n?(.*?)\n?(?:</parameter>|(?=<parameter=)|$)", re.S)
_JSON_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_STRAY_TAG = re.compile(r"</?tool_call>")


def _value(raw: str) -> Any:
    raw = raw.strip()
    if raw[:1] in "{[" or raw in ("true", "false", "null") or re.fullmatch(r"-?\d+(\.\d+)?", raw):
        try:
            return json.loads(raw)
        except ValueError:
            pass
    return raw


def parse_text_calls(text: str, known: set[str]) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
    """Find tool calls written as text. Returns the text with the calls and stray tags removed, and the calls whose
    name is one of the ``known`` tools."""
    calls: list[tuple[str, dict[str, Any]]] = []

    def take_xml(m: re.Match) -> str:
        if m.group(1) not in known:
            return m.group(0)
        calls.append((m.group(1), {k: _value(v) for k, v in _XML_PARAM.findall(m.group(2))}))
        return ""

    def take_json(m: re.Match) -> str:
        try:
            obj = json.loads(m.group(1))
        except ValueError:
            return m.group(0)
        name, args = obj.get("name"), obj.get("arguments", obj.get("parameters", {}))
        if name not in known or not isinstance(args, dict):
            return m.group(0)
        calls.append((name, args))
        return ""

    text = _JSON_CALL.sub(take_json, text)
    text = _XML_CALL.sub(take_xml, text)
    return _STRAY_TAG.sub("", text).strip(), calls


def default_host() -> str:
    host = os.environ.get("OLLAMA_HOST", "").strip() or DEFAULT_HOST
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    # OLLAMA_HOST is often the server's bind address, such as 0.0.0.0:11434; connect locally instead.
    return host.replace("://0.0.0.0", "://localhost").rstrip("/")


Transport = Callable[[str, dict[str, Any], float], dict[str, Any]]


def _http_post(url: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("error", detail)
        except ValueError:
            pass
        raise OllamaError(f"Ollama returned {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise OllamaError(f"cannot reach Ollama at {url}: {exc.reason}. Is Ollama running?") from exc


class OllamaModel:
    def __init__(self, model: str = DEFAULT_MODEL, host: Optional[str] = None, num_ctx: int = 32768,
                 timeout: float = 600.0, transport: Optional[Transport] = None) -> None:
        self.model = model
        self.host = (host or default_host()).rstrip("/")
        self.num_ctx = num_ctx
        self.timeout = timeout
        self._post = transport or _http_post
        self._tools: list[dict[str, Any]] = []
        self._messages: list[dict[str, Any]] = []
        self._names: dict[str, str] = {}  # call id -> tool name, for the tool result messages
        self._pending: list[str] = []  # call ids of the last turn that have no result yet

    def start(self, task: str, tools: Sequence[ToolSpec]) -> ModelTurn:
        self._tools = [{"type": "function", "function": {
            "name": t.name, "description": t.description, "parameters": dict(t.input_schema)}} for t in tools]
        self._messages = [{"role": "system", "content": system_prompt(LOCAL_HINT)},
                          {"role": "user", "content": task}]
        return self._call()

    def reply(self, results: Sequence[ToolResult]) -> ModelTurn:
        self._add_results(results)
        return self._call()

    def follow_up(self, task: str) -> ModelTurn:
        """A new message from the person in the same conversation, after an earlier task."""
        if not self._messages:
            raise RuntimeError("follow_up before start")
        self._add_results([ToolResult(c, "Not run: the task stopped before this call.", True) for c in self._pending])
        self._messages.append({"role": "user", "content": task})
        return self._call()

    def _add_results(self, results: Sequence[ToolResult]) -> None:
        for r in results:
            content = ("ERROR: " + r.content) if r.is_error else r.content
            self._messages.append({"role": "tool", "content": content, "tool_name": self._names.get(r.call_id, ""),
                                   "tool_call_id": r.call_id})
        self._pending = []

    def _call(self) -> ModelTurn:
        data = self._post(f"{self.host}/api/chat", {
            "model": self.model,
            "messages": self._messages,
            "tools": self._tools,
            "stream": False,
            "options": {"num_ctx": self.num_ctx},
        }, self.timeout)
        if "error" in data:
            raise OllamaError(f"Ollama: {data['error']}")
        message = data.get("message") or {}
        raw_calls = []
        for tc in message.get("tool_calls") or ():
            fn = tc.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):  # some models return the arguments as a JSON string
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {"_raw": args}
            raw_calls.append((tc.get("id"), fn.get("name", ""), dict(args)))
        known = {t["function"]["name"] for t in self._tools}
        text, text_calls = parse_text_calls(message.get("content") or "", known)
        if not raw_calls:
            raw_calls = [(None, name, args) for name, args in text_calls]

        calls = []
        for i, (call_id, name, args) in enumerate(raw_calls):
            call_id = call_id or f"call_{len(self._messages)}_{i}"
            self._names[call_id] = name
            calls.append(ToolCall(call_id, name, args))
        self._pending = [c.id for c in calls]
        # Record the turn in the standard shape (calls structured, markup removed), so the model sees real tool
        # calls in its history and keeps making them.
        entry: dict[str, Any] = {"role": "assistant", "content": text}
        if calls:
            entry["tool_calls"] = [{"id": c.id, "function": {"name": c.name, "arguments": dict(c.args)}}
                                   for c in calls]
        self._messages.append(entry)

        stop = data.get("done_reason") or ""
        if stop == "length" and not calls:
            return ModelTurn(text=text + "\n[output cut off at the length limit]", done=True, stop_reason=stop)
        return ModelTurn(text=text, calls=tuple(calls), done=not calls, stop_reason=stop)


__all__ = ["DEFAULT_HOST", "DEFAULT_MODEL", "OllamaError", "OllamaModel", "default_host", "parse_text_calls"]
