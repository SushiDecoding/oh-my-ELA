"""CLI session records for the desktop UI.

Reads the same ``~/.ela/sessions/*.jsonl`` files the terminal writes, grouped
by workspace for the sidebar, plus usage statistics for the home dashboard.
Nothing here mutates session files; opening a session goes through
``ela.session`` so new messages append to the same JSONL the CLI resumes.
"""

from __future__ import annotations

import os
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .. import config as ela_config
from .. import session as session_store
from ..session import (
    SessionInfo,
    list_all_sessions,
    load_session_info,
    read_messages,
)
from ..tokens import estimate_message_tokens

HEAT_DAYS = 140  # 20 weeks x 7 rows
INTERNAL_PREFIX = "[ela-internal]"


def project_name(cwd: str) -> str:
    text = str(cwd or "").strip()
    if not text:
        return "未归档"
    return Path(text).name or Path(text).drive or text


def _session_title(info: SessionInfo) -> str:
    snippet = " ".join((info.snippet or "").split())
    if not snippet:
        return "（无提示词）"
    return snippet if len(snippet) <= 48 else snippet[:47] + "…"


def session_payload(info: SessionInfo) -> dict[str, Any]:
    return {
        "id": info.id,
        "title": _session_title(info),
        "cwd": info.cwd,
        "project": project_name(info.cwd),
        "model": info.model,
        "created": info.created,
        "updated": info.updated or info.created,
        "messages": info.messages,
        "snippet": info.snippet,
    }


def list_projects(
    current_cwd: Path | None = None, limit: int = 300
) -> list[dict[str, Any]]:
    """Group CLI sessions by workspace; the active workspace is always present."""
    sessions = list_all_sessions(limit=limit)
    groups: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for info in sessions:
        key = os.path.normcase(str(info.cwd or ""))
        if key not in groups:
            groups[key] = {
                "cwd": info.cwd,
                "name": project_name(info.cwd),
                "active": False,
                "updated": info.updated or info.created,
                "sessions": [],
            }
            order.append(key)
        group = groups[key]
        group["sessions"].append(session_payload(info))
        stamp = info.updated or info.created
        if stamp > group["updated"]:
            group["updated"] = stamp

    if current_cwd is not None:
        current_key = os.path.normcase(str(current_cwd.resolve()))
        if current_key not in groups:
            groups[current_key] = {
                "cwd": str(current_cwd),
                "name": project_name(str(current_cwd)),
                "active": True,
                "updated": "",
                "sessions": [],
            }
            order.insert(0, current_key)
        for key, group in groups.items():
            group["active"] = key == current_key
        # Active workspace first, then the rest by latest activity.
        active = [groups[k] for k in order if k in groups and groups[k]["active"]]
        rest = [
            groups[k] for k in order if k in groups and not groups[k]["active"]
        ]
        rest.sort(key=lambda g: g["updated"] or "", reverse=True)
        return active + rest

    return sorted(
        groups.values(), key=lambda g: g["updated"] or "", reverse=True
    )


def search_sessions(query: str, limit: int = 40) -> list[dict[str, Any]]:
    """Search CLI sessions by title, model, workspace or message text."""
    needle = (query or "").strip().lower()
    if not needle:
        return []
    results: list[dict[str, Any]] = []
    for info in list_all_sessions(limit=500):
        if len(results) >= limit:
            break
        payload = session_payload(info)
        haystack = " ".join(
            [info.id, info.snippet, info.model, info.cwd, payload["title"]]
        ).lower()
        match = ""
        if needle in haystack:
            match = payload["title"]
        else:
            try:
                messages = read_messages(info.path)
            except OSError:
                messages = []
            for message in messages:
                if message.get("_ela_internal"):
                    continue
                content = message.get("content")
                if not isinstance(content, str):
                    continue
                if content.startswith(INTERNAL_PREFIX):
                    continue
                lowered = content.lower()
                index = lowered.find(needle)
                if index >= 0:
                    start = max(0, index - 28)
                    end = min(len(content), index + len(needle) + 44)
                    match = " ".join(content[start:end].split())
                    break
            if not match:
                continue
        payload["match"] = match or payload["title"]
        results.append(payload)
    return results


def _message_tokens(messages: list[dict[str, Any]]) -> tuple[int, int]:
    tokens = 0
    count = 0
    for message in messages:
        if message.get("role") == "system" or message.get("_ela_internal"):
            continue
        count += 1
        tokens += estimate_message_tokens(message)
    return tokens, count


def _parse_date(value: str) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return _try_date(text[:10])


def _try_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _parse_hour(value: str) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).hour
    except ValueError:
        return None


def _hour_label(hour: int) -> str:
    if hour < 6:
        prefix, shown = "凌晨", hour or 12
    elif hour < 12:
        prefix, shown = "上午", hour
    elif hour < 18:
        prefix, shown = "下午", hour - 12 or 12
    else:
        prefix, shown = "晚上", hour - 12
    return f"{prefix} {shown} 点"


def usage_stats(range_key: str = "all") -> dict[str, Any]:
    """Aggregate CLI session records for the home dashboard."""
    range_key = range_key if range_key in ("all", "30d", "7d") else "all"
    today = date.today()
    cutoff: date | None = None
    if range_key == "30d":
        cutoff = today - timedelta(days=29)
    elif range_key == "7d":
        cutoff = today - timedelta(days=6)

    sessions = 0
    messages_total = 0
    tokens_total = 0
    active_days: set[str] = set()
    hour_counts: Counter[int] = Counter()
    model_counts: Counter[str] = Counter()
    model_tokens: Counter[str] = Counter()
    model_sessions: Counter[str] = Counter()
    model_messages: Counter[str] = Counter()
    per_day: Counter[str] = Counter()

    for info in list_all_sessions(limit=500):
        created = _parse_date(info.created) or _parse_date(info.updated)
        if cutoff is not None and created is not None and created < cutoff:
            continue
        try:
            messages = read_messages(info.path)
        except OSError:
            messages = []
        tokens, count = _message_tokens(messages)
        sessions += 1
        messages_total += count
        tokens_total += tokens
        model = info.model or "未知模型"
        model_counts[model] += 1
        model_tokens[model] += tokens
        model_sessions[model] += 1
        model_messages[model] += count
        if created is not None:
            key = created.isoformat()
            active_days.add(key)
            per_day[key] += max(1, count)
        hour = _parse_hour(info.created) or _parse_hour(info.updated)
        if hour is not None:
            hour_counts[hour] += 1

    # Heat grid: HEAT_DAYS ending today, aligned so columns are weeks (Mon..Sun).
    end = today
    start = today - timedelta(days=HEAT_DAYS - 1)
    start -= timedelta(days=start.weekday())
    heat: list[dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        heat.append(
            {"date": cursor.isoformat(), "count": per_day.get(cursor.isoformat(), 0)}
        )
        cursor += timedelta(days=1)

    peak_hour = _hour_label(hour_counts.most_common(1)[0][0]) if hour_counts else "—"
    top_model = model_counts.most_common(1)[0][0] if model_counts else "—"

    models = [
        {
            "model": name,
            "sessions": model_sessions[name],
            "messages": model_messages[name],
            "tokens": model_tokens[name],
            "share": round(model_tokens[name] * 100 / tokens_total, 1)
            if tokens_total
            else 0.0,
        }
        for name, _ in model_tokens.most_common()
    ]

    if tokens_total:
        books = max(1, tokens_total // 30_000)
        fun = f"你的 Token 用量大约相当于 {books} 本《三体》。"
    else:
        fun = "还没有 CLI 会话记录，开始第一次对话吧。"

    return {
        "range": range_key,
        "sessions": sessions,
        "messages": messages_total,
        "tokens": tokens_total,
        "tokens_display": _compact_int(tokens_total),
        "active_days": len(active_days),
        "peak_hour": peak_hour,
        "top_model": top_model,
        "heat": heat,
        "models": models,
        "fun": fun,
    }


def _archive_dir() -> Path:
    return Path(ela_config.ARCHIVE_DIR)


def _sessions_dir() -> Path:
    return Path(session_store.SESSIONS_DIR)


def _find_in_dir(directory: Path, session_id: str) -> Path | None:
    needle = str(session_id or "").strip()
    if not needle or not directory.is_dir():
        return None
    try:
        paths = sorted(
            directory.glob("*.jsonl"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return None
    infos: list[tuple[Path, str]] = []
    for path in paths:
        info = load_session_info(path)
        sid = info.id if info else path.stem
        if sid == needle or path.stem == needle:
            return path
        infos.append((path, sid))
    if len(needle) >= 6:
        for path, sid in infos:
            if sid.startswith(needle) or path.stem.startswith(needle):
                return path
    return None


def list_archived(limit: int = 500) -> list[dict[str, Any]]:
    directory = _archive_dir()
    if not directory.is_dir():
        return []
    try:
        paths = sorted(
            directory.glob("*.jsonl"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return []
    items: list[dict[str, Any]] = []
    for path in paths:
        if len(items) >= limit:
            break
        info = load_session_info(path)
        if info and info.messages:
            payload = session_payload(info)
            payload["archived"] = True
            items.append(payload)
    return items


def archive_session_file(session_id: str) -> tuple[str | None, str | None]:
    path = _find_in_dir(_sessions_dir(), session_id)
    if path is None:
        return None, f"session not found: {session_id}"
    info = load_session_info(path)
    sid = info.id if info else path.stem
    directory = _archive_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        os.replace(str(path), str(directory / path.name))
    except OSError as exc:
        return None, f"could not archive: {exc}"
    return sid, None


def restore_archived(session_id: str) -> tuple[str | None, str | None]:
    path = _find_in_dir(_archive_dir(), session_id)
    if path is None:
        return None, f"archived session not found: {session_id}"
    info = load_session_info(path)
    sid = info.id if info else path.stem
    sessions = _sessions_dir()
    target = sessions / path.name
    try:
        sessions.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target = sessions / f"{path.stem}-restored{path.suffix}"
        os.replace(str(path), str(target))
    except OSError as exc:
        return None, f"could not restore: {exc}"
    return sid, None


def delete_session_file(session_id: str) -> tuple[str | None, str | None]:
    path = _find_in_dir(_sessions_dir(), session_id)
    if path is None:
        return None, f"session not found: {session_id}"
    info = load_session_info(path)
    sid = info.id if info else path.stem
    try:
        path.unlink()
    except OSError as exc:
        return None, f"could not delete: {exc}"
    return sid, None


def delete_archived_files(ids: list[str]) -> tuple[int, list[str]]:
    deleted = 0
    errors: list[str] = []
    for raw in ids:
        needle = str(raw or "").strip()
        if not needle:
            continue
        path = _find_in_dir(_archive_dir(), needle)
        if path is None:
            errors.append(f"not found: {needle}")
            continue
        try:
            path.unlink()
            deleted += 1
        except OSError as exc:
            errors.append(f"{needle}: {exc}")
    return deleted, errors


def _compact_int(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return str(value)
