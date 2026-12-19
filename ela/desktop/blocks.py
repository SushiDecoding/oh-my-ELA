"""Transcript blocks for the desktop UI.

The web frontend renders one flat list of blocks. Live agent events and
replayed CLI JSONL sessions both map onto the same shape, so a session
resumed from the terminal looks identical to one started in the desktop app.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from ..tools import summarize_call

INTERNAL_FLAG = "_ela_internal"
INTERNAL_PREFIX = "[ela-internal]"
TERMINAL_PREFIX = "[terminal] $ "

_EXIT_RE = re.compile(r"(?:^|\n)exit (\d+)\s*$")


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def result_ok(result: str) -> bool:
    """Mirror the agent's ok heuristic: Error prefix or non-zero exit fails."""
    ok = not result.lstrip().startswith("Error:")
    match = _EXIT_RE.search(result)
    if match and match.group(1) != "0":
        ok = False
    return ok


def terminal_block(text: str) -> dict[str, Any]:
    body = text[len(TERMINAL_PREFIX):] if text.startswith(TERMINAL_PREFIX) else text
    command, _, output = body.partition("\n")
    return {
        "type": "terminal",
        "id": new_id(),
        "command": command,
        "output": output,
    }


def _parse_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def messages_to_blocks(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert CLI chat messages into desktop transcript blocks.

    System prompts, goal scaffolding (``_ela_internal`` / ``[ela-internal]``)
    and empty assistant placeholders are hidden, matching the terminal TUI.
    """
    blocks: list[dict[str, Any]] = []
    pending: dict[str, dict[str, Any]] = {}
    tool_names: dict[str, str] = {}

    for message in messages:
        if message.get(INTERNAL_FLAG):
            continue
        role = message.get("role")
        content = message.get("content")
        if role == "system":
            continue
        if role == "user":
            text = str(content or "")
            if text.startswith(INTERNAL_PREFIX):
                continue
            if text.startswith(TERMINAL_PREFIX):
                blocks.append(terminal_block(text))
            else:
                blocks.append({"type": "user", "id": new_id(), "text": text})
        elif role == "assistant":
            text = str(content or "")
            if text and text != "[ela-internal] plan created":
                blocks.append({"type": "assistant", "id": new_id(), "text": text})
            for call in message.get("tool_calls") or []:
                fn = call.get("function") or {}
                name = fn.get("name") or "tool"
                args = _parse_args(fn.get("arguments"))
                summary = summarize_call(name, args) if args else name
                call_id = call.get("id") or new_id()
                block: dict[str, Any] = {
                    "type": "tool",
                    "id": new_id(),
                    "callId": call_id,
                    "name": name,
                    "summary": summary,
                    "status": "running",
                    "ok": None,
                    "elapsed": None,
                    "result": "",
                }
                blocks.append(block)
                pending[call_id] = block
                tool_names[call_id] = name
        elif role == "tool":
            call_id = str(message.get("tool_call_id") or "")
            result = str(content or "")
            block = pending.pop(call_id, None)
            if block is None:
                block = {
                    "type": "tool",
                    "id": new_id(),
                    "callId": call_id,
                    "name": tool_names.get(call_id, "tool"),
                    "summary": "",
                    "status": "done",
                    "ok": result_ok(result),
                    "elapsed": None,
                    "result": result,
                }
                blocks.append(block)
            else:
                block["status"] = "done"
                block["ok"] = result_ok(result)
                block["result"] = result

    for block in pending.values():
        block["status"] = "done"
        block["ok"] = False
        block["result"] = (
            "Error: interrupted before the tool returned."
            if not block["result"]
            else block["result"]
        )
    return blocks
