"""Desktop UI adapter: agent events -> transcript blocks + SSE requests.

Blocking interactions the agent expects synchronously (approve / ask_user) are
turned into request events for the web frontend and wait on a threading.Event,
the same pattern the full-screen terminal UI uses.
"""

from __future__ import annotations

import threading

from ..ui import UI, approval_preview, sanitize

APPROVAL_WAIT_SECONDS = 300.0
ASKUSER_WAIT_SECONDS = 600.0


class DesktopUI(UI):
    """UI implementation that forwards everything to a DesktopBridge."""

    supports_modal_ask = False
    supports_modal_effort = False
    supports_permission_modal = False
    supports_login_modal = False
    supports_model_picker = False

    def __init__(self, bridge):
        self.bridge = bridge
        self.verbose = False
        self.show_reasoning = True
        self.preset = "std"
        self._pending_lock = threading.Lock()
        self._approvals: dict[str, dict] = {}
        self._questions: dict[str, dict] = {}

    # -- streaming / lifecycle ---------------------------------------------
    def turn_start(self) -> None:
        self.bridge.ui_turn_start()

    def request_start(self, label: str = "thinking") -> None:
        self.bridge.ui_request_start(label)

    def reasoning(self, delta: str) -> None:
        if self.show_reasoning and delta:
            self.bridge.ui_reasoning(delta)

    def text(self, delta: str) -> None:
        if delta:
            self.bridge.ui_text(delta)

    def request_finish(self) -> None:
        self.bridge.ui_request_finish()

    def tool_start(self, name: str, summary: str) -> None:
        self.bridge.ui_tool_start(name, summary)

    def tool_end(self, name, summary, result, elapsed, ok) -> None:
        self.bridge.ui_tool_end(name, summary, result, elapsed, ok)

    def turn_end(
        self, elapsed, usage, context_percent: int, steps: int, ok: bool = True
    ) -> None:
        self.bridge.ui_turn_end(elapsed, usage, context_percent, steps, ok)

    def info(self, message: str) -> None:
        self.bridge.ui_notice("info", message)

    def warn(self, message: str) -> None:
        self.bridge.ui_notice("warn", message)

    def error(self, message: str) -> None:
        self.bridge.ui_notice("error", message)

    def println(self, text: str = "") -> None:
        if text.strip():
            self.bridge.ui_notice("info", text)

    # -- state patches ------------------------------------------------------
    def set_context(self, percent: int, tokens: int) -> None:
        self.bridge.set_context(percent, tokens)

    def set_model(self, model: str) -> None:
        self.bridge.set_model_state(model)

    def set_permission(self, mode: str) -> None:
        self.bridge.set_permission_state(mode)

    def set_effort(self, effort: str, ultracode: bool) -> None:
        self.bridge.set_effort_state(effort, ultracode)

    def set_preset(self, preset: str) -> None:
        self.bridge.set_preset_state(preset)

    def set_logged_in(self, logged_in: bool) -> None:
        self.bridge.set_logged_in_state(logged_in)

    def clear_transcript(self) -> None:
        self.bridge.ui_clear_transcript()

    def load_history(self, messages) -> None:
        self.bridge.ui_load_history(messages)

    # -- goal ---------------------------------------------------------------
    def goal_start(self, goal: str) -> None:
        self.bridge.ui_goal_start(goal)

    def goal_plan(self, goal: str, tasks) -> None:
        self.bridge.ui_goal_plan(goal, list(tasks))

    def goal_task_start(self, index: int, total: int, title: str) -> None:
        self.bridge.ui_goal_task_start(index, total, title)

    def goal_task_end(self, index, total, title, ok, elapsed, summary) -> None:
        self.bridge.ui_goal_task_end(index, total, title, ok, elapsed, summary)

    def goal_finish(self, ok: bool, completed: int, total: int) -> None:
        self.bridge.ui_goal_finish(ok, completed, total)

    # -- blocking requests --------------------------------------------------
    def approve(self, tool: str, summary: str, detail: str) -> bool:
        request_id = self.bridge.new_request_id("approval")
        payload = {
            "id": request_id,
            "tool": sanitize(str(tool)),
            "summary": sanitize(str(summary))[:200],
            "preview": approval_preview(detail),
            "detail": sanitize(str(detail))[:20_000],
        }
        entry = {"event": threading.Event(), "allowed": False}
        with self._pending_lock:
            self._approvals[request_id] = entry
        self.bridge.emit("approval.request", payload)
        try:
            entry["event"].wait(APPROVAL_WAIT_SECONDS)
            return bool(entry["allowed"])
        finally:
            with self._pending_lock:
                self._approvals.pop(request_id, None)

    def ask_user(self, question: str, options: list[str]) -> str:
        request_id = self.bridge.new_request_id("ask")
        payload = {
            "id": request_id,
            "question": sanitize(str(question)),
            "options": [sanitize(str(item)) for item in options],
        }
        entry = {"event": threading.Event(), "answer": "User did not answer."}
        with self._pending_lock:
            self._questions[request_id] = entry
        self.bridge.emit("askuser.request", payload)
        try:
            entry["event"].wait(ASKUSER_WAIT_SECONDS)
            return str(entry["answer"] or "User did not answer.")
        finally:
            with self._pending_lock:
                self._questions.pop(request_id, None)

    def resolve_approval(self, request_id: str, allow: bool) -> bool:
        with self._pending_lock:
            entry = self._approvals.get(request_id)
        if entry is None:
            return False
        entry["allowed"] = bool(allow)
        entry["event"].set()
        return True

    def resolve_askuser(self, request_id: str, answer: str) -> bool:
        with self._pending_lock:
            entry = self._questions.get(request_id)
        if entry is None:
            return False
        entry["answer"] = str(answer or "User did not answer.")
        entry["event"].set()
        return True

    def cancel_pending(self) -> None:
        with self._pending_lock:
            approvals = list(self._approvals.items())
            questions = list(self._questions.items())
        for _, entry in approvals:
            entry["allowed"] = False
            entry["event"].set()
        for _, entry in questions:
            entry["answer"] = "User cancelled the question."
            entry["event"].set()
