from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ela.cli import (
    build_parser,
    handle_command,
    inline_login,
    restore_session_model,
    select_permission,
    select_preset,
)
from ela.config import Config, has_credentials


class FakeAgent:
    explicit_model = False

    def __init__(self, model: str = "old-model"):
        self.config = SimpleNamespace(model=model)
        self.models: list[str] = []

    def set_model(self, model: str) -> None:
        self.config.model = model
        self.models.append(model)


class FakeSession:
    def __init__(self, model: str):
        self.model = model


class FakeUI:
    def __init__(self):
        self.messages: list[str] = []
        self.errors: list[str] = []
        self.answers: list[str] = []

    def info(self, message: str) -> None:
        self.messages.append(message)

    def warn(self, message: str) -> None:
        self.messages.append(message)

    def error(self, message: str) -> None:
        self.errors.append(message)

    def ask(self, prompt: str = "") -> str:
        return self.answers.pop(0) if self.answers else ""

    def request_start(self, label: str = "thinking") -> None:
        pass

    def request_finish(self) -> None:
        pass


class RestoreSessionModelTests(unittest.TestCase):
    def test_restores_the_session_model(self):
        agent = FakeAgent("launch-model")
        ui = FakeUI()
        restore_session_model(agent, FakeSession("saved-model"), ui)
        self.assertEqual(agent.config.model, "saved-model")
        self.assertEqual(agent.models, ["saved-model"])
        self.assertIn("saved-model", ui.messages[0])

    def test_explicit_model_wins(self):
        agent = FakeAgent("cli-model")
        agent.explicit_model = True
        restore_session_model(agent, FakeSession("saved-model"), FakeUI())
        self.assertEqual(agent.config.model, "cli-model")
        self.assertEqual(agent.models, [])

    def test_same_model_is_a_noop(self):
        agent = FakeAgent("same")
        ui = FakeUI()
        restore_session_model(agent, FakeSession("same"), ui)
        self.assertEqual(agent.models, [])
        self.assertEqual(ui.messages, [])


class CotCommandTests(unittest.TestCase):
    def setUp(self):
        self.ui = FakeUI()
        self.ui.show_reasoning = True
        self.config = Config()
        self.agent = FakeAgent()

    def run_command(self, line: str) -> None:
        handle_command(line, self.agent, self.ui, self.config, Path.cwd())

    def test_bare_command_toggles(self):
        self.run_command("/cot")
        self.assertFalse(self.ui.show_reasoning)
        self.assertFalse(self.config.show_reasoning)
        self.run_command("/cot")
        self.assertTrue(self.ui.show_reasoning)

    def test_explicit_values(self):
        self.run_command("/cot off")
        self.assertFalse(self.ui.show_reasoning)
        self.run_command("/cot on")
        self.assertTrue(self.ui.show_reasoning)
        self.assertTrue(self.config.show_reasoning)


class CredentialTests(unittest.TestCase):
    def test_cloud_endpoint_without_key_is_not_logged_in(self):
        self.assertFalse(
            has_credentials(Config(base_url="https://api.deepseek.com/v1"))
        )

    def test_local_endpoint_without_key_is_logged_in(self):
        self.assertTrue(
            has_credentials(Config(base_url="http://127.0.0.1:1234/v1"))
        )

    def test_api_key_alone_is_enough(self):
        self.assertTrue(has_credentials(Config(api_key="test-key")))


class MaxStepCommandTests(unittest.TestCase):
    def setUp(self):
        self.config = Config()
        self.agent = SimpleNamespace(config=self.config)
        self.ui = FakeUI()

    def run_command(self, line: str):
        with mock.patch("ela.cli.save_config") as save:
            result = handle_command(
                line, self.agent, self.ui, self.config, Path.cwd()
            )
        return result, save

    def test_default_is_unlimited(self):
        self.assertEqual(self.config.max_steps, 0)
        _, save = self.run_command("/maxstep")
        self.assertIn("unlimited", " ".join(self.ui.messages))
        save.assert_not_called()

    def test_set_limit_and_persist(self):
        _, save = self.run_command("/maxstep 60")
        self.assertEqual(self.config.max_steps, 60)
        save.assert_called_once()
        self.assertIn("60", self.ui.messages[-1])

    def test_off_clears_the_limit(self):
        self.config.max_steps = 60
        self.run_command("/maxstep off")
        self.assertEqual(self.config.max_steps, 0)
        self.assertIn("unlimited", self.ui.messages[-1])

    def test_invalid_value_is_rejected(self):
        self.run_command("/maxstep -2")
        self.assertEqual(self.config.max_steps, 0)
        self.assertIn("positive", self.ui.messages[-1])


class PresetTests(unittest.TestCase):
    def test_flags_parse(self):
        parser = build_parser()
        self.assertEqual(parser.parse_args(["-std"]).preset, "std")
        self.assertEqual(parser.parse_args(["-smp"]).preset, "smp")
        self.assertIsNone(parser.parse_args([]).preset)
        self.assertTrue(parser.parse_args(["-chat"]).chat)
        self.assertFalse(parser.parse_args([]).chat)
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            parser.parse_args(["-std", "-smp"])
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            parser.parse_args(["-std", "-chat"])

    def test_explicit_preset_is_persisted(self):
        config = Config(model="from-env", api_key="secret")
        args = SimpleNamespace(preset="smp")
        raw = Config(model="from-disk")
        with mock.patch("ela.cli.load_config", return_value=raw), mock.patch(
            "ela.cli.save_config"
        ) as save:
            self.assertEqual(select_preset(args, config), "smp")
        self.assertEqual(config.preset, "smp")
        save.assert_called_once()
        saved = save.call_args.args[0]
        self.assertEqual(saved.preset, "smp")
        self.assertEqual(saved.model, "from-disk")
        self.assertIsNone(saved.api_key)

    def test_last_preset_is_reused(self):
        config = Config(preset="smp")
        args = SimpleNamespace(preset=None)
        with mock.patch("ela.cli.load_config") as load, mock.patch(
            "ela.cli.save_config"
        ) as save:
            self.assertEqual(select_preset(args, config), "smp")
        load.assert_not_called()
        save.assert_not_called()

    def test_invalid_preset_falls_back_to_std(self):
        config = Config(preset="weird")
        args = SimpleNamespace(preset=None)
        self.assertEqual(select_preset(args, config), "std")

    def test_permission_precedence(self):
        config = Config(permission="ask")
        args = SimpleNamespace(permission="readonly", yes=False)
        self.assertEqual(select_permission(args, "std", config), "readonly")
        args = SimpleNamespace(permission=None, yes=True)
        self.assertEqual(select_permission(args, "std", config), "full")
        args = SimpleNamespace(permission=None, yes=False)
        self.assertEqual(select_permission(args, "std", config), "ask")

    def test_smp_and_chat_are_locked_to_full_access(self):
        config = Config(permission="ask")
        args = SimpleNamespace(permission="readonly", yes=False)
        for preset in ("smp", "chat"):
            with self.subTest(preset=preset):
                self.assertEqual(
                    select_permission(args, preset, config), "full"
                )
                with mock.patch.dict(os.environ, {"ELA_PERMISSION": "readonly"}):
                    self.assertEqual(
                        select_permission(args, preset, config), "full"
                    )


class MinimalCommandTests(unittest.TestCase):
    def setUp(self):
        self.ui = FakeUI()
        self.agent = FakeAgent()
        self.agent.preset = "smp"
        self.config = Config()

    def run_command(self, line: str) -> None:
        handle_command(line, self.agent, self.ui, self.config, Path.cwd())

    def test_goal_is_disabled(self):
        self.run_command("/goal do the thing")
        self.assertIn("unavailable", " ".join(self.ui.messages))

    def test_ultracode_is_disabled(self):
        self.run_command("/effort ultracode on")
        self.assertIn("unavailable", " ".join(self.ui.messages))

    def test_chat_mode_disables_goal_and_ultracode(self):
        self.agent.preset = "chat"
        self.run_command("/goal do the thing")
        self.run_command("/effort ultracode on")
        self.assertTrue(any("chat mode" in m for m in self.ui.messages))

    def test_chat_mode_permissions_are_locked(self):
        self.agent.preset = "chat"
        self.agent.permissions = SimpleNamespace(locked=True, label="Auto Mode")
        self.run_command("/permissions readonly")
        self.assertIn("not adjustable", " ".join(self.ui.messages))
        self.assertNotIn("Auto Mode", " ".join(self.ui.messages))

    def test_chat_and_smp_help_hide_permissions_command(self):
        for preset in ("smp", "chat"):
            with self.subTest(preset=preset):
                self.ui.messages.clear()
                self.agent.preset = preset
                self.run_command("/help")
                self.assertFalse(
                    any("/permissions" in m for m in self.ui.messages)
                )


class InlineLoginTests(unittest.TestCase):
    def test_cloud_provider_rejects_an_empty_key(self):
        ui = FakeUI()
        ui.answers = ["1"]  # OpenAI
        called = []
        with mock.patch("ela.cli.getpass.getpass", return_value=""):
            inline_login(
                FakeAgent(),
                ui,
                SimpleNamespace(),
                lambda url, key: called.append((url, key)) or ([], None),
            )
        self.assertEqual(called, [])
        self.assertTrue(ui.errors)
        self.assertIn("API key is required", ui.errors[0])


if __name__ == "__main__":
    unittest.main()
