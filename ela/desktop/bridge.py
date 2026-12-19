"""Desktop bridge: agent lifecycle, transcript state and frontend actions.

The bridge owns one live ``Agent`` at a time (created lazily on the first
message or when a CLI session is opened) and mirrors its UI events into a flat
block list the web frontend can render. Every mutation is broadcast to SSE
subscribers; ``subscribe_with_snapshot`` returns both under one lock so a
reconnecting client never sees gaps or duplicates.
"""

from __future__ import annotations

import copy
import json
import os
import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

from .. import __version__
from ..agent import Agent, create_client, friendly_error
from ..config import (
    SESSIONS_DIR,
    Config,
    apply_environment,
    has_credentials,
    load_config,
    normalize_preset,
    save_config,
)
from ..goal import run_goal
from ..paths import resolve_path
from ..permissions import PermissionManager, PermissionMode, parse_mode
from ..providers import PROVIDERS
from ..session import (
    NullSession,
    Session,
    find_session,
    latest_session,
    list_sessions,
    open_session,
)
from ..tools import execute_tool, one_line
from ..tokens import estimate_message_tokens, format_int
from .blocks import messages_to_blocks, new_id, result_ok
from .history import (
    archive_session_file,
    delete_archived_files,
    delete_session_file,
    list_archived,
    list_projects,
    project_name,
    restore_archived,
    search_sessions,
    usage_stats,
)
from .ui import DesktopUI

PRESET_CATALOG = [
    {
        "id": "std",
        "name": "标准模式",
        "description": "完整 6 工具：read / write / edit / pwsh / search / askuser",
        "hint": "权限可调 · 支持 /goal 与 ultracode",
        "persist": True,
    },
    {
        "id": "smp",
        "name": "极简模式",
        "description": "约 200 词提示词，仅 pwsh，模型自管上下文",
        "hint": "权限锁定为完全访问",
        "persist": True,
    },
    {
        "id": "chat",
        "name": "对话模式",
        "description": "纯对话，不发送任何工具",
        "hint": "仅本次桌面会话有效 · 权限锁定为完全访问",
        "persist": False,
    },
]

PERMISSION_CATALOG = [
    {
        "id": "ask",
        "name": "工作区内修改",
        "label": "Ask Mode",
        "description": "读/搜索限定在工作区；写、编辑与命令需要审批",
    },
    {
        "id": "full",
        "name": "完全访问",
        "label": "Auto Mode",
        "description": "不询问，放开所有文件夹",
    },
    {
        "id": "readonly",
        "name": "只读模式",
        "label": "Readonly Mode",
        "description": "只读与搜索，不写入、不执行命令",
    },
    {
        "id": "autoreview",
        "name": "自动审查",
        "label": "AutoReview Mode",
        "description": "写入与命令先由安全子 agent 审查，不安全才询问",
    },
]

MAX_PREVIEW_BYTES = 512 * 1024


def _display_path(path: Path, cwd: Path) -> str:
    try:
        return path.relative_to(cwd).as_posix()
    except ValueError:
        return path.as_posix()


def _mask_key(key: str) -> str:
    text = str(key or "")
    if not text or text == "not-needed":
        return ""
    if len(text) <= 6:
        return "•" * len(text)
    return f"{text[:3]}…{text[-4:]}"


def _line_count(path: Path) -> int:
    try:
        with open(path, "rb") as handle:
            data = handle.read(256 * 1024)
    except OSError:
        return 0
    if b"\x00" in data[:2048]:
        return 0
    return data.count(b"\n") + (0 if not data or data.endswith(b"\n") else 1)


HELP_TEXT = """可用命令：
  /help                 显示命令列表
  /login                选择端点并填写 API key
  /model [id]           拉取并切换模型；带 id 直接切换
  /effort               思考深度与 ultracode
  /permissions          权限模式 auto|ask|readonly|autoreview|cycle
  /goal <task>          单次目标：规划 → 执行 → 结果
  /new  /clear          清空上下文并新建会话
  /compact              让模型总结历史，释放上下文
  /session              会话与上下文信息
  /resume [id]          恢复历史会话（无 id 时在侧栏选择）
  /export [file.md]     导出为 Markdown
  /verbose              展开/收起工具完整输出
  /cot [on|off]         展开/折叠思维链
  /status               配置与状态
  !cmd / !!cmd          用 pwsh 执行命令；!! 不加入上下文"""


class DesktopBridge:
    def __init__(
        self,
        cwd: Path,
        *,
        config: Config | None = None,
        preset: str | None = None,
        permission: str | None = None,
        model: str | None = None,
        resume_id: str | None = None,
        continue_: bool = False,
        no_session: bool = False,
    ):
        self._lock = threading.RLock()
        self._persist_lock = threading.Lock()
        self.cwd = Path(cwd).expanduser().resolve()
        if config is None:
            self.config = apply_environment(load_config())
            self.explicit_model = bool(model or os.environ.get("ELA_MODEL"))
        else:
            self.config = config
            self.explicit_model = bool(model)
        if model:
            self.config.model = model

        self.config.logins = self._normalize_logins(self.config.logins)
        if not self.config.logins and self.config.base_url and has_credentials(self.config):
            try:
                self._upsert_login(
                    str(self.config.base_url),
                    str(self.config.api_key or "not-needed"),
                    model=self.config.model or "",
                )
                self._persist_settings(logins=self.config.logins)
            except Exception:
                pass

        raw_preset = (preset or "").strip().lower()
        if raw_preset == "chat":
            self.preset = "chat"
        elif raw_preset in ("std", "smp"):
            self.preset = raw_preset
            self.config.preset = raw_preset
            self._persist_raw_preset(raw_preset)
        else:
            self.preset = normalize_preset(self.config.preset)

        if self.preset in ("smp", "chat"):
            permission_mode = PermissionMode.FULL
        else:
            permission_mode = parse_mode(permission or self.config.permission) or (
                PermissionMode.ASK
            )
        self.permissions = PermissionManager(
            self.cwd,
            permission_mode,
            locked=self.preset in ("smp", "chat"),
        )
        self.effort = (
            self.config.effort
            if self.config.effort in ("low", "medium", "high")
            else "medium"
        )
        self.ultracode = bool(self.config.ultracode) and self.preset not in (
            "smp",
            "chat",
        )
        self.session: Session | NullSession | None = None
        self.agent: Agent | None = None
        self.blocks: list[dict[str, Any]] = []
        self.context_percent = 0
        self.context_tokens = 0
        self.busy = False
        self.status = ""
        self._cancel = threading.Event()
        self._terminal_cancel: threading.Event | None = None
        self._model_contexts: dict[str, int] = {}
        self._worker: threading.Thread | None = None
        self.subscribers: list[queue.Queue] = []
        self._request_seq = 0
        self._reset_turn_pointers()
        self._goal_block_id: str | None = None
        self.ui = DesktopUI(self)
        self.ui.verbose = bool(self.config.verbose)
        self.ui.show_reasoning = bool(self.config.show_reasoning)
        self.ui.preset = self.preset

        if not no_session:
            info = None
            if resume_id:
                info = find_session(resume_id)
            elif continue_:
                info = latest_session(self.cwd)
            if info is not None:
                self._open_info(info, emit=False)

    # -- persistence helpers -------------------------------------------------
    def _persist_settings(self, **fields: Any) -> None:
        """Merge desktop settings into the on-disk config (keeps env secrets out)."""
        try:
            with self._persist_lock:
                raw = load_config()
                for key, value in fields.items():
                    setattr(raw, key, value)
                save_config(raw)
        except Exception:
            pass

    def _persist_raw_preset(self, preset: str) -> None:
        """Persist std/smp to the on-disk config without env-derived secrets."""
        self._persist_settings(preset=normalize_preset(preset))

    def _preferences_unlocked(self) -> dict[str, Any]:
        return {
            "theme": self.config.theme or "",
            "palette": self.config.palette or "",
            "name": self.config.display_name or "",
            "avatar": self.config.avatar or "",
        }

    @staticmethod
    def _normalize_logins(items: Any) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        if not isinstance(items, list):
            return cleaned
        for item in items:
            if not isinstance(item, dict):
                continue
            base_url = str(item.get("base_url") or "").strip().rstrip("/")
            if not base_url.startswith(("http://", "https://")):
                continue
            try:
                context_window = int(item.get("context_window") or 0)
            except (TypeError, ValueError):
                context_window = 0
            cleaned.append(
                {
                    "id": str(item.get("id") or new_id()),
                    "label": str(item.get("label") or ""),
                    "base_url": base_url,
                    "api_key": str(item.get("api_key") or ""),
                    "model": str(item.get("model") or ""),
                    "context_window": context_window,
                    "updated": str(item.get("updated") or ""),
                }
            )
        return cleaned

    def _public_logins(self) -> list[dict[str, Any]]:
        base = (self.config.base_url or "").strip().rstrip("/")
        key = (self.config.api_key or "").strip() or "not-needed"
        result: list[dict[str, Any]] = []
        for item in self.config.logins:
            url = str(item.get("base_url") or "").strip().rstrip("/")
            saved_key = str(item.get("api_key") or "").strip()
            normalized = saved_key or "not-needed"
            try:
                context_window = int(item.get("context_window") or 0)
            except (TypeError, ValueError):
                context_window = 0
            result.append(
                {
                    "id": str(item.get("id") or ""),
                    "label": str(item.get("label") or url or "未命名"),
                    "base_url": url,
                    "model": str(item.get("model") or ""),
                    "context_window": context_window,
                    "has_key": bool(saved_key and saved_key != "not-needed"),
                    "key_hint": _mask_key(saved_key),
                    "active": bool(base and url == base and normalized == key),
                    "updated": str(item.get("updated") or ""),
                }
            )
        return result

    def _public_login(self, entry: dict[str, Any]) -> dict[str, Any]:
        target = str(entry.get("id") or "")
        for item in self._public_logins():
            if item["id"] == target:
                return item
        return {}

    def _default_login_label(self, base_url: str) -> str:
        base = base_url.rstrip("/")
        for provider in PROVIDERS:
            url = (provider.base_url or "").rstrip("/")
            if url and url == base:
                return provider.label
        try:
            host = urlsplit(base).hostname or base
        except ValueError:
            host = base
        return host

    def _upsert_login(
        self,
        base_url: str,
        api_key: str,
        label: str = "",
        model: str | None = None,
        context_window: int | None = None,
    ) -> dict[str, Any]:
        base = base_url.rstrip("/")
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        logins = [dict(item) for item in self.config.logins]
        match = None
        for item in logins:
            if str(item.get("base_url") or "").rstrip("/") == base:
                match = item
                break
        if match is None:
            match = {
                "id": new_id(),
                "label": label.strip()[:80] or self._default_login_label(base),
                "base_url": base,
                "api_key": api_key,
                "model": model if model is not None else "",
                "context_window": int(context_window or 0),
                "updated": now,
            }
            logins.append(match)
        else:
            match["api_key"] = api_key
            if label.strip():
                match["label"] = label.strip()[:80]
            if not str(match.get("label") or "").strip():
                match["label"] = self._default_login_label(base)
            if model is not None:
                match["model"] = model
            if context_window:
                match["context_window"] = int(context_window)
            match["updated"] = now
        self.config.logins = logins
        return match

    def _sync_active_login_model(
        self, model: str, context_window: int | None = None
    ) -> bool:
        base = (self.config.base_url or "").strip().rstrip("/")
        key = (self.config.api_key or "").strip() or "not-needed"
        if not base:
            return False
        for item in self.config.logins:
            saved_url = str(item.get("base_url") or "").strip().rstrip("/")
            saved_key = str(item.get("api_key") or "").strip() or "not-needed"
            if saved_url == base and saved_key == key:
                changed = False
                if item.get("model") != model:
                    item["model"] = model
                    changed = True
                target_window = int(context_window or 0)
                if int(item.get("context_window") or 0) != target_window:
                    item["context_window"] = target_window
                    changed = True
                if changed:
                    item["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                return changed
        return False

    # -- event bus -----------------------------------------------------------
    def new_request_id(self, kind: str) -> str:
        with self._lock:
            self._request_seq += 1
            return f"{kind}-{self._request_seq}"

    def emit(self, event: str, data: Any) -> None:
        # Freeze the payload: blocks are mutated in place while streaming, so a
        # shared reference would let a late SSE serialization see future deltas.
        payload = {"event": event, "data": copy.deepcopy(data)}
        with self._lock:
            targets = list(self.subscribers)
        for target in targets:
            try:
                target.put_nowait(payload)
            except Exception:
                pass

    def subscribe_with_snapshot(self) -> tuple[queue.Queue, dict[str, Any]]:
        with self._lock:
            subscriber: queue.Queue = queue.Queue()
            self.subscribers.append(subscriber)
            snapshot = self._snapshot_unlocked()
        return subscriber, snapshot

    def unsubscribe(self, subscriber: queue.Queue) -> None:
        with self._lock:
            if subscriber in self.subscribers:
                self.subscribers.remove(subscriber)

    def close(self) -> None:
        self.cancel()
        with self._lock:
            targets = list(self.subscribers)
            self.subscribers.clear()
        for target in targets:
            try:
                target.put_nowait(None)
            except Exception:
                pass

    # -- state snapshot ------------------------------------------------------
    def _session_snapshot(self) -> dict[str, Any] | None:
        if self.session is None or isinstance(self.session, NullSession):
            return None
        if self.session.path is None:
            return None
        count = 0
        if self.agent is not None:
            count = max(0, len(self.agent.messages) - 1)
        return {
            "id": self.session.id,
            "path": str(self.session.path),
            "model": self.session.model or self.config.model,
            "messages": count,
        }

    def _snapshot_unlocked(self) -> dict[str, Any]:
        return {
            "version": __version__,
            "cwd": str(self.cwd),
            "workspace": project_name(str(self.cwd)),
            "model": self.config.model,
            "base_url": self.config.base_url or "",
            "has_key": bool(self.config.api_key),
            "logged_in": has_credentials(self.config),
            "preset": self.preset,
            "presets": PRESET_CATALOG,
            "permission": {
                "label": self.permissions.label,
                "mode": self.permissions.mode.value,
                "locked": self.permissions.locked,
            },
            "permission_modes": PERMISSION_CATALOG,
            "effort": self.effort,
            "ultracode": self.ultracode,
            "efforts": ["low", "medium", "high"],
            "context_percent": self.context_percent,
            "context_tokens": self.context_tokens,
            "context_window": self.config.context_window,
            "show_reasoning": bool(self.ui.show_reasoning),
            "verbose": bool(self.ui.verbose),
            "busy": self.busy,
            "status": self.status,
            "session": self._session_snapshot(),
            "blocks": copy.deepcopy(self.blocks),
            "providers": [
                {
                    "id": provider.id,
                    "label": provider.label,
                    "base_url": provider.base_url,
                    "needs_key": provider.needs_key,
                }
                for provider in PROVIDERS
            ],
            "projects": list_projects(self.cwd),
            "sessions_dir": str(SESSIONS_DIR),
            "user": os.environ.get("USERNAME")
            or os.environ.get("USER")
            or "你",
            "home": str(Path.home()),
            "preferences": self._preferences_unlocked(),
            "logins": self._public_logins(),
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._snapshot_unlocked()

    def _emit_patch(self, **fields: Any) -> None:
        self.emit("patch", fields)

    def _emit_sessions(self) -> None:
        try:
            projects = list_projects(self.cwd)
        except Exception:
            return
        self.emit("sessions", {"projects": projects, "cwd": str(self.cwd)})

    # -- UI state setters (called from DesktopUI) ----------------------------
    def set_context(self, percent: int, tokens: int) -> None:
        with self._lock:
            self.context_percent = int(percent)
            self.context_tokens = int(tokens)
        self._emit_patch(
            context_percent=self.context_percent, context_tokens=self.context_tokens
        )

    def set_model_state(self, model: str) -> None:
        self._emit_patch(model=model)

    def set_permission_state(self, label: str) -> None:
        with self._lock:
            permission = {
                "label": label,
                "mode": self.permissions.mode.value,
                "locked": self.permissions.locked,
            }
        self._emit_patch(permission=permission)

    def set_effort_state(self, effort: str, ultracode: bool) -> None:
        with self._lock:
            self.effort = effort
            self.ultracode = bool(ultracode)
        self._emit_patch(effort=self.effort, ultracode=self.ultracode)

    def set_preset_state(self, preset: str) -> None:
        self._emit_patch(preset=preset)

    def set_logged_in_state(self, logged_in: bool) -> None:
        self._emit_patch(
            logged_in=bool(logged_in),
            base_url=self.config.base_url or "",
            has_key=bool(self.config.api_key),
        )

    def set_status(self, label: str) -> None:
        self.status = label
        self.emit("status", {"label": label, "busy": self.busy})

    # -- transcript events (called from DesktopUI / workers) -----------------
    def _reset_turn_pointers(self) -> None:
        self._cur_reasoning_id: str | None = None
        self._cur_assistant_id: str | None = None
        self._cur_tool_id: str | None = None
        self._turn_index: int | None = None

    def _append_block(self, block: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.blocks.append(block)
            self.emit("block.add", {"block": block})
        return block

    def _insert_block(self, block: dict[str, Any], index: int) -> None:
        with self._lock:
            index = max(0, min(index, len(self.blocks)))
            self.blocks.insert(index, block)
            self.emit("block.insert", {"block": block, "index": index})

    def _update_block(self, block_id: str, patch: dict[str, Any]) -> None:
        with self._lock:
            for block in self.blocks:
                if block.get("id") == block_id:
                    block.update(patch)
                    break
            self.emit("block.update", {"id": block_id, "patch": patch})

    def _append_delta(self, block_id: str, field: str, delta: str) -> None:
        with self._lock:
            for block in self.blocks:
                if block.get("id") == block_id:
                    block[field] = str(block.get(field) or "") + delta
                    break
            self.emit(
                "block.append", {"id": block_id, "field": field, "delta": delta}
            )

    def ui_turn_start(self) -> None:
        with self._lock:
            self._reset_turn_pointers()
            self._turn_index = len(self.blocks)
            self._goal_block_id = None

    def ui_request_start(self, label: str = "thinking") -> None:
        self.set_status(label or "thinking")

    def ui_request_finish(self) -> None:
        if self.status:
            self.set_status("")

    def ui_reasoning(self, delta: str) -> None:
        with self._lock:
            block_id = self._cur_reasoning_id
            if block_id is None or not any(
                b.get("id") == block_id for b in self.blocks
            ):
                block = {"type": "reasoning", "id": new_id(), "text": ""}
                self._append_block(block)
                block_id = block["id"]
                self._cur_reasoning_id = block_id
            if self._cur_assistant_id is not None:
                self._cur_assistant_id = None
        self._append_delta(block_id, "text", delta)
        if self.status:
            self.set_status("")

    def ui_text(self, delta: str) -> None:
        with self._lock:
            self._cur_reasoning_id = None
            block_id = self._cur_assistant_id
            if block_id is None or not any(
                b.get("id") == block_id for b in self.blocks
            ):
                block = {"type": "assistant", "id": new_id(), "text": ""}
                self._append_block(block)
                block_id = block["id"]
                self._cur_assistant_id = block_id
        self._append_delta(block_id, "text", delta)
        if self.status:
            self.set_status("")

    def ui_tool_start(self, name: str, summary: str) -> None:
        with self._lock:
            self._cur_reasoning_id = None
            self._cur_assistant_id = None
            block = {
                "type": "tool",
                "id": new_id(),
                "name": name or "tool",
                "summary": summary or "",
                "status": "running",
                "ok": None,
                "elapsed": None,
                "result": "",
            }
            self._append_block(block)
            self._cur_tool_id = block["id"]
        self.set_status(f"{name} {summary}".strip())

    def ui_tool_end(
        self, name, summary, result, elapsed: float, ok: bool
    ) -> None:
        text = str(result or "")
        patch = {
            "status": "done",
            "ok": bool(ok),
            "elapsed": round(float(elapsed or 0.0), 3),
            "result": text,
            "name": name or "tool",
            "summary": summary or "",
        }
        with self._lock:
            target_id = None
            if self._cur_tool_id is not None:
                for block in self.blocks:
                    if block.get("id") == self._cur_tool_id and block.get(
                        "type"
                    ) == "tool":
                        target_id = block["id"]
                        break
                self._cur_tool_id = None
            if target_id is None:
                for block in reversed(self.blocks):
                    if block.get("type") == "tool" and block.get("status") == "running":
                        target_id = block["id"]
                        break
        if target_id is None:
            block = {"type": "tool", "id": new_id(), **patch}
            self._append_block(block)
        else:
            self._update_block(target_id, patch)
        self.ui_request_finish()

    def ui_turn_end(
        self, elapsed, usage, context_percent: int, steps: int, ok: bool = True
    ) -> None:
        with self._lock:
            self._cur_reasoning_id = None
            self._cur_assistant_id = None
            self._cur_tool_id = None
            block = {
                "type": "turn_status",
                "id": new_id(),
                "elapsed": round(float(elapsed or 0.0), 2),
                "ok": bool(ok),
                "steps": int(steps or 0),
                "usage": {
                    "prompt": int(getattr(usage, "prompt_tokens", 0) or 0),
                    "completion": int(getattr(usage, "completion_tokens", 0) or 0),
                }
                if usage is not None
                else None,
            }
            index = self._turn_index if self._turn_index is not None else len(self.blocks)
            self._insert_block(block, index)
            self._turn_index = None
        self.context_percent = int(context_percent)
        if self.agent is not None:
            self.context_tokens = int(self.agent.context_tokens)
        self._emit_patch(
            context_percent=self.context_percent, context_tokens=self.context_tokens
        )
        self.ui_request_finish()

    def ui_notice(self, level: str, message: str) -> None:
        text = str(message or "")
        if not text.strip():
            return
        block = {"type": "notice", "id": new_id(), "level": level, "text": text}
        self._append_block(block)

    def ui_clear_transcript(self) -> None:
        with self._lock:
            self.blocks = []
            self._reset_turn_pointers()
        self.emit("blocks.replace", {"blocks": []})

    def ui_load_history(self, messages) -> None:
        blocks = messages_to_blocks(list(messages))
        with self._lock:
            self.blocks = blocks
            self._reset_turn_pointers()
        self.emit("blocks.replace", {"blocks": blocks})

    # -- goal blocks ---------------------------------------------------------
    def _goal_block(self) -> dict[str, Any] | None:
        if self._goal_block_id is None:
            return None
        for block in self.blocks:
            if block.get("id") == self._goal_block_id:
                return block
        return None

    def _emit_goal_update(self, block: dict[str, Any]) -> None:
        self._update_block(
            block["id"],
            {
                "tasks": [dict(task) for task in block["tasks"]],
                "done": block["done"],
                "ok": block["ok"],
            },
        )

    def ui_goal_start(self, goal: str) -> None:
        block = {
            "type": "goal",
            "id": new_id(),
            "title": str(goal),
            "tasks": [],
            "done": False,
            "ok": None,
        }
        with self._lock:
            self._cur_reasoning_id = None
            self._cur_assistant_id = None
            self._append_block(block)
            self._goal_block_id = block["id"]

    def ui_goal_plan(self, goal: str, tasks) -> None:
        block = self._goal_block()
        if block is None:
            self.ui_goal_start(goal)
            block = self._goal_block()
        if block is None:
            return
        block["tasks"] = [
            {
                "id": task.get("id"),
                "title": task.get("title", ""),
                "status": "pending",
                "summary": "",
                "elapsed": None,
            }
            for task in tasks
        ]
        self._emit_goal_update(block)

    def ui_goal_task_start(self, index: int, total: int, title: str) -> None:
        block = self._goal_block()
        if block is None:
            return
        position = max(0, min(int(index) - 1, len(block["tasks"]) - 1))
        if block["tasks"]:
            block["tasks"][position]["status"] = "running"
        self._emit_goal_update(block)

    def ui_goal_task_end(self, index, total, title, ok, elapsed, summary) -> None:
        block = self._goal_block()
        if block is None:
            return
        position = max(0, min(int(index) - 1, len(block["tasks"]) - 1))
        if block["tasks"]:
            task = block["tasks"][position]
            task["status"] = "done" if ok else "failed"
            task["summary"] = one_line(str(summary or ""), 160)
            task["elapsed"] = round(float(elapsed or 0.0), 2)
        self._emit_goal_update(block)

    def ui_goal_finish(self, ok: bool, completed: int, total: int) -> None:
        block = self._goal_block()
        if block is None:
            return
        block["done"] = True
        block["ok"] = bool(ok)
        self._emit_goal_update(block)
        self._goal_block_id = None

    # -- agent lifecycle -----------------------------------------------------
    def ensure_agent(self) -> Agent:
        with self._lock:
            if self.agent is not None:
                return self.agent
            session = Session(self.cwd, model=self.config.model)
            self.session = session
            self.agent = Agent(
                self.config,
                self.cwd,
                self.ui,
                session,
                permissions=self.permissions,
                effort=self.effort,
                ultracode=self.ultracode,
                preset=self.preset,
            )
            self.agent.explicit_model = self.explicit_model
            self.ui.preset = self.preset
            self.ui.show_reasoning = bool(self.config.show_reasoning)
            self.ui.verbose = bool(self.config.verbose)
            return self.agent

    def _open_info(self, info, emit: bool = True) -> None:
        with self._lock:
            cwd = Path(info.cwd) if info.cwd else self.cwd
            self.cwd = cwd.expanduser().resolve()
            self.permissions.cwd = self.cwd
            session = open_session(info)
            messages = session.load()
            self.session = session
            if not self.explicit_model and session.model:
                self.config.model = session.model
            self.agent = Agent(
                self.config,
                self.cwd,
                self.ui,
                session,
                messages=messages,
                permissions=self.permissions,
                effort=self.effort,
                ultracode=self.ultracode,
                preset=self.preset,
            )
            self.agent.explicit_model = self.explicit_model
            self.blocks = messages_to_blocks(messages)
            self._reset_turn_pointers()
            self._goal_block_id = None
            self.context_percent = self.agent.context_percent
            self.context_tokens = self.agent.context_tokens
            self.ui.preset = self.preset
            self.ui.show_reasoning = bool(self.config.show_reasoning)
            self.ui.verbose = bool(self.config.verbose)
            blocks = list(self.blocks)
            state = self._snapshot_unlocked()
        if emit:
            self.emit("blocks.replace", {"blocks": blocks})
            self.emit("state", state)
            self._emit_sessions()

    def new_session(self) -> dict[str, Any]:
        with self._lock:
            if self.busy:
                return {"ok": False, "error": "正在运行，请先停止当前任务"}
            self.session = None
            self.agent = None
            self.blocks = []
            self._reset_turn_pointers()
            self._goal_block_id = None
            self.context_percent = 0
            self.context_tokens = 0
            self.status = ""
            state = self._snapshot_unlocked()
        self.emit("blocks.replace", {"blocks": []})
        self.emit("status", {"label": "", "busy": False})
        self.emit("state", state)
        self._emit_sessions()
        return {"ok": True, "state": state}

    def open_session(self, session_id: str) -> dict[str, Any]:
        if self.busy:
            return {"ok": False, "error": "正在运行，请先停止当前任务"}
        info = find_session(str(session_id or ""))
        if info is None:
            return {"ok": False, "error": f"session not found: {session_id}"}
        self._open_info(info)
        return {"ok": True}

    # -- messages / turns ----------------------------------------------------
    def send_message(self, text: str) -> dict[str, Any]:
        text = str(text or "").strip()
        if not text:
            return {"ok": False, "error": "empty message"}
        if self.busy:
            return {"ok": False, "error": "正在运行，请先停止当前任务"}
        if text.startswith("/"):
            return self._handle_slash(text)
        if text.startswith("!"):
            return self._start_shell(text)
        self._start_turn(text)
        return {"ok": True}

    def _start_turn(self, text: str) -> None:
        with self._lock:
            self._cancel.clear()
            self.ensure_agent()
            self.busy = True
            self.status = "thinking"
            self._append_block({"type": "user", "id": new_id(), "text": text})
            session = self._session_snapshot()

        def worker() -> None:
            try:
                agent = self.agent
                if agent is None:
                    raise RuntimeError("agent missing")
                agent.run(text)
            except Exception as exc:
                self.ui_notice("error", f"{type(exc).__name__}: {exc}")
            finally:
                self._finish_task()

        self._emit_patch(busy=True, status="thinking", session=session)
        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def _finish_task(self, refresh_sessions: bool = True) -> None:
        with self._lock:
            self.busy = False
            self.status = ""
            model = self.config.model
            session = self._session_snapshot()
        self.emit("status", {"label": "", "busy": False})
        self._emit_patch(
            busy=False,
            status="",
            model=model,
            session=session,
            context_percent=self.context_percent,
            context_tokens=self.context_tokens,
        )
        if refresh_sessions:
            self._emit_sessions()

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            self._cancel.set()
            agent = self.agent
        if agent is not None:
            agent.cancel()
        self.ui.cancel_pending()
        return {"ok": True}

    def _start_shell(self, text: str) -> dict[str, Any]:
        inject = not text.startswith("!!")
        command = (text[2:] if not inject else text[1:]).strip()
        if not command:
            return {"ok": False, "error": "empty command"}
        with self._lock:
            self._cancel.clear()
            self.busy = True
            self._turn_index = None
        self._emit_patch(busy=True, status="pwsh")
        self.status = f"pwsh {one_line(command, 60)}"
        self.emit("status", {"label": self.status, "busy": True})

        def worker() -> None:
            started = time.perf_counter()
            try:
                result = execute_tool(
                    "pwsh",
                    {"command": command},
                    self.cwd,
                    should_stop=self._cancel.is_set,
                )
                elapsed = time.perf_counter() - started
                with self._lock:
                    block = {
                        "type": "terminal",
                        "id": new_id(),
                        "command": command,
                        "output": result,
                        "ok": result_ok(result),
                        "elapsed": round(elapsed, 3),
                    }
                    self._append_block(block)
                    if inject:
                        agent = self.ensure_agent()
                        message = {
                            "role": "user",
                            "content": f"[terminal] $ {command}\n{result}",
                        }
                        agent.messages.append(message)
                        agent.session.append(message)
                        self.context_percent = agent.context_percent
                        self.context_tokens = agent.context_tokens
                note = "added to context" if inject else "not added to context"
                self.ui_notice(
                    "info", f"$ {one_line(command, 60)} · {elapsed:.2f}s · {note}"
                )
            except Exception as exc:
                self.ui_notice("error", f"{type(exc).__name__}: {exc}")
            finally:
                self._finish_task(refresh_sessions=inject)

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()
        return {"ok": True}

    def _start_goal(self, goal: str) -> None:
        with self._lock:
            self._cancel.clear()
            self.ensure_agent()
            self.busy = True
            self.status = "goal"
            session = self._session_snapshot()
        self._emit_patch(busy=True, status="goal", session=session)

        def worker() -> None:
            try:
                agent = self.agent
                if agent is None:
                    raise RuntimeError("agent missing")
                run_goal(agent, self.ui, goal)
                with self._lock:
                    if agent is not None:
                        self.blocks = messages_to_blocks(agent.messages)
                        blocks = list(self.blocks)
                        self._reset_turn_pointers()
                        self.context_percent = agent.context_percent
                        self.context_tokens = agent.context_tokens
                    else:
                        blocks = []
                # Goal runs at the top level: replace the live transcript with
                # the cleaned session view (internal scaffolding hidden).
                self.emit("blocks.replace", {"blocks": blocks})
            except Exception as exc:
                self.ui_notice("error", f"{type(exc).__name__}: {exc}")
            finally:
                self._finish_task()

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def _start_compact(self) -> None:
        with self._lock:
            self._cancel.clear()
            self.ensure_agent()
            self.busy = True
            self.status = "compacting"
        self._emit_patch(busy=True, status="compacting")

        def worker() -> None:
            try:
                agent = self.agent
                if agent is None:
                    raise RuntimeError("agent missing")
                ok = agent.compact()
                if ok:
                    with self._lock:
                        self.blocks = messages_to_blocks(agent.messages)
                        blocks = list(self.blocks)
                        self._reset_turn_pointers()
                        self.context_percent = agent.context_percent
                        self.context_tokens = agent.context_tokens
                    self.emit("blocks.replace", {"blocks": blocks})
            except Exception as exc:
                self.ui_notice("error", f"{type(exc).__name__}: {exc}")
            finally:
                self._finish_task()

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    # -- configuration actions ----------------------------------------------
    def set_preset(self, preset: str) -> dict[str, Any]:
        raw = str(preset or "").strip().lower()
        if raw not in ("std", "smp", "chat"):
            return {"ok": False, "error": "无效模式"}
        if self.busy:
            return {"ok": False, "error": "正在运行，请稍后切换模式"}
        with self._lock:
            if raw == self.preset:
                return {"ok": True}
            self.preset = raw
            if raw in ("std", "smp"):
                self.config.preset = normalize_preset(raw)
                self._persist_raw_preset(raw)
            locked = raw in ("smp", "chat")
            if locked:
                self.permissions.lock()
                self.ultracode = False
            elif self.permissions.locked:
                self.permissions.unlock(
                    parse_mode(self.config.permission) or PermissionMode.ASK
                )
            if self.agent is not None:
                self.agent.set_preset(raw)
                self.effort = self.agent.effort
                self.ultracode = self.agent.ultracode
            else:
                self.ui.set_preset(raw)
                self.ui.set_permission(self.permissions.label)
                self.ui.set_effort(self.effort, self.ultracode)
            permission = {
                "label": self.permissions.label,
                "mode": self.permissions.mode.value,
                "locked": self.permissions.locked,
            }
            effort = self.effort
            ultracode = self.ultracode
            if raw in ("std", "smp"):
                self._persist_settings(ultracode=bool(ultracode))
        self._emit_patch(
            preset=raw,
            permission=permission,
            effort=effort,
            ultracode=ultracode,
        )
        return {"ok": True}

    def set_permission(self, mode: str) -> dict[str, Any]:
        if self.permissions.locked:
            self.ui.warn("permissions are not adjustable in this mode")
            return {"ok": False, "error": "当前模式已锁定为完全访问"}
        if str(mode) == "cycle":
            self.permissions.cycle()
        else:
            parsed = parse_mode(mode)
            if parsed is None:
                return {"ok": False, "error": "mode must be auto, ask, readonly, or autoreview"}
            self.permissions.set_mode(parsed)
        self.ui.set_permission(self.permissions.label)
        self.config.permission = self.permissions.mode.value
        self._persist_settings(permission=self.config.permission)
        self._emit_patch(
            permission={
                "label": self.permissions.label,
                "mode": self.permissions.mode.value,
                "locked": self.permissions.locked,
            }
        )
        return {"ok": True}

    def set_effort(
        self, effort: str | None = None, ultracode: bool | None = None
    ) -> dict[str, Any]:
        if effort is not None and effort not in ("low", "medium", "high"):
            return {"ok": False, "error": "effort must be low, medium, or high"}
        if ultracode:
            if self.preset == "smp":
                self.ui.warn("ultracode is unavailable in the minimal preset")
                return {"ok": False, "error": "极简模式不支持 ultracode"}
            if self.preset == "chat":
                self.ui.warn("ultracode is unavailable in chat mode")
                return {"ok": False, "error": "对话模式不支持 ultracode"}
        with self._lock:
            if effort is not None:
                self.effort = effort
            if ultracode is not None:
                self.ultracode = bool(ultracode)
            agent = self.agent
        if agent is not None:
            agent.set_effort(self.effort)
            agent.set_ultracode(self.ultracode)
            with self._lock:
                self.effort = agent.effort
                self.ultracode = agent.ultracode
        else:
            self.ui.set_effort(self.effort, self.ultracode)
        self._persist_settings(effort=self.effort, ultracode=bool(self.ultracode))
        self._emit_patch(effort=self.effort, ultracode=self.ultracode)
        return {"ok": True}

    def change_model(self, model: str, persist: bool = True) -> dict[str, Any]:
        model = str(model or "").strip()
        if not model:
            return {"ok": False, "error": "model id is required"}
        self.config.model = model
        if self.agent is not None:
            self.agent.set_model(model)
        else:
            self.ui.set_model(model)
        window = self._context_window_for(model)
        window_changed = bool(
            window and int(window) != int(self.config.context_window or 0)
        )
        if window_changed:
            self.config.context_window = int(window)
            if self.agent is not None:
                self.agent.config.context_window = int(window)
                self.context_percent = int(self.agent.context_percent)
                self.context_tokens = int(self.agent.context_tokens)
            else:
                self.context_percent = (
                    min(100, round(self.context_tokens * 100 / max(1, int(window))))
                    if self.context_tokens
                    else 0
                )
        login_changed = (
            self._sync_active_login_model(model, int(window) if window else None)
            if persist
            else False
        )
        if persist:
            fields: dict[str, Any] = {"model": model}
            if window_changed:
                fields["context_window"] = int(self.config.context_window)
            if login_changed:
                fields["logins"] = self.config.logins
            self._persist_settings(**fields)
        patch: dict[str, Any] = {"model": model}
        if window_changed:
            patch["context_window"] = int(self.config.context_window)
            patch["context_percent"] = int(self.context_percent)
            patch["context_tokens"] = int(self.context_tokens)
        if login_changed:
            patch["logins"] = self._public_logins()
        self._emit_patch(**patch)
        return {
            "ok": True,
            "model": model,
            "context_window": int(self.config.context_window),
        }

    def _model_catalog(self, client) -> list[dict[str, Any]]:
        from ..cli import fetch_model_catalog

        return fetch_model_catalog(SimpleNamespace(client=client))

    def _context_window_for(self, model: str) -> int | None:
        with self._lock:
            known = self._model_contexts.get(model)
        if known:
            return int(known)
        from ..model_info import infer_context_window

        inferred = infer_context_window(model)
        return int(inferred) if inferred else None

    def list_models(self) -> dict[str, Any]:
        if not has_credentials(self.config):
            return {"ok": False, "error": "尚未登录，请先在登录面板配置端点与 API key"}
        try:
            client = self.agent.client if self.agent is not None else create_client(self.config)
            entries = self._model_catalog(client)
        except Exception as exc:
            return {"ok": False, "error": f"could not list models: {friendly_error(exc)}"}
        models = [str(entry["id"]) for entry in entries]
        context_windows = {
            str(entry["id"]): int(entry["context_window"])
            for entry in entries
            if entry.get("context_window")
        }
        with self._lock:
            self._model_contexts = dict(context_windows)
        return {
            "ok": True,
            "models": models,
            "current": self.config.model,
            "context_windows": context_windows,
            "logins": self._public_logins(),
        }

    def login(
        self, base_url: str, api_key: str, label: str = ""
    ) -> dict[str, Any]:
        base_url = (base_url or "").strip().rstrip("/")
        api_key = (api_key or "").strip() or "not-needed"
        if not base_url.startswith(("http://", "https://")):
            return {"ok": False, "error": "Base URL 必须以 http:// 或 https:// 开头"}
        saved_url = self.config.base_url
        saved_key = self.config.api_key
        saved_logins = [dict(item) for item in self.config.logins]
        self.config.base_url = base_url
        self.config.api_key = api_key
        try:
            client = create_client(self.config)
            entries = self._model_catalog(client)
        except Exception as exc:
            self.config.base_url = saved_url
            self.config.api_key = saved_key
            return {"ok": False, "error": f"login failed: {friendly_error(exc)}"}
        models = [str(entry["id"]) for entry in entries]
        context_windows = {
            str(entry["id"]): int(entry["context_window"])
            for entry in entries
            if entry.get("context_window")
        }
        self._upsert_login(base_url, api_key, label=label)
        try:
            with self._persist_lock:
                raw = load_config()
                raw.base_url = base_url
                raw.api_key = api_key
                raw.logins = self.config.logins
                save_config(raw)
        except Exception as exc:
            self.config.base_url = saved_url
            self.config.api_key = saved_key
            self.config.logins = saved_logins
            return {"ok": False, "error": f"could not save config: {exc}"}
        with self._lock:
            self._model_contexts = dict(context_windows)
        if self.agent is not None:
            self.agent.client = client
            self.agent._supports_reasoning_effort = True
        self.ui.set_logged_in(True)
        self.ui.info(f"logged in · {base_url}")
        logins = self._public_logins()
        self._emit_patch(logins=logins)
        return {
            "ok": True,
            "models": models,
            "context_windows": context_windows,
            "base_url": base_url,
            "logins": logins,
        }

    # -- saved model login records ------------------------------------------
    def list_logins(self) -> dict[str, Any]:
        return {"ok": True, "logins": self._public_logins()}

    def save_current_login(self, label: str = "") -> dict[str, Any]:
        base_url = str(self.config.base_url or "").strip().rstrip("/")
        if not base_url:
            return {"ok": False, "error": "当前还没有登录端点，请先登录"}
        entry = self._upsert_login(
            base_url,
            str(self.config.api_key or "").strip() or "not-needed",
            label=str(label or ""),
            model=self.config.model or "",
            context_window=int(self.config.context_window or 0),
        )
        self._persist_settings(logins=self.config.logins)
        logins = self._public_logins()
        self._emit_patch(logins=logins)
        return {"ok": True, "login": self._public_login(entry), "logins": logins}

    def use_login(self, login_id: str) -> dict[str, Any]:
        target = None
        for item in self.config.logins:
            if str(item.get("id") or "") == str(login_id or ""):
                target = dict(item)
                break
        if target is None:
            return {"ok": False, "error": "登录记录不存在"}
        base_url = str(target.get("base_url") or "").strip().rstrip("/")
        if not base_url.startswith(("http://", "https://")):
            return {"ok": False, "error": "登录记录的 Base URL 无效"}
        api_key = str(target.get("api_key") or "").strip() or "not-needed"
        saved = (
            self.config.base_url,
            self.config.api_key,
            self.config.model,
            self.config.context_window,
        )
        with self._lock:
            saved_contexts = dict(self._model_contexts)
            self._model_contexts = {}
        self.config.base_url = base_url
        self.config.api_key = api_key
        saved_model = str(target.get("model") or "").strip()
        if saved_model:
            self.config.model = saved_model
        window = None
        if saved_model:
            try:
                stored_window = int(target.get("context_window") or 0)
            except (TypeError, ValueError):
                stored_window = 0
            window = stored_window or self._context_window_for(saved_model)
        window_changed = bool(
            window and int(window) != int(self.config.context_window or 0)
        )
        if window_changed:
            self.config.context_window = int(window)
        try:
            client = create_client(self.config)
        except Exception as exc:
            (
                self.config.base_url,
                self.config.api_key,
                self.config.model,
                self.config.context_window,
            ) = saved
            with self._lock:
                self._model_contexts = saved_contexts
            return {"ok": False, "error": f"切换失败: {friendly_error(exc)}"}
        with self._lock:
            if self.agent is not None:
                self.agent.client = client
                self.agent._supports_reasoning_effort = True
                if window_changed:
                    self.agent.config.context_window = int(window)
                    self.context_percent = int(self.agent.context_percent)
                    self.context_tokens = int(self.agent.context_tokens)
        if saved_model:
            if self.agent is not None:
                self.agent.set_model(saved_model)
            else:
                self.ui.set_model(saved_model)
        updates: dict[str, Any] = {"base_url": base_url, "api_key": api_key}
        if saved_model:
            updates["model"] = saved_model
        if window_changed:
            updates["context_window"] = int(self.config.context_window)
        self._persist_settings(**updates)
        self.ui.set_logged_in(True)
        logins = self._public_logins()
        patch: dict[str, Any] = {"logins": logins}
        if window_changed:
            if self.agent is None:
                self.context_percent = min(
                    100,
                    round(self.context_tokens * 100 / max(1, int(self.config.context_window))),
                ) if self.context_tokens else 0
            patch["context_window"] = int(self.config.context_window)
            patch["context_percent"] = int(self.context_percent)
            patch["context_tokens"] = int(self.context_tokens)
        self._emit_patch(**patch)
        return {
            "ok": True,
            "login": self._public_login(target),
            "logins": logins,
            "model": saved_model,
            "context_window": int(self.config.context_window),
            "base_url": base_url,
        }

    def delete_login(self, login_id: str) -> dict[str, Any]:
        target = str(login_id or "")
        kept = [
            item
            for item in self.config.logins
            if str(item.get("id") or "") != target
        ]
        if len(kept) == len(self.config.logins):
            return {"ok": False, "error": "登录记录不存在"}
        self.config.logins = kept
        self._persist_settings(logins=kept)
        logins = self._public_logins()
        self._emit_patch(logins=logins)
        return {"ok": True, "logins": logins}

    def set_workspace(self, path: str) -> dict[str, Any]:
        if self.busy:
            return {"ok": False, "error": "正在运行，请先停止当前任务"}
        raw = str(path or "").strip()
        if not raw:
            return {"ok": False, "error": "工作区路径不能为空"}
        target = Path(raw).expanduser()
        if not target.is_absolute():
            target = self.cwd / target
        try:
            target = target.resolve()
        except OSError as exc:
            return {"ok": False, "error": f"无效路径: {exc}"}
        if not target.is_dir():
            return {"ok": False, "error": f"目录不存在: {target}"}
        with self._lock:
            self.cwd = target
            self.permissions.cwd = target
            self.session = None
            self.agent = None
            self.blocks = []
            self._reset_turn_pointers()
            self.context_percent = 0
            self.context_tokens = 0
            state = self._snapshot_unlocked()
        self.emit("blocks.replace", {"blocks": []})
        self.emit("state", state)
        self._emit_sessions()
        return {"ok": True, "state": state}

    def set_show_reasoning(self, enabled: bool) -> dict[str, Any]:
        self.ui.show_reasoning = bool(enabled)
        self.config.show_reasoning = bool(enabled)
        self._persist_settings(show_reasoning=bool(enabled))
        self._emit_patch(show_reasoning=bool(enabled))
        return {"ok": True}

    def set_preferences(self, data: dict[str, Any]) -> dict[str, Any]:
        valid_themes = ("system", "light", "dark")
        valid_palettes = ("deepseek", "claude", "parchment", "forest", "dusk", "rose")
        updates: dict[str, Any] = {}
        if isinstance(data, dict):
            theme = str(data.get("theme") or "")
            if theme in valid_themes:
                updates["theme"] = theme
            palette = str(data.get("palette") or "")
            if palette in valid_palettes:
                updates["palette"] = palette
            if isinstance(data.get("name"), str):
                updates["display_name"] = data["name"][:48]
            if isinstance(data.get("avatar"), str):
                updates["avatar"] = data["avatar"][:8]
        if not updates:
            return {"ok": False, "error": "没有可保存的设置"}
        with self._lock:
            for key, value in updates.items():
                setattr(self.config, key, value)
            preferences = self._preferences_unlocked()
        self._persist_settings(**updates)
        self._emit_patch(preferences=preferences)
        return {"ok": True, "preferences": preferences}

    # -- slash commands ------------------------------------------------------
    def _handle_slash(self, line: str) -> dict[str, Any]:
        parts = line.split(maxsplit=1)
        command = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if command in ("/help",):
            self.ui.info(HELP_TEXT)
            return {"ok": True}
        if command in ("/new", "/clear"):
            return self.new_session()
        if command == "/compact":
            self._start_compact()
            return {"ok": True}
        if command == "/session":
            session = self._session_snapshot()
            if session is None:
                self.ui.info("还没有活动会话；发送第一条消息后创建。")
            else:
                usage = self.agent.total_usage if self.agent else None
                lines = [
                    f"session  {session['id']}",
                    f"file     {session['path']}",
                    f"messages {session['messages']} · ctx {self.context_percent}% "
                    f"({format_int(self.context_tokens)} tok)",
                ]
                if usage is not None:
                    lines.append(
                        f"usage    {format_int(usage.prompt_tokens)}↑ "
                        f"{format_int(usage.completion_tokens)}↓"
                    )
                self.ui.info("\n".join(lines))
            return {"ok": True}
        if command == "/status":
            label = {"smp": "minimal · pwsh only", "chat": "chat · no tools"}.get(
                self.preset, "standard"
            )
            lines = [
                f"model     {self.config.model}",
                f"endpoint  {self.config.base_url or 'https://api.openai.com/v1 (default)'}",
                f"api key   {'set' if self.config.api_key else 'missing'}",
                f"preset    {self.preset} ({label})",
            ]
            if self.preset not in ("smp", "chat"):
                lines.append(f"permission {self.permissions.label}")
            lines += [
                f"effort    {self.effort} · ultracode {'on' if self.ultracode else 'off'}",
                f"reasoning {'expanded' if self.ui.show_reasoning else 'collapsed'}",
                f"context   {self.context_percent}% ({format_int(self.context_tokens)} / "
                f"{format_int(self.config.context_window)})",
                f"session   {self.session.id if self.session is not None else '—'}",
            ]
            self.ui.info("\n".join(lines))
            return {"ok": True}
        if command == "/resume":
            if arg:
                return self.open_session(arg)
            infos = list_sessions(self.cwd)
            if not infos:
                self.ui.info("当前工作区没有保存的会话。")
            else:
                self.ui.info("在左侧会话列表点击即可恢复；也可用 /resume <id>。")
            return {"ok": True, "action": "focus_sidebar"}
        if command == "/export":
            session = self.session
            if session is None or isinstance(session, NullSession) or self.agent is None:
                self.ui.warn("还没有活动会话可导出。")
                return {"ok": True}
            target = Path(arg).expanduser() if arg else self.cwd / f"ela-{session.id}.md"
            if not target.is_absolute():
                target = self.cwd / target
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(
                    self.agent.export_markdown(), encoding="utf-8", newline="\n"
                )
            except OSError as exc:
                self.ui.error(f"export failed: {exc}")
            else:
                self.ui.info(f"exported {target}")
            return {"ok": True}
        if command == "/model":
            if arg:
                result = self.change_model(arg, persist=False)
                if result.get("ok"):
                    self.ui.info(f"model → {arg} (session only)")
                return result
            if not has_credentials(self.config):
                self.ui.warn("not logged in; use /login first")
                return {"ok": True}
            return {"ok": True, "action": "model_picker"}
        if command == "/login":
            return {"ok": True, "action": "login"}
        if command == "/effort":
            if not arg:
                return {"ok": True, "action": "effort_picker"}
            bits = arg.split()
            if bits[0] in ("low", "medium", "high"):
                result = self.set_effort(effort=bits[0])
                if result.get("ok"):
                    self.ui.info(f"effort → {bits[0]}")
                return result
            if bits[0] in ("ultracode", "ultra"):
                if self.preset == "smp":
                    self.ui.warn("ultracode is unavailable in the minimal preset")
                    return {"ok": False}
                if self.preset == "chat":
                    self.ui.warn("ultracode is unavailable in chat mode")
                    return {"ok": False}
                value = bits[1].lower() if len(bits) > 1 else "on"
                enabled = value in ("on", "1", "true", "yes")
                self.set_effort(ultracode=enabled)
                self.ui.info(f"ultracode → {'on' if enabled else 'off'}")
                return {"ok": True}
            self.ui.warn("usage: /effort low|medium|high|ultracode on|off")
            return {"ok": False}
        if command == "/permissions":
            if self.permissions.locked:
                self.ui.warn("permissions are not adjustable in this mode")
                return {"ok": False}
            if not arg:
                self.ui.info(f"permissions: {self.permissions.label}")
                self.ui.info("  /permissions auto|ask|readonly|autoreview|cycle")
                return {"ok": True}
            result = self.set_permission(arg)
            if result.get("ok"):
                self.ui.info(f"permissions → {self.permissions.label}")
            return result
        if command == "/cot":
            value = arg.lower()
            if value in ("on", "true", "1", "yes", "expand", "expanded"):
                enabled = True
            elif value in ("off", "false", "0", "no", "collapse", "collapsed"):
                enabled = False
            else:
                enabled = not bool(self.ui.show_reasoning)
            self.set_show_reasoning(enabled)
            self.ui.info(
                f"reasoning {'expanded' if enabled else 'collapsed'}"
            )
            return {"ok": True}
        if command == "/verbose":
            self.ui.verbose = not self.ui.verbose
            self.config.verbose = self.ui.verbose
            self.ui.info(f"verbose {'on' if self.ui.verbose else 'off'}")
            self._emit_patch(verbose=bool(self.ui.verbose))
            return {"ok": True}
        if command == "/goal":
            if self.preset == "smp":
                self.ui.warn("goal is unavailable in the minimal preset")
                return {"ok": False}
            if self.preset == "chat":
                self.ui.warn("goal is unavailable in chat mode")
                return {"ok": False}
            if not arg:
                self.ui.info("usage: /goal <task> — plan and execute this goal once")
                return {"ok": True}
            if arg.lower() in ("on", "off"):
                self.ui.info("goal is per-command; use /goal <task>")
                return {"ok": True}
            self._start_goal(arg)
            return {"ok": True}
        self.ui.warn(f"unknown command: {command}  (try /help)")
        return {"ok": False, "error": f"unknown command: {command}"}

    # -- right sidebar: artifacts, preview, terminal -------------------------
    def list_artifacts(self) -> dict[str, Any]:
        """Files written or edited by the model in the active transcript."""
        with self._lock:
            blocks = [dict(block) for block in self.blocks]
            cwd = self.cwd
        entries: dict[str, dict[str, Any]] = {}
        for block in blocks:
            if block.get("type") != "tool":
                continue
            name = str(block.get("name") or "")
            if name not in ("write", "edit"):
                continue
            if block.get("status") == "running" or block.get("ok") is False:
                continue
            raw = str(block.get("summary") or "").strip()
            if not raw:
                continue
            target = resolve_path(cwd, raw)
            display = _display_path(target, cwd)
            key = os.path.normcase(str(target))
            info = entries.pop(key, None) or {
                "path": display,
                "action": "write",
                "exists": False,
                "size": 0,
                "lines": 0,
                "updated": None,
            }
            info["path"] = display
            info["action"] = "edit" if name == "edit" else "write"
            try:
                stat = target.stat()
                if target.is_file():
                    info["exists"] = True
                    info["size"] = stat.st_size
                    info["updated"] = stat.st_mtime
                    info["lines"] = _line_count(target)
                else:
                    info["exists"] = False
            except OSError:
                info["exists"] = False
            # Re-insert so the most recently touched file comes last.
            entries[key] = info
        return {
            "cwd": str(cwd),
            "workspace": project_name(str(cwd)),
            "files": list(reversed(list(entries.values()))),
        }

    def read_file(self, relative: str) -> dict[str, Any]:
        raw = str(relative or "").strip()
        if not raw:
            return {"ok": False, "error": "缺少文件路径"}
        with self._lock:
            cwd = self.cwd
        try:
            target = resolve_path(cwd, raw)
        except OSError as exc:
            return {"ok": False, "error": f"无效路径: {exc}"}
        try:
            target.relative_to(cwd)
        except ValueError:
            return {"ok": False, "error": "只能查看工作区内的文件"}
        display = _display_path(target, cwd)
        if not target.is_file():
            return {"ok": False, "error": f"文件不存在: {display}"}
        try:
            size = target.stat().st_size
            with open(target, "rb") as handle:
                data = handle.read(MAX_PREVIEW_BYTES + 1)
        except OSError as exc:
            return {"ok": False, "error": f"读取失败: {exc}"}
        truncated = len(data) > MAX_PREVIEW_BYTES
        data = data[:MAX_PREVIEW_BYTES]
        if b"\x00" in data[:4096]:
            return {"ok": False, "error": "二进制文件无法预览", "path": display, "size": size}
        text = data.decode("utf-8", errors="replace")
        return {
            "ok": True,
            "path": display,
            "content": text,
            "size": size,
            "lines": text.count("\n") + (0 if not text or text.endswith("\n") else 1),
            "truncated": truncated,
        }

    def run_terminal(self, command: str, timeout: Any = None) -> dict[str, Any]:
        """Run a standalone PowerShell command in the workspace (no transcript)."""
        raw = str(command or "").strip()
        if not raw:
            return {"ok": False, "error": "命令不能为空"}
        args: dict[str, Any] = {"command": raw}
        if timeout not in (None, ""):
            try:
                args["timeout"] = int(timeout)
            except (TypeError, ValueError):
                pass
        with self._lock:
            cwd = self.cwd
            cancel = threading.Event()
            self._terminal_cancel = cancel
        started = time.perf_counter()
        try:
            output = execute_tool("pwsh", args, cwd, should_stop=cancel.is_set)
        finally:
            with self._lock:
                if self._terminal_cancel is cancel:
                    self._terminal_cancel = None
        elapsed = time.perf_counter() - started
        return {
            "ok": True,
            "exit_ok": result_ok(output),
            "output": output,
            "elapsed": round(elapsed, 3),
            "cwd": str(cwd),
        }

    def cancel_terminal(self) -> dict[str, Any]:
        with self._lock:
            cancel = self._terminal_cancel
        if cancel is not None:
            cancel.set()
        return {"ok": True}

    # -- context window breakdown -------------------------------------------
    def context_breakdown(self) -> dict[str, Any]:
        with self._lock:
            agent = self.agent
            window = max(1, int(self.config.context_window or 128000))
            busy = self.busy
            has_session = self.session is not None and not isinstance(
                self.session, NullSession
            )
            preset = self.preset
        if agent is None:
            return {
                "ok": True,
                "tokens": 0,
                "window": window,
                "percent": 0,
                "items": [],
                "can_compact": False,
                "busy": busy,
                "preset": preset,
                "metrics": {
                    "output_speed": None,
                    "cache_hit_rate": None,
                    "completion_tokens": 0,
                    "prompt_tokens": 0,
                    "cached_tokens": 0,
                    "generation_seconds": 0.0,
                },
            }
        messages = list(agent.messages)
        system_tokens = 0
        rest = messages
        if messages and messages[0].get("role") == "system":
            system_tokens = estimate_message_tokens(messages[0])
            rest = messages[1:]
        tools_tokens = (
            int(getattr(agent, "_tool_tokens", 0) or 0) if agent.tools else 0
        )
        buckets = {"user": 0, "assistant": 0, "tool": 0}
        for message in rest:
            role = str(message.get("role") or "")
            tokens = estimate_message_tokens(message)
            if role in buckets:
                buckets[role] += tokens
            else:
                buckets["user"] += tokens
        total = int(agent.context_tokens)
        categorized = system_tokens + tools_tokens + sum(buckets.values())
        other = max(0, total - categorized)
        items: list[dict[str, Any]] = [
            {"id": "system", "label": "系统提示词", "tokens": system_tokens},
            {"id": "tools", "label": "系统工具", "tokens": tools_tokens},
        ]
        if buckets["user"]:
            items.append(
                {"id": "user", "label": "用户消息", "tokens": buckets["user"]}
            )
        if buckets["assistant"]:
            items.append(
                {
                    "id": "assistant",
                    "label": "助手回复",
                    "tokens": buckets["assistant"],
                }
            )
        if buckets["tool"]:
            items.append(
                {"id": "tool", "label": "工具结果", "tokens": buckets["tool"]}
            )
        if other:
            items.append({"id": "other", "label": "其他", "tokens": other})
        total_usage = getattr(agent, "total_usage", None)
        prompt_total = int(getattr(total_usage, "prompt_tokens", 0) or 0)
        completion_total = int(getattr(total_usage, "completion_tokens", 0) or 0)
        cached_total = int(getattr(total_usage, "cached_prompt_tokens", 0) or 0)
        cached_total = min(cached_total, prompt_total) if prompt_total > 0 else cached_total
        generation_seconds = float(getattr(agent, "generation_seconds", 0.0) or 0.0)
        output_speed = (
            round(completion_total / generation_seconds, 1)
            if generation_seconds > 0 and completion_total > 0
            else None
        )
        cache_hit_rate = (
            round(cached_total * 100 / prompt_total, 1)
            if prompt_total > 0
            else None
        )
        return {
            "ok": True,
            "tokens": total,
            "window": window,
            "percent": int(agent.context_percent),
            "items": items,
            "can_compact": bool(has_session) and not busy and len(messages) > 2,
            "busy": busy,
            "preset": preset,
            "metrics": {
                "output_speed": output_speed,
                "cache_hit_rate": cache_hit_rate,
                "completion_tokens": completion_total,
                "prompt_tokens": prompt_total,
                "cached_tokens": cached_total,
                "generation_seconds": round(generation_seconds, 2),
            },
        }

    # -- direct frontend queries ---------------------------------------------
    def get_sessions(self) -> dict[str, Any]:
        with self._lock:
            cwd = self.cwd
        return {"projects": list_projects(cwd), "cwd": str(cwd)}

    def get_stats(self, range_key: str = "all") -> dict[str, Any]:
        return usage_stats(range_key)

    def search(self, query: str) -> dict[str, Any]:
        return {"results": search_sessions(query)}

    # -- history archive / delete -------------------------------------------
    def list_archive(self) -> dict[str, Any]:
        return {"items": list_archived()}

    def _detach_removed_active(self, session_id: str) -> None:
        if self.session is not None and getattr(self.session, "id", None) == session_id:
            self.new_session()
        else:
            self._emit_sessions()

    def archive_session(self, session_id: str) -> dict[str, Any]:
        if self.busy:
            return {"ok": False, "error": "正在运行，请先停止当前任务"}
        sid, error = archive_session_file(str(session_id or ""))
        if error:
            return {"ok": False, "error": error}
        self._detach_removed_active(sid or "")
        return {"ok": True, "id": sid}

    def restore_session(self, session_id: str) -> dict[str, Any]:
        sid, error = restore_archived(str(session_id or ""))
        if error:
            return {"ok": False, "error": error}
        self._emit_sessions()
        return {"ok": True, "id": sid}

    def delete_session(self, session_id: str) -> dict[str, Any]:
        if self.busy:
            return {"ok": False, "error": "正在运行，请先停止当前任务"}
        sid, error = delete_session_file(str(session_id or ""))
        if error:
            return {"ok": False, "error": error}
        self._detach_removed_active(sid or "")
        return {"ok": True, "id": sid}

    def delete_archived(self, ids: Any) -> dict[str, Any]:
        if isinstance(ids, str):
            ids = [ids]
        if not isinstance(ids, list):
            ids = []
        cleaned = [str(item).strip() for item in ids if str(item or "").strip()]
        if not cleaned:
            return {"ok": False, "error": "未选择任何归档记录"}
        deleted, errors = delete_archived_files(cleaned)
        return {"ok": deleted > 0 or not errors, "deleted": deleted, "errors": errors}


    def respond_approval(self, request_id: str, allow: bool) -> dict[str, Any]:
        ok = self.ui.resolve_approval(str(request_id), bool(allow))
        return {"ok": ok}

    def respond_askuser(self, request_id: str, answer: str) -> dict[str, Any]:
        ok = self.ui.resolve_askuser(str(request_id), str(answer))
        return {"ok": ok}

    def debug_state_json(self) -> str:
        return json.dumps(self.snapshot(), ensure_ascii=False)
