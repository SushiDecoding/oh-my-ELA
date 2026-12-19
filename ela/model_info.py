"""Model metadata helpers: context window extraction and best-effort inference."""

from __future__ import annotations

from typing import Any

CONTEXT_FIELDS = (
    "context_window",
    "context_length",
    "max_context_length",
    "max_context_tokens",
    "max_model_len",
    "max_input_tokens",
    "input_token_limit",
    "n_ctx",
)

NESTED_CONTAINERS = ("top_provider", "provider", "architecture", "meta", "limits")


def _field(obj: Any, name: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _positive_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _scan(obj: Any) -> int | None:
    for field in CONTEXT_FIELDS:
        value = _positive_int(_field(obj, field))
        if value:
            return value
    for container in NESTED_CONTAINERS:
        nested = _field(obj, container)
        if nested is None:
            continue
        for field in CONTEXT_FIELDS:
            value = _positive_int(_field(nested, field))
            if value:
                return value
    return None


def extract_context_window(model: Any) -> int | None:
    """Read the context window from an OpenAI-compatible model object."""
    value = _scan(model)
    if value:
        return value
    dump = getattr(model, "model_dump", None)
    if callable(dump):
        try:
            data = dump()
        except Exception:
            data = None
        if isinstance(data, dict) and data is not model:
            return _scan(data)
    return None


def infer_context_window(model_id: str) -> int | None:
    """Best-effort lookup for providers whose /models omits context length."""
    text = str(model_id or "").strip().lower()
    if not text:
        return None
    if "gpt-4.1" in text or "gpt4.1" in text:
        return 1_047_576
    if "gpt-5" in text:
        return 400_000
    if any(token in text for token in ("o1", "o3", "o4")):
        # Match o1/o3/o4 families without catching unrelated substrings.
        if any(
            text == name or text.startswith(name + "-") or text.endswith("/" + name)
            or ("/" + name + "-") in text
            for name in ("o1", "o3", "o4")
        ):
            return 200_000
    if "gpt-4o" in text or "gpt-4-turbo" in text or "gpt-4" in text:
        return 128_000
    if "gpt-3.5" in text:
        return 16_385
    if "claude" in text:
        return 200_000
    if "gemini" in text:
        if any(part in text for part in ("1.5", "2.0", "2.5", "gemini-2")):
            return 1_048_576
        return 128_000
    if "deepseek" in text:
        return 128_000
    if "qwen" in text:
        if "long" in text:
            return 1_000_000
        if any(part in text for part in ("qwen3", "qwen2.5", "qwen-max", "qwen-plus")):
            return 131_072
        return None
    if "glm-4" in text or "glm-5" in text:
        return 128_000
    if "mistral-large" in text or "mistral-medium" in text or "codestral" in text:
        return 128_000
    if "moonshot-v1-128k" in text or "kimi-k2" in text:
        return 128_000
    if "llama-3.1" in text or "llama-3.2" in text or "llama-3.3" in text:
        return 128_000
    return None
