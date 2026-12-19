"""Configuration, paths, and environment resolution."""

from __future__ import annotations

import ipaddress
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

ELA_HOME = Path(os.environ.get("ELA_HOME", Path.home() / ".ela")).expanduser()
CONFIG_PATH = ELA_HOME / "config.json"
SESSIONS_DIR = ELA_HOME / "sessions"
ARCHIVE_DIR = ELA_HOME / "archive"
HISTORY_PATH = ELA_HOME / "history"

PRESETS = ("std", "smp")


def normalize_preset(value: object) -> str:
    text = str(value or "").strip().lower()
    return text if text in PRESETS else "std"


class ConfigError(Exception):
    pass


@dataclass
class Config:
    model: str = "gpt-4.1-mini"
    base_url: str | None = None
    api_key: str | None = None
    preset: str = "std"  # "std" | "smp"
    temperature: float | None = None
    max_tokens: int | None = None
    context_window: int = 128_000
    max_steps: int = 0  # 0 = no limit
    stream_usage: bool = True
    verbose: bool = True
    show_reasoning: bool = True  # stream the model's chain of thought
    timeout: float = 300.0
    permission: str = "ask"
    max_retries: int = 3
    retry_base_delay: float = 1.0
    retry_max_delay: float = 20.0
    effort: str = "medium"
    ultracode: bool = False
    theme: str = ""  # desktop UI preferences (empty = unset)
    palette: str = ""
    display_name: str = ""
    avatar: str = ""
    logins: list[dict] = field(default_factory=list)  # saved model login records

    def retry_policy(self) -> RetryPolicy:
        """Map the retry fields onto a RetryPolicy (see .retry)."""
        from .retry import RetryPolicy

        return RetryPolicy(
            max_attempts=max(1, as_int(self.max_retries, 3)),
            base_delay=max(0.0, _as_float(self.retry_base_delay, 1.0)),
            max_delay=max(0.0, _as_float(self.retry_max_delay, 20.0)),
        )


def as_int(value: object, default: int) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _as_float(value: object, default: float) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def ensure_home() -> None:
    ELA_HOME.mkdir(parents=True, exist_ok=True)
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)


_STRING_FIELDS = {
    "model",
    "base_url",
    "api_key",
    "permission",
    "preset",
    "effort",
    "theme",
    "palette",
    "display_name",
    "avatar",
}
_INT_FIELDS = {"context_window", "max_steps", "max_retries", "max_tokens"}
_FLOAT_FIELDS = {"temperature", "timeout", "retry_base_delay", "retry_max_delay"}
_BOOL_FIELDS = {"stream_usage", "verbose", "show_reasoning", "ultracode"}


def _coerce_config_value(
    key: str, value: object, default: object
) -> tuple[object, bool]:
    """Return (value, ok). ok is False when a hand-edited value is unusable."""
    if value is None:
        return default, True
    if key in _INT_FIELDS:
        try:
            return int(value), True  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return default, False
    if key in _FLOAT_FIELDS:
        try:
            return float(value), True  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return default, False
    if key in _BOOL_FIELDS:
        if isinstance(value, str):
            return value.strip().lower() not in {"0", "false", "no", "off", ""}, True
        if isinstance(value, (bool, int)):
            return bool(value), True
        return default, False
    if key in _STRING_FIELDS:
        if isinstance(value, str):
            return value, True
        return default, False
    if key == "logins":
        if isinstance(value, list):
            return [dict(item) for item in value if isinstance(item, dict)], True
        return default, False
    return default, True


def load_config() -> Config:
    config = Config()
    if not CONFIG_PATH.is_file():
        return config
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ela: ignoring bad config {CONFIG_PATH}: {exc}", file=sys.stderr)
        return config
    if not isinstance(data, dict):
        return config
    defaults = Config()
    known = {field.name for field in fields(Config)}
    for key, value in data.items():
        if key not in known:
            continue
        coerced, ok = _coerce_config_value(key, value, getattr(defaults, key))
        if not ok:
            print(
                f"ela: ignoring invalid config value {key}={value!r} in {CONFIG_PATH}",
                file=sys.stderr,
            )
            continue
        setattr(config, key, coerced)
    config.preset = normalize_preset(config.preset)
    return config


def save_config(config: Config) -> None:
    ensure_home()
    data = {key: value for key, value in asdict(config).items() if value is not None}
    fd, temp = tempfile.mkstemp(dir=str(ELA_HOME), prefix=".config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(data, indent=2) + "\n")
        if os.name != "nt":
            # The file holds a plaintext API key; keep it owner-only.
            os.chmod(temp, 0o600)
        os.replace(temp, CONFIG_PATH)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def apply_environment(config: Config) -> Config:
    """Env vars win over the config file."""
    model = os.environ.get("ELA_MODEL")
    base_url = os.environ.get("ELA_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
    api_key = os.environ.get("ELA_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if model:
        config.model = model
    if base_url:
        config.base_url = base_url
    if api_key:
        config.api_key = api_key
    if os.environ.get("ELA_STREAM_USAGE", "").lower() in {"0", "false", "no"}:
        config.stream_usage = False
    cot = os.environ.get("ELA_COT", "").strip().lower()
    if cot:
        config.show_reasoning = cot not in {"0", "false", "no", "off"}
    permission = os.environ.get("ELA_PERMISSION")
    if permission:
        config.permission = permission
    preset = os.environ.get("ELA_PRESET")
    if preset:
        config.preset = normalize_preset(preset)
    retries = as_int(os.environ.get("ELA_MAX_RETRIES"), 0)
    if retries > 0:
        config.max_retries = retries
    base_delay = _as_float(os.environ.get("ELA_RETRY_BASE_DELAY"), -1.0)
    if base_delay >= 0:
        config.retry_base_delay = base_delay
    max_delay = _as_float(os.environ.get("ELA_RETRY_MAX_DELAY"), -1.0)
    if max_delay >= 0:
        config.retry_max_delay = max_delay
    return config


def _is_local(base_url: str | None) -> bool:
    """True only for loopback hosts; substring matching would accept
    https://notlocalhost.example.com as local."""
    if not base_url:
        return False
    value = base_url.strip()
    if "://" not in value:
        value = "//" + value
    try:
        host = urlsplit(value).hostname
    except ValueError:
        return False
    if not host:
        return False
    host = host.lower()
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def has_credentials(config: Config) -> bool:
    """True when the endpoint can authenticate without prompting."""
    return bool(config.api_key) or _is_local(config.base_url)


def require_api_key(config: Config) -> str:
    key = config.api_key
    if key:
        return key
    if _is_local(config.base_url):
        return "not-needed"
    raise ConfigError(
        "No API key. Set OPENAI_API_KEY (or ELA_API_KEY), or put api_key in "
        f"{CONFIG_PATH}.\nFor OpenAI-compatible endpoints, also set "
        "OPENAI_BASE_URL (or ELA_BASE_URL) and ELA_MODEL."
    )


def init_config() -> Path:
    ensure_home()
    if not CONFIG_PATH.exists():
        save_config(Config())
    return CONFIG_PATH


def display_path(path: Path) -> str:
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        return str(path)


def shorten_cwd(cwd: Path, limit: int = 42) -> str:
    text = display_path(cwd)
    if len(text) <= limit:
        return text
    parts = text.split("/")
    if len(parts) >= 3:
        text = ".../" + "/".join(parts[-2:])
    return text if len(text) <= limit else text[: limit - 1] + "…"
