from __future__ import annotations

import http.client
import json
import queue
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ela.cli as ela_cli
import ela.config as ela_config
import ela.session as ela_session
from ela.agent import Agent
from ela.config import Config
from ela.desktop import launch
from ela.desktop.blocks import messages_to_blocks, result_ok
from ela.desktop.bridge import DesktopBridge
from ela.desktop.history import list_projects, search_sessions, usage_stats
from ela.desktop.server import WEB_DIR, start_server, stop_server
from ela.desktop.ui import DesktopUI
from ela.permissions import PermissionManager, PermissionMode
from ela.session import Session
from ela.ui import NullUI


def delta(content=None, tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls)


def chunk(delta_obj=None, finish=None, usage=None):
    choices = []
    if delta_obj is not None:
        choices.append(SimpleNamespace(delta=delta_obj, finish_reason=finish))
    return SimpleNamespace(choices=choices, usage=usage)


class FakeCompletions:
    def __init__(self, streams):
        self.streams = list(streams)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return iter(self.streams.pop(0))


class FakeClient:
    def __init__(self, streams):
        self.completions = FakeCompletions(streams)
        self.chat = SimpleNamespace(completions=self.completions)

    def with_options(self, **kwargs):
        return self


class TempHomeMixin:
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.sessions = self.home / "sessions"
        self.sessions.mkdir()
        self.cwd = self.home / "project"
        self.cwd.mkdir()
        self._patches = [
            mock.patch.object(ela_config, "ELA_HOME", self.home),
            mock.patch.object(ela_config, "CONFIG_PATH", self.home / "config.json"),
            mock.patch.object(ela_config, "SESSIONS_DIR", self.sessions),
            mock.patch.object(ela_config, "ARCHIVE_DIR", self.home / "archive"),
            mock.patch.object(ela_session, "SESSIONS_DIR", self.sessions),
        ]
        for patch in self._patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self._patches):
            patch.stop()
        self._tmp.cleanup()


class BlockTests(unittest.TestCase):
    def test_messages_to_blocks_hides_internal_and_maps_tools(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix it"},
            {"role": "user", "content": "[ela-internal]\nGoal", "_ela_internal": True},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {
                            "name": "pwsh",
                            "arguments": json.dumps({"command": "pytest -q"}),
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "failures\nexit 2"},
            {"role": "assistant", "content": "fixed", "_ela_internal": False},
        ]
        blocks = messages_to_blocks(messages)
        kinds = [block["type"] for block in blocks]
        self.assertEqual(kinds, ["user", "tool", "assistant"])
        tool = blocks[1]
        self.assertEqual(tool["name"], "pwsh")
        self.assertEqual(tool["summary"], "pytest -q")
        self.assertEqual(tool["status"], "done")
        self.assertFalse(tool["ok"])
        self.assertIn("exit 2", tool["result"])
        self.assertEqual(blocks[2]["text"], "fixed")

    def test_terminal_message_becomes_terminal_block(self):
        blocks = messages_to_blocks(
            [{"role": "user", "content": "[terminal] $ ls\nfile.txt\nok"}]
        )
        self.assertEqual(blocks[0]["type"], "terminal")
        self.assertEqual(blocks[0]["command"], "ls")
        self.assertIn("file.txt", blocks[0]["output"])

    def test_unanswered_tool_call_is_marked_failed(self):
        blocks = messages_to_blocks(
            [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "c9",
                            "function": {"name": "read", "arguments": '{"paths":["a.py"]}'},
                        }
                    ],
                }
            ]
        )
        self.assertEqual(blocks[0]["status"], "done")
        self.assertFalse(blocks[0]["ok"])
        self.assertIn("interrupted", blocks[0]["result"])

    def test_result_ok(self):
        self.assertTrue(result_ok("Wrote file"))
        self.assertFalse(result_ok("Error: nope"))
        self.assertFalse(result_ok("out\nexit 1"))
        self.assertTrue(result_ok("out\nexit 0"))


class HistoryTests(TempHomeMixin, unittest.TestCase):
    def test_projects_group_sessions_and_active_workspace_comes_first(self):
        other = self.home / "other"
        other.mkdir()
        first = Session(self.cwd, model="m-a")
        first.append({"role": "user", "content": "first prompt"})
        second = Session(other, model="m-b")
        second.append({"role": "user", "content": "elsewhere prompt"})

        projects = list_projects(self.cwd)
        self.assertEqual(len(projects), 2)
        self.assertTrue(projects[0]["active"])
        self.assertEqual(projects[0]["name"], "project")
        self.assertEqual(projects[0]["sessions"][0]["title"], "first prompt")
        self.assertEqual(projects[1]["name"], "other")

    def test_usage_stats_and_search(self):
        session = Session(self.cwd, model="deepseek-chat")
        session.append({"role": "user", "content": "please find the needle here"})
        session.append({"role": "assistant", "content": "answer with more words"})
        session.append({"role": "tool", "tool_call_id": "x", "content": "output"})

        stats = usage_stats("all")
        self.assertEqual(stats["sessions"], 1)
        self.assertEqual(stats["messages"], 3)
        self.assertGreater(stats["tokens"], 0)
        self.assertEqual(stats["top_model"], "deepseek-chat")
        self.assertEqual(stats["active_days"], 1)
        self.assertGreaterEqual(len(stats["heat"]), 140)
        self.assertEqual(stats["models"][0]["model"], "deepseek-chat")

        hits = search_sessions("needle")
        self.assertEqual(len(hits), 1)
        self.assertIn("needle", hits[0]["match"])
        self.assertEqual(search_sessions("no-such-token"), [])


class PresetAndBridgeTests(TempHomeMixin, unittest.TestCase):
    def make_bridge(self, **kwargs):
        config = kwargs.pop("config", None) or Config(model="fake-model", permission="ask")
        if "client" in kwargs:
            client = kwargs.pop("client")
        else:
            client = FakeClient([])
        with mock.patch("ela.agent.create_client", return_value=client):
            return DesktopBridge(self.cwd, config=config, **kwargs)

    def test_agent_set_preset_switches_tools_and_permission_lock(self):
        agent = Agent(
            Config(model="m", permission="ask"),
            self.cwd,
            NullUI(),
            Session(self.cwd, model="m"),
            client=FakeClient([]),
            permissions=PermissionManager(self.cwd, PermissionMode.ASK),
            preset="std",
        )
        self.assertIn("read", {t["function"]["name"] for t in agent.tools})

        agent.set_ultracode(True)
        self.assertIn("task", {t["function"]["name"] for t in agent.tools})

        agent.set_preset("smp")
        self.assertEqual(agent.preset, "smp")
        self.assertTrue(agent.permissions.locked)
        self.assertEqual(agent.permissions.mode, PermissionMode.FULL)
        self.assertFalse(agent.ultracode)
        self.assertEqual({t["function"]["name"] for t in agent.tools}, {"pwsh"})

        agent.set_preset("chat")
        self.assertEqual(agent.tools, [])

        agent.set_preset("std")
        self.assertEqual(agent.preset, "std")
        self.assertFalse(agent.permissions.locked)
        self.assertEqual(agent.permissions.mode, PermissionMode.ASK)
        self.assertIn("write", {t["function"]["name"] for t in agent.tools})

    def test_bridge_preset_switch_persists_std_smp_but_not_chat(self):
        bridge = self.make_bridge()
        self.assertEqual(bridge.snapshot()["preset"], "std")

        self.assertTrue(bridge.set_preset("smp")["ok"])
        snapshot = bridge.snapshot()
        self.assertEqual(snapshot["preset"], "smp")
        self.assertTrue(snapshot["permission"]["locked"])
        self.assertEqual(snapshot["permission"]["mode"], "full")
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["preset"], "smp")

        self.assertTrue(bridge.set_preset("chat")["ok"])
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["preset"], "smp")
        self.assertEqual(bridge.snapshot()["preset"], "chat")
        self.assertFalse(bridge.set_permission("ask")["ok"])

        self.assertTrue(bridge.set_preset("std")["ok"])
        snapshot = bridge.snapshot()
        self.assertEqual(snapshot["permission"]["mode"], "ask")
        self.assertFalse(snapshot["permission"]["locked"])
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["preset"], "std")

    def test_bridge_rejects_switches_while_busy(self):
        bridge = self.make_bridge()
        bridge.busy = True
        self.assertFalse(bridge.set_preset("smp")["ok"])
        self.assertFalse(bridge.new_session()["ok"])
        self.assertFalse(bridge.set_workspace(str(self.cwd))["ok"])
        bridge.busy = False

    def test_bridge_effort_and_workspace(self):
        bridge = self.make_bridge()
        self.assertTrue(bridge.set_effort("high", False)["ok"])
        self.assertEqual(bridge.snapshot()["effort"], "high")
        self.assertTrue(bridge.set_effort(ultracode=True)["ok"])
        self.assertTrue(bridge.snapshot()["ultracode"])

        self.assertTrue(bridge.set_preset("smp")["ok"])
        self.assertTrue(bridge.set_effort("high")["ok"])
        self.assertEqual(bridge.snapshot()["effort"], "high")
        self.assertFalse(bridge.set_effort(ultracode=True)["ok"])
        self.assertFalse(bridge.snapshot()["ultracode"])
        self.assertTrue(bridge.set_preset("chat")["ok"])
        self.assertTrue(bridge.set_effort("low")["ok"])
        self.assertEqual(bridge.snapshot()["effort"], "low")
        self.assertFalse(bridge.set_effort(ultracode=True)["ok"])

        target = self.home / "another"
        target.mkdir()
        result = bridge.set_workspace(str(target))
        self.assertTrue(result["ok"])
        self.assertEqual(bridge.snapshot()["cwd"], str(target.resolve()))
        self.assertEqual(bridge.permissions.cwd, target.resolve())
        self.assertFalse(bridge.set_workspace(str(self.home / "missing"))["ok"])

    def test_bridge_login_saves_and_rolls_back(self):
        bridge = self.make_bridge()
        with mock.patch(
            "ela.cli.fetch_model_catalog",
            return_value=[
                {"id": "model-x", "context_window": None},
                {"id": "model-y", "context_window": None},
            ],
        ):
            result = bridge.login("https://example.test/v1", "sk-test")
        self.assertTrue(result["ok"])
        self.assertEqual(result["models"], ["model-x", "model-y"])
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["base_url"], "https://example.test/v1")
        self.assertEqual(disk["api_key"], "sk-test")
        self.assertTrue(bridge.snapshot()["logged_in"])
        self.assertEqual(list(self.sessions.glob("*.jsonl")), [])

        with mock.patch("ela.cli.fetch_model_catalog", side_effect=RuntimeError("boom")):
            failed = bridge.login("https://bad.test/v1", "sk-bad")
        self.assertFalse(failed["ok"])
        self.assertIn("login failed", failed["error"])
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["base_url"], "https://example.test/v1")
        self.assertEqual(disk["api_key"], "sk-test")

    def test_slash_help_adds_notice_and_login_action(self):
        bridge = self.make_bridge(
            config=Config(model="fake-model", permission="ask", api_key="k")
        )
        self.assertTrue(bridge.send_message("/help")["ok"])
        notices = [b for b in bridge.snapshot()["blocks"] if b["type"] == "notice"]
        self.assertTrue(notices)
        self.assertIn("/compact", notices[0]["text"])
        self.assertEqual(bridge.send_message("/login")["action"], "login")
        self.assertEqual(bridge.send_message("/model")["action"], "model_picker")
        self.assertTrue(bridge.send_message("/cot off")["ok"])
        self.assertFalse(bridge.snapshot()["show_reasoning"])

    def test_open_cli_session_reads_records(self):
        cli_session = Session(self.cwd, model="cli-model")
        cli_session.append({"role": "user", "content": "from the terminal"})
        cli_session.append({"role": "assistant", "content": "terminal answer"})
        bridge = self.make_bridge()
        result = bridge.open_session(cli_session.id)
        self.assertTrue(result["ok"])
        snapshot = bridge.snapshot()
        self.assertEqual(snapshot["model"], "cli-model")
        self.assertEqual(snapshot["session"]["id"], cli_session.id)
        texts = [b.get("text") for b in snapshot["blocks"] if b["type"] in ("user", "assistant")]
        self.assertEqual(texts, ["from the terminal", "terminal answer"])

    def test_open_session_switches_workspace(self):
        other = self.home / "external"
        other.mkdir()
        cli_session = Session(other, model="m-ext")
        cli_session.append({"role": "user", "content": "external prompt"})
        bridge = self.make_bridge()
        self.assertTrue(bridge.open_session(cli_session.id)["ok"])
        self.assertEqual(bridge.snapshot()["cwd"], str(other.resolve()))
        self.assertEqual(bridge.snapshot()["workspace"], "external")
        self.assertFalse(bridge.open_session("missing-id")["ok"])

    def test_model_context_detection_catalog_and_switch(self):
        from ela import cli as cli_module
        from ela.model_info import extract_context_window, infer_context_window

        self.assertEqual(
            extract_context_window(SimpleNamespace(id="m", context_length=64000)),
            64000,
        )
        self.assertEqual(
            extract_context_window({"id": "m", "top_provider": {"context_length": 32768}}),
            32768,
        )
        self.assertIsNone(extract_context_window(SimpleNamespace(id="m")))
        self.assertEqual(infer_context_window("gpt-4.1-mini"), 1_047_576)
        self.assertEqual(infer_context_window("claude-sonnet-4"), 200_000)
        self.assertEqual(infer_context_window("deepseek-chat"), 128_000)
        self.assertEqual(infer_context_window("gemini-2.5-pro"), 1_048_576)
        self.assertIsNone(infer_context_window("totally-unknown"))

        class FakeModels:
            def list(self):
                return [
                    SimpleNamespace(id="meta-model", context_length=64000),
                    SimpleNamespace(id="deepseek-chat"),
                    SimpleNamespace(id="custom-unknown"),
                ]

        class FakeClient:
            def with_options(self, **kwargs):
                return self

            @property
            def models(self):
                return FakeModels()

        catalog = cli_module.fetch_model_catalog(SimpleNamespace(client=FakeClient()))
        entries = {entry["id"]: entry["context_window"] for entry in catalog}
        self.assertEqual(entries["meta-model"], 64000)
        self.assertEqual(entries["deepseek-chat"], 128000)
        self.assertIsNone(entries["custom-unknown"])

        bridge = self.make_bridge(
            config=Config(
                model="old-model", permission="ask", api_key="k", context_window=128000
            )
        )
        with mock.patch(
            "ela.cli.fetch_model_catalog",
            return_value=[
                {"id": "gpt-4.1", "context_window": 1047576},
                {"id": "custom-model", "context_window": 64000},
                {"id": "old-model", "context_window": None},
            ],
        ):
            listed = bridge.list_models()
        self.assertTrue(listed["ok"])
        self.assertEqual(listed["context_windows"], {"gpt-4.1": 1047576, "custom-model": 64000})

        switched = bridge.change_model("gpt-4.1")
        self.assertEqual(switched["context_window"], 1047576)
        self.assertEqual(bridge.snapshot()["context_window"], 1047576)
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["context_window"], 1047576)

        bridge.change_model("custom-model")
        self.assertEqual(bridge.snapshot()["context_window"], 64000)
        bridge.change_model("unknown-model")
        self.assertEqual(bridge.snapshot()["context_window"], 64000)

    def test_model_actions_do_not_create_empty_sessions(self):
        bridge = self.make_bridge(
            config=Config(model="old-model", permission="ask", api_key="k")
        )
        self.assertTrue(bridge.change_model("new-model")["ok"])
        self.assertEqual(bridge.snapshot()["model"], "new-model")
        with mock.patch(
            "ela.cli.fetch_model_catalog",
            return_value=[
                {"id": "a", "context_window": None},
                {"id": "b", "context_window": None},
            ],
        ):
            listed = bridge.list_models()
        self.assertTrue(listed["ok"])
        self.assertEqual(listed["models"], ["a", "b"])
        self.assertEqual(list(self.sessions.glob("*.jsonl")), [])

    def test_settings_persist_to_config_by_default(self):
        bridge = self.make_bridge()
        self.assertTrue(bridge.set_show_reasoning(False)["ok"])
        self.assertTrue(bridge.set_permission("auto")["ok"])
        self.assertTrue(bridge.set_effort("high", False)["ok"])
        self.assertTrue(bridge.set_effort(None, True)["ok"])
        self.assertTrue(bridge.change_model("saved-model")["ok"])
        prefs = bridge.set_preferences(
            {"theme": "light", "palette": "forest", "name": "Shosi", "avatar": "🚀"}
        )
        self.assertTrue(prefs["ok"])
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertFalse(disk["show_reasoning"])
        self.assertEqual(disk["permission"], "full")
        self.assertEqual(disk["effort"], "high")
        self.assertTrue(disk["ultracode"])
        self.assertEqual(disk["model"], "saved-model")
        self.assertEqual(disk["theme"], "light")
        self.assertEqual(disk["palette"], "forest")
        self.assertEqual(disk["display_name"], "Shosi")
        self.assertEqual(disk["avatar"], "🚀")

        config = ela_config.load_config()
        with mock.patch("ela.agent.create_client", return_value=FakeClient([])):
            again = DesktopBridge(self.cwd, config=config)
        snapshot = again.snapshot()
        self.assertFalse(snapshot["show_reasoning"])
        self.assertEqual(snapshot["permission"]["mode"], "full")
        self.assertEqual(snapshot["effort"], "high")
        self.assertTrue(snapshot["ultracode"])
        self.assertEqual(snapshot["model"], "saved-model")
        self.assertEqual(snapshot["preferences"]["theme"], "light")
        self.assertEqual(snapshot["preferences"]["palette"], "forest")
        self.assertEqual(snapshot["preferences"]["name"], "Shosi")
        self.assertEqual(snapshot["preferences"]["avatar"], "🚀")

    def test_saved_login_records_upsert_use_delete(self):
        bridge = self.make_bridge(
            config=Config(model="model-a", permission="ask", api_key="old-key")
        )
        with mock.patch(
            "ela.cli.fetch_model_catalog",
            return_value=[{"id": "deepseek-chat", "context_window": 128000}],
        ):
            first = bridge.login("https://api.deepseek.com/v1", "sk-secret-1234")
        self.assertTrue(first["ok"])
        self.assertEqual(len(first["logins"]), 1)
        self.assertEqual(first["logins"][0]["label"], "DeepSeek")
        self.assertTrue(first["logins"][0]["active"])
        self.assertNotIn("sk-secret-1234", json.dumps(bridge.snapshot()))

        self.assertTrue(bridge.change_model("deepseek-chat")["ok"])
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["logins"][0]["model"], "deepseek-chat")
        self.assertEqual(disk["logins"][0]["context_window"], 128000)

        self.assertTrue(bridge.save_current_login("My DeepSeek")["ok"])
        self.assertEqual(bridge.snapshot()["logins"][0]["label"], "My DeepSeek")

        with mock.patch(
            "ela.cli.fetch_model_catalog",
            return_value=[{"id": "gpt-4.1", "context_window": 1047576}],
        ):
            second = bridge.login("https://api.openai.com/v1", "sk-openai-9999")
        self.assertTrue(second["ok"])
        self.assertEqual([item["label"] for item in second["logins"]], ["My DeepSeek", "OpenAI"])
        self.assertTrue(bridge.change_model("gpt-4.1")["ok"])
        logins = bridge.snapshot()["logins"]
        self.assertTrue(logins[1]["active"])
        self.assertEqual(logins[1]["model"], "gpt-4.1")
        self.assertEqual(logins[1]["context_window"], 1047576)

        first_id = logins[0]["id"]
        switched = bridge.use_login(first_id)
        self.assertTrue(switched["ok"])
        self.assertEqual(switched["model"], "deepseek-chat")
        snapshot = bridge.snapshot()
        self.assertEqual(snapshot["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(snapshot["model"], "deepseek-chat")
        self.assertEqual(snapshot["context_window"], 128000)
        self.assertTrue(snapshot["logins"][0]["active"])
        self.assertFalse(snapshot["logins"][1]["active"])

        second_id = logins[1]["id"]
        self.assertTrue(bridge.delete_login(second_id)["ok"])
        self.assertFalse(bridge.delete_login(second_id)["ok"])
        self.assertEqual(len(bridge.snapshot()["logins"]), 1)

        config = ela_config.load_config()
        with mock.patch("ela.agent.create_client", return_value=FakeClient([])):
            again = DesktopBridge(self.cwd, config=config)
        persisted = again.snapshot()["logins"]
        self.assertEqual(len(persisted), 1)
        self.assertEqual(persisted[0]["label"], "My DeepSeek")
        self.assertEqual(persisted[0]["model"], "deepseek-chat")
        self.assertTrue(persisted[0]["active"])

    def test_bridge_turn_with_approval_and_cli_compatible_session(self):
        tool_delta = SimpleNamespace(
            index=0,
            id="call_write",
            function=SimpleNamespace(
                name="write",
                arguments='{"path": "out.txt", "content": "hi\\n"}',
            ),
        )
        first = [
            chunk(delta(tool_calls=[tool_delta]), finish="tool_calls"),
            chunk(usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5)),
        ]
        second = [
            chunk(delta("do")),
            chunk(delta("ne"), finish="stop"),
            chunk(usage=SimpleNamespace(prompt_tokens=12, completion_tokens=2)),
        ]
        client = FakeClient([first, second])
        bridge = self.make_bridge(client=client)
        subscriber, _ = bridge.subscribe_with_snapshot()

        events: list[tuple[str, dict]] = []

        def pump_until(predicate, timeout=5.0):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if predicate():
                    return True
                try:
                    item = subscriber.get(timeout=0.05)
                except queue.Empty:
                    continue
                if item is None:
                    break
                events.append((item["event"], item["data"]))
            return predicate()

        with mock.patch("ela.agent.create_client", return_value=client):
            started = bridge.send_message("write a file")
        self.assertTrue(started["ok"])
        self.assertTrue(
            pump_until(lambda: any(name == "approval.request" for name, _ in events)),
            f"no approval request in {events}",
        )
        request = next(data for name, data in events if name == "approval.request")
        self.assertEqual(request["tool"], "write")
        self.assertIn("out.txt", request["preview"][0])
        self.assertTrue(bridge.respond_approval(request["id"], True)["ok"])
        self.assertTrue(pump_until(lambda: not bridge.busy, timeout=5.0))

        self.assertEqual((self.cwd / "out.txt").read_text(encoding="utf-8"), "hi\n")
        snapshot = bridge.snapshot()
        kinds = [block["type"] for block in snapshot["blocks"]]
        self.assertEqual(kinds[0], "user")
        self.assertIn("tool", kinds)
        self.assertIn("assistant", kinds)
        self.assertIn("turn_status", kinds)
        tool_block = next(b for b in snapshot["blocks"] if b["type"] == "tool")
        self.assertTrue(tool_block["ok"])
        status = next(b for b in snapshot["blocks"] if b["type"] == "turn_status")
        self.assertTrue(status["ok"])
        self.assertEqual(status["usage"], {"prompt": 22, "completion": 7})
        self.assertEqual(snapshot["session"]["id"], bridge.session.id)

        # The desktop turn appended to the same JSONL the CLI resumes.
        loaded = Session(self.cwd, model="fake-model", session_id=bridge.session.id).load()
        roles = [m["role"] for m in loaded]
        self.assertEqual(roles, ["user", "assistant", "tool", "assistant"])
        self.assertEqual(loaded[0]["content"], "write a file")

    def test_bridge_turn_denied_tool_does_not_write(self):
        tool_delta = SimpleNamespace(
            index=0,
            id="call_denied",
            function=SimpleNamespace(
                name="write",
                arguments='{"path": "blocked.txt", "content": "no"}',
            ),
        )
        first = [
            chunk(delta(tool_calls=[tool_delta]), finish="tool_calls"),
            chunk(usage=SimpleNamespace(prompt_tokens=4, completion_tokens=2)),
        ]
        second = [chunk(delta("denied"), finish="stop")]
        client = FakeClient([first, second])
        bridge = self.make_bridge(client=client)
        subscriber, _ = bridge.subscribe_with_snapshot()
        events: list[tuple[str, dict]] = []

        def pump_until(predicate, timeout=5.0):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if predicate():
                    return True
                try:
                    item = subscriber.get(timeout=0.05)
                except queue.Empty:
                    continue
                if item is None:
                    break
                events.append((item["event"], item["data"]))
            return predicate()

        with mock.patch("ela.agent.create_client", return_value=client):
            self.assertTrue(bridge.send_message("write blocked")["ok"])
        self.assertTrue(pump_until(lambda: any(n == "approval.request" for n, _ in events)))
        request = next(data for name, data in events if name == "approval.request")
        self.assertTrue(bridge.respond_approval(request["id"], False)["ok"])
        self.assertTrue(pump_until(lambda: not bridge.busy))
        self.assertFalse((self.cwd / "blocked.txt").exists())
        tool_block = next(b for b in bridge.snapshot()["blocks"] if b["type"] == "tool")
        self.assertFalse(tool_block["ok"])
        self.assertIn("denied", tool_block["result"])

    def test_shell_escape_injects_context_and_double_bang_does_not(self):
        bridge = self.make_bridge()
        with mock.patch("ela.desktop.bridge.execute_tool", return_value="hello") as tool:
            self.assertTrue(bridge.send_message("!echo hello")["ok"])
            deadline = time.monotonic() + 5
            while bridge.busy and time.monotonic() < deadline:
                time.sleep(0.02)
        tool.assert_called_once()
        self.assertFalse(bridge.busy)
        blocks = bridge.snapshot()["blocks"]
        terminal = next(b for b in blocks if b["type"] == "terminal")
        self.assertEqual(terminal["command"], "echo hello")
        self.assertEqual(terminal["output"], "hello")
        self.assertTrue(terminal["ok"])
        session_id = bridge.session.id
        loaded = Session(self.cwd, model="fake-model", session_id=session_id).load()
        self.assertTrue(loaded[0]["content"].startswith("[terminal] $ echo hello"))

        self.assertTrue(bridge.new_session()["ok"])
        with mock.patch("ela.desktop.bridge.execute_tool", return_value="quiet"):
            self.assertTrue(bridge.send_message("!!echo quiet")["ok"])
            deadline = time.monotonic() + 5
            while bridge.busy and time.monotonic() < deadline:
                time.sleep(0.02)
        self.assertIsNone(bridge.session)
        self.assertIsNone(bridge.agent)
        self.assertEqual(len(list(self.sessions.glob("*.jsonl"))), 1)
        snapshot = bridge.snapshot()
        self.assertEqual(snapshot["blocks"][0]["output"], "quiet")

    def test_archive_restore_batch_delete_and_active_reset(self):
        first = Session(self.cwd, model="m-a")
        first.append({"role": "user", "content": "first session"})
        second = Session(self.cwd, model="m-b")
        second.append({"role": "user", "content": "second session"})
        bridge = self.make_bridge()

        self.assertTrue(bridge.archive_session(first.id)["ok"])
        self.assertEqual(
            [s["id"] for s in bridge.get_sessions()["projects"][0]["sessions"]],
            [second.id],
        )
        archived = bridge.list_archive()["items"]
        self.assertEqual([item["id"] for item in archived], [first.id])
        self.assertIn("first session", archived[0]["title"])
        self.assertEqual(
            [info.id for info in ela_session.list_sessions(self.cwd)],
            [second.id],
        )

        self.assertTrue(bridge.restore_session(first.id)["ok"])
        self.assertEqual(bridge.list_archive()["items"], [])
        self.assertEqual(
            {s["id"] for s in bridge.get_sessions()["projects"][0]["sessions"]},
            {first.id, second.id},
        )

        self.assertTrue(bridge.archive_session(first.id)["ok"])
        self.assertTrue(bridge.archive_session(second.id)["ok"])
        batch = bridge.delete_archived([first.id, second.id])
        self.assertTrue(batch["ok"])
        self.assertEqual(batch["deleted"], 2)
        self.assertEqual(bridge.list_archive()["items"], [])
        self.assertEqual(bridge.get_sessions()["projects"][0]["sessions"], [])

        # Archiving the currently open session detaches the desktop transcript.
        third = Session(self.cwd, model="m-c")
        third.append({"role": "user", "content": "active session"})
        self.assertTrue(bridge.open_session(third.id)["ok"])
        self.assertEqual(bridge.snapshot()["session"]["id"], third.id)
        self.assertTrue(bridge.archive_session(third.id)["ok"])
        snapshot = bridge.snapshot()
        self.assertIsNone(snapshot["session"])
        self.assertEqual(snapshot["blocks"], [])
        self.assertEqual([item["id"] for item in bridge.list_archive()["items"]], [third.id])
        self.assertTrue(bridge.restore_session(third.id)["ok"])

        # Deleting a history record removes its JSONL file.
        fourth = Session(self.cwd, model="m-d")
        fourth.append({"role": "user", "content": "delete me"})
        self.assertTrue(bridge.delete_session(fourth.id)["ok"])
        self.assertEqual(
            [s["id"] for s in bridge.get_sessions()["projects"][0]["sessions"]],
            [third.id],
        )
        self.assertFalse((self.sessions / f"{fourth.id}.jsonl").exists())

        bridge.busy = True
        self.assertFalse(bridge.archive_session(third.id)["ok"])
        self.assertFalse(bridge.delete_session(third.id)["ok"])
        bridge.busy = False
        self.assertFalse(bridge.delete_archived([])["ok"])

    def test_context_breakdown_and_compact_flag(self):
        bridge = self.make_bridge()
        empty = bridge.context_breakdown()
        self.assertTrue(empty["ok"])
        self.assertEqual(empty["items"], [])
        self.assertFalse(empty["can_compact"])

        agent = bridge.ensure_agent()
        self.assertFalse(bridge.context_breakdown()["can_compact"])
        user = {"role": "user", "content": "hello " * 30}
        reply = {"role": "assistant", "content": "world " * 20}
        agent.messages.extend([user, reply])
        agent.session.append(user)
        agent.session.append(reply)
        breakdown = bridge.context_breakdown()
        self.assertTrue(breakdown["ok"])
        self.assertGreater(breakdown["tokens"], 0)
        self.assertEqual(breakdown["percent"], agent.context_percent)
        self.assertEqual(breakdown["window"], 128000)
        ids = [item["id"] for item in breakdown["items"]]
        self.assertEqual(ids[:4], ["system", "tools", "user", "assistant"])
        self.assertEqual(
            sum(item["tokens"] for item in breakdown["items"]),
            breakdown["tokens"],
        )
        self.assertTrue(breakdown["can_compact"])
        bridge.busy = True
        self.assertFalse(bridge.context_breakdown()["can_compact"])
        bridge.busy = False

    def test_context_metrics_speed_and_cache_hit(self):
        from ela.agent import Usage

        bridge = self.make_bridge()
        empty = bridge.context_breakdown()
        self.assertIsNone(empty["metrics"]["output_speed"])
        self.assertIsNone(empty["metrics"]["cache_hit_rate"])

        agent = bridge.ensure_agent()
        agent.total_usage = Usage(
            prompt_tokens=200, completion_tokens=60, cached_prompt_tokens=150
        )
        agent.generation_seconds = 2.0
        metrics = bridge.context_breakdown()["metrics"]
        self.assertEqual(metrics["output_speed"], 30.0)
        self.assertEqual(metrics["cache_hit_rate"], 75.0)
        self.assertEqual(metrics["cached_tokens"], 150)
        self.assertEqual(metrics["completion_tokens"], 60)

        agent.total_usage = Usage(prompt_tokens=100, completion_tokens=0)
        agent.generation_seconds = 0.0
        metrics = bridge.context_breakdown()["metrics"]
        self.assertIsNone(metrics["output_speed"])
        self.assertEqual(metrics["cache_hit_rate"], 0.0)

    def test_cached_tokens_extraction_and_turn_tracking(self):
        from ela.agent import _cached_tokens

        self.assertEqual(
            _cached_tokens(
                SimpleNamespace(prompt_tokens_details=SimpleNamespace(cached_tokens=64))
            ),
            64,
        )
        self.assertEqual(_cached_tokens(SimpleNamespace(prompt_cache_hit_tokens=32)), 32)
        self.assertEqual(_cached_tokens({"cache_read_input_tokens": 12}), 12)
        self.assertEqual(
            _cached_tokens({"prompt_tokens_details": {"cached_tokens": 9}}), 9
        )
        self.assertEqual(_cached_tokens(SimpleNamespace()), 0)
        self.assertEqual(_cached_tokens(None), 0)

        usage = SimpleNamespace(
            prompt_tokens=20,
            completion_tokens=6,
            prompt_tokens_details=SimpleNamespace(cached_tokens=14),
        )
        client = FakeClient(
            [[chunk(delta("ok"), finish="stop", usage=usage)]]
        )
        agent = Agent(
            Config(model="m", permission="ask"),
            self.cwd,
            NullUI(),
            Session(self.cwd, model="m"),
            client=client,
        )
        agent.run("hi")
        self.assertEqual(agent.total_usage.cached_prompt_tokens, 14)
        self.assertEqual(agent.total_usage.completion_tokens, 6)
        self.assertGreater(agent.generation_seconds, 0)

    def test_artifacts_preview_and_terminal(self):
        bridge = self.make_bridge()
        (self.cwd / "src").mkdir()
        (self.cwd / "src" / "app.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
        bridge.blocks = [
            {"type": "tool", "id": "t1", "name": "write", "summary": "src/app.py", "status": "done", "ok": True, "result": "Wrote"},
            {"type": "tool", "id": "t2", "name": "edit", "summary": "src/app.py", "status": "done", "ok": True, "result": "Edited"},
            {"type": "tool", "id": "t3", "name": "write", "summary": "notes.txt", "status": "done", "ok": False, "result": "denied"},
            {"type": "tool", "id": "t4", "name": "read", "summary": "src/app.py", "status": "done", "ok": True, "result": "..."},
        ]
        listing = bridge.list_artifacts()
        self.assertEqual([item["path"] for item in listing["files"]], ["src/app.py"])
        artifact = listing["files"][0]
        self.assertEqual(artifact["action"], "edit")
        self.assertTrue(artifact["exists"])
        self.assertEqual(artifact["lines"], 2)
        self.assertEqual(listing["workspace"], "project")

        preview = bridge.read_file("src/app.py")
        self.assertTrue(preview["ok"])
        self.assertIn("x = 1", preview["content"])
        self.assertEqual(preview["lines"], 2)
        self.assertFalse(preview["truncated"])
        self.assertFalse(bridge.read_file("../outside.txt")["ok"])
        self.assertFalse(bridge.read_file("missing.txt")["ok"])
        (self.cwd / "bin.dat").write_bytes(b"\x00\x01\x02")
        self.assertFalse(bridge.read_file("bin.dat")["ok"])

        with mock.patch("ela.desktop.bridge.execute_tool", return_value="hi\nexit 0") as tool:
            ran = bridge.run_terminal("echo hi")
        self.assertTrue(ran["ok"])
        self.assertTrue(ran["exit_ok"])
        self.assertEqual(ran["output"], "hi\nexit 0")
        self.assertEqual(ran["cwd"], str(self.cwd.resolve()))
        self.assertEqual(tool.call_args[0][0], "pwsh")
        self.assertEqual(tool.call_args[0][1], {"command": "echo hi"})
        with mock.patch("ela.desktop.bridge.execute_tool", return_value="boom\nexit 1"):
            failed = bridge.run_terminal("false")
        self.assertTrue(failed["ok"])
        self.assertFalse(failed["exit_ok"])
        self.assertTrue(bridge.cancel_terminal()["ok"])
        self.assertFalse(bridge.run_terminal("   ")["ok"])

    def test_desktop_ui_approval_and_askuser_resolution(self):
        bridge = self.make_bridge()
        ui = DesktopUI(bridge)
        subscriber, _ = bridge.subscribe_with_snapshot()
        results = {}

        def approve_thread():
            results["allow"] = ui.approve("pwsh", "echo hi", "PS> echo hi")

        thread = threading.Thread(target=approve_thread)
        thread.start()
        item = subscriber.get(timeout=3)
        while item and item["event"] != "approval.request":
            item = subscriber.get(timeout=3)
        self.assertIsNotNone(item)
        request_id = item["data"]["id"]
        self.assertTrue(ui.resolve_approval(request_id, True))
        thread.join(timeout=3)
        self.assertTrue(results["allow"])

        def ask_thread():
            results["answer"] = ui.ask_user("pick one", ["a", "b"])

        thread = threading.Thread(target=ask_thread)
        thread.start()
        item = subscriber.get(timeout=3)
        while item and item["event"] != "askuser.request":
            item = subscriber.get(timeout=3)
        self.assertIsNotNone(item)
        self.assertTrue(ui.resolve_askuser(item["data"]["id"], "b"))
        thread.join(timeout=3)
        self.assertEqual(results["answer"], "b")


class ServerTests(TempHomeMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        client = FakeClient([])
        with mock.patch("ela.agent.create_client", return_value=client):
            self.bridge = DesktopBridge(
                self.cwd,
                config=Config(model="fake-model", permission="ask", api_key="k"),
            )
        self.server = start_server(self.bridge, port=0)
        self.base = self.server.url.split("/?token=")[0]
        self.token = self.server.token

    def tearDown(self):
        stop_server(self.server)
        super().tearDown()

    def get(self, path, token=True):
        headers = {"X-ELA-Token": self.token} if token else {}
        req = urllib.request.Request(self.base + path, headers=headers)
        return urllib.request.urlopen(req)

    def post(self, path, body):
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"X-ELA-Token": self.token, "Content-Type": "application/json"},
            method="POST",
        )
        return json.loads(urllib.request.urlopen(req).read().decode())

    def test_static_assets_and_api_auth(self):
        html = self.get("/", token=False).read().decode("utf-8")
        self.assertIn("ela desktop", html)
        script = self.get("/static/app.js", token=False).read().decode("utf-8")
        self.assertIn("connectEvents", script)
        for name in ("index.html", "app.js", "styles.css", "tokens.css", "components.css", "markdown.js", "ui-kit.js", "overlays.js"):
            self.assertTrue((WEB_DIR / name).is_file(), name)
        try:
            self.get("/api/state", token=False)
            self.fail("unauthenticated API request succeeded")
        except urllib.error.HTTPError as exc:
            try:
                self.assertEqual(exc.code, 401)
            finally:
                exc.close()

    def test_state_preset_and_slash_via_http(self):
        state = json.loads(self.get("/api/state").read().decode())
        self.assertEqual(state["preset"], "std")
        self.assertEqual(state["model"], "fake-model")
        result = self.post("/api/preset", {"preset": "smp"})
        self.assertTrue(result["ok"])
        state = json.loads(self.get("/api/state").read().decode())
        self.assertEqual(state["preset"], "smp")
        self.assertTrue(state["permission"]["locked"])
        result = self.post("/api/send", {"text": "/help"})
        self.assertTrue(result["ok"])
        state = json.loads(self.get("/api/state").read().decode())
        self.assertTrue(any(b["type"] == "notice" for b in state["blocks"]))
        stats = json.loads(self.get("/api/stats?range=7d").read().decode())
        self.assertIn("sessions", stats)
        self.assertEqual(self.post("/api/send", {"text": "   "})["ok"], False)
        with mock.patch(
            "ela.cli.fetch_model_catalog",
            return_value=[
                {"id": "m-one", "context_window": 32000},
                {"id": "m-two", "context_window": None},
            ],
        ):
            models = json.loads(self.get("/api/models").read().decode())
        self.assertTrue(models["ok"])
        self.assertEqual(models["models"], ["m-one", "m-two"])
        self.assertEqual(models["context_windows"], {"m-one": 32000})

    def test_archive_delete_http_endpoints(self):
        record = Session(self.cwd, model="m-http")
        record.append({"role": "user", "content": "archive me via http"})
        result = self.post("/api/archive", {"id": record.id})
        self.assertTrue(result["ok"])
        archive = json.loads(self.get("/api/archive").read().decode())
        self.assertEqual([item["id"] for item in archive["items"]], [record.id])
        self.assertTrue(self.post("/api/restore", {"id": record.id})["ok"])
        self.assertEqual(json.loads(self.get("/api/archive").read().decode())["items"], [])
        self.assertTrue(self.post("/api/archive", {"id": record.id})["ok"])
        batch = self.post("/api/archive/delete", {"ids": [record.id]})
        self.assertTrue(batch["ok"])
        self.assertEqual(batch["deleted"], 1)
        other = Session(self.cwd, model="m-http")
        other.append({"role": "user", "content": "delete via http"})
        self.assertTrue(self.post("/api/delete", {"id": other.id})["ok"])
        self.assertFalse((self.sessions / f"{other.id}.jsonl").exists())

    def test_context_breakdown_http_endpoint(self):
        data = json.loads(self.get("/api/context").read().decode())
        self.assertTrue(data["ok"])
        self.assertEqual(data["window"], 128000)
        self.assertEqual(data["items"], [])
        self.assertFalse(data["can_compact"])
        agent = self.bridge.ensure_agent()
        data = json.loads(self.get("/api/context").read().decode())
        self.assertEqual(data["items"][0]["id"], "system")
        self.assertFalse(data["can_compact"])
        agent.messages.append({"role": "user", "content": "hi"})
        agent.messages.append({"role": "assistant", "content": "hello"})
        data = json.loads(self.get("/api/context").read().decode())
        self.assertTrue(data["can_compact"])
        self.assertIn("user", [item["id"] for item in data["items"]])

    def test_saved_login_http_endpoints(self):
        with mock.patch(
            "ela.cli.fetch_model_catalog",
            return_value=[
                {"id": "m-one", "context_window": None},
                {"id": "m-two", "context_window": None},
            ],
        ):
            login = self.post(
                "/api/login",
                {"base_url": "http://127.0.0.1:1234/v1", "api_key": "local-key"},
            )
        self.assertTrue(login["ok"])
        self.assertEqual(len(login["logins"]), 1)
        payload = self.get("/api/logins").read().decode()
        self.assertNotIn("local-key", payload)
        logins = json.loads(payload)
        self.assertTrue(logins["ok"])
        self.assertEqual(len(logins["logins"]), 1)
        record = logins["logins"][0]
        self.assertTrue(record["active"])
        self.assertEqual(record["base_url"], "http://127.0.0.1:1234/v1")
        self.assertTrue(self.post("/api/model", {"model": "m-two"})["ok"])
        logins = json.loads(self.get("/api/logins").read().decode())
        self.assertEqual(logins["logins"][0]["model"], "m-two")
        used = self.post("/api/logins/use", {"id": record["id"]})
        self.assertTrue(used["ok"])
        self.assertEqual(used["model"], "m-two")
        saved = self.post("/api/logins/save_current", {})
        self.assertTrue(saved["ok"])
        self.assertEqual(len(saved["logins"]), 1)
        deleted = self.post("/api/logins/delete", {"id": record["id"]})
        self.assertTrue(deleted["ok"])
        self.assertEqual(deleted["logins"], [])
        self.assertFalse(self.post("/api/logins/delete", {"id": record["id"]})["ok"])

    def test_settings_http_persist_by_default(self):
        self.assertTrue(self.post("/api/cot", {"enabled": False})["ok"])
        self.assertTrue(self.post("/api/model", {"model": "m-persist"})["ok"])
        self.assertTrue(
            self.post(
                "/api/preferences",
                {"theme": "dark", "palette": "rose", "name": "A", "avatar": "🐱"},
            )["ok"]
        )
        self.assertTrue(self.post("/api/effort", {"effort": "high"})["ok"])
        self.assertTrue(self.post("/api/permission", {"mode": "auto"})["ok"])
        disk = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertFalse(disk["show_reasoning"])
        self.assertEqual(disk["model"], "m-persist")
        self.assertEqual(disk["theme"], "dark")
        self.assertEqual(disk["palette"], "rose")
        self.assertEqual(disk["display_name"], "A")
        self.assertEqual(disk["avatar"], "🐱")
        self.assertEqual(disk["effort"], "high")
        self.assertEqual(disk["permission"], "full")

    def test_files_preview_and_terminal_http_endpoints(self):
        (self.cwd / "hello.txt").write_text("hello\nworld\n", encoding="utf-8")
        self.bridge.blocks = [
            {"type": "tool", "id": "t1", "name": "write", "summary": "hello.txt", "status": "done", "ok": True, "result": "Wrote"},
        ]
        files = json.loads(self.get("/api/files").read().decode())
        self.assertEqual([item["path"] for item in files["files"]], ["hello.txt"])
        preview = json.loads(self.get("/api/file?path=hello.txt").read().decode())
        self.assertTrue(preview["ok"])
        self.assertIn("world", preview["content"])
        denied = json.loads(self.get("/api/file?path=../escape.txt").read().decode())
        self.assertFalse(denied["ok"])
        with mock.patch("ela.desktop.bridge.execute_tool", return_value="ok\nexit 0"):
            ran = self.post("/api/terminal", {"command": "echo ok"})
        self.assertTrue(ran["ok"])
        self.assertEqual(ran["output"], "ok\nexit 0")
        self.assertTrue(self.post("/api/terminal/cancel", {})["ok"])

    def test_sse_sends_state_snapshot(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        try:
            connection.request("GET", f"/api/events?token={self.token}")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn("text/event-stream", response.getheader("Content-Type") or "")
            buffer = b""
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                buffer += response.read1(2048)
                if b"event: state" in buffer and b'"preset": "std"' in buffer:
                    break
            self.assertIn(b"event: state", buffer)
            self.assertIn(b'"preset": "std"', buffer)
        finally:
            connection.close()


class LaunchTests(TempHomeMixin, unittest.TestCase):
    def test_desktop_parser(self):
        args = launch.build_parser().parse_args(["--no-window", "-smp", "--cwd", "x"])
        self.assertTrue(args.no_window)
        self.assertEqual(args.preset, "smp")
        self.assertEqual(args.cwd, "x")
        args = launch.build_parser().parse_args(["-chat"])
        self.assertEqual(args.preset, "chat")
        self.assertFalse(args.continue_)

    def test_cli_intercepts_desktop_subcommand(self):
        with mock.patch("ela.desktop.launch.main", return_value=7) as desktop_main:
            code = ela_cli.main(["desktop", "--no-window"])
        self.assertEqual(code, 7)
        desktop_main.assert_called_once_with(["--no-window"])

    def test_reexec_skipped_when_pyloid_present_or_no_window(self):
        with mock.patch.object(launch.importlib.util, "find_spec", return_value=object()):
            self.assertIsNone(launch._reexec_if_needed(["--no-window"]))
        with mock.patch.object(launch.importlib.util, "find_spec", return_value=None):
            self.assertIsNone(launch._reexec_if_needed(["--no-window"]))


if __name__ == "__main__":
    unittest.main()
