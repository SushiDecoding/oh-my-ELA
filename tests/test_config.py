from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ela.config import Config, apply_environment, has_credentials, load_config


class LoadConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "config.json"
        self._patch = mock.patch("ela.config.CONFIG_PATH", self.path)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def write(self, data) -> None:
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_defaults_when_file_is_missing(self):
        self.assertEqual(load_config(), Config())

    def test_invalid_numbers_fall_back_to_defaults(self):
        self.write({"context_window": "abc", "max_steps": "abc"})
        with mock.patch("sys.stderr"):
            config = load_config()
        defaults = Config()
        self.assertEqual(config.context_window, defaults.context_window)
        self.assertEqual(config.max_steps, defaults.max_steps)

    def test_numeric_strings_are_coerced(self):
        self.write(
            {
                "context_window": "64000",
                "max_steps": "7",
                "timeout": "12.5",
                "stream_usage": "false",
                "verbose": "no",
            }
        )
        config = load_config()
        self.assertEqual(config.context_window, 64000)
        self.assertEqual(config.max_steps, 7)
        self.assertEqual(config.timeout, 12.5)
        self.assertFalse(config.stream_usage)
        self.assertFalse(config.verbose)

    def test_unknown_keys_and_bad_containers_are_ignored(self):
        self.write({"unknown": 1, "model": {"nested": True}})
        with mock.patch("sys.stderr"):
            config = load_config()
        self.assertEqual(config.model, Config().model)

    def test_valid_values_are_kept(self):
        self.write({"model": "deepseek-chat", "permission": "auto", "max_steps": 0})
        config = load_config()
        self.assertEqual(config.model, "deepseek-chat")
        self.assertEqual(config.permission, "auto")
        self.assertEqual(config.max_steps, 0)

    def test_reasoning_is_expanded_by_default(self):
        self.assertTrue(Config().show_reasoning)

    def test_verbose_is_on_by_default(self):
        self.assertTrue(Config().verbose)
        self.assertTrue(load_config().verbose)

    def test_show_reasoning_accepts_strings(self):
        self.write({"show_reasoning": "off"})
        self.assertFalse(load_config().show_reasoning)

    def test_preset_defaults_to_std(self):
        self.assertEqual(Config().preset, "std")
        self.assertEqual(load_config().preset, "std")

    def test_preset_is_loaded_and_normalized(self):
        self.write({"preset": "smp"})
        self.assertEqual(load_config().preset, "smp")
        self.write({"preset": "bogus"})
        self.assertEqual(load_config().preset, "std")

    def test_ela_preset_env_is_normalized(self):
        with mock.patch.dict(os.environ, {"ELA_PRESET": "SMP"}):
            self.assertEqual(apply_environment(Config()).preset, "smp")
        with mock.patch.dict(os.environ, {"ELA_PRESET": "nope"}):
            self.assertEqual(apply_environment(Config()).preset, "std")


class LocalEndpointTests(unittest.TestCase):
    def test_loopback_hosts_need_no_key(self):
        for url in (
            "http://127.0.0.1:1234/v1",
            "http://localhost:11434/v1",
            "http://[::1]:8080/v1",
        ):
            with self.subTest(url=url):
                self.assertTrue(has_credentials(Config(base_url=url)))

    def test_lookalike_hosts_are_not_local(self):
        for url in (
            "https://notlocalhost.example.com/v1",
            "https://localhost.evil.io/v1",
            "https://127.evil.com/v1",
            "https://api.deepseek.com/v1",
        ):
            with self.subTest(url=url):
                self.assertFalse(has_credentials(Config(base_url=url)))


if __name__ == "__main__":
    unittest.main()
