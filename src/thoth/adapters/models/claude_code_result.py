"""Read fixed fields of the Claude Code CLI's JSON result: usage, sign-in and why it stopped.

The answer text and any CLI diagnostic stay unread and unrecorded.
"""

from __future__ import annotations

import json
from typing import cast

# Result subtypes the CLI writes when it ends without an answer; any other value stays generic.
_STOP_SUBTYPES = frozenset(
    {
        "error_max_turns",
        "error_during_execution",
        "error_max_budget_usd",
        "error_max_structured_output_retries",
    }
)


def _envelope(stdout: bytes) -> dict[str, object]:
    try:
        raw: object = json.loads(stdout)
    except (ValueError, TypeError):
        return {}
    return cast(dict[str, object], raw) if isinstance(raw, dict) else {}


def _token_count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def reported_usage(stdout: bytes) -> tuple[int | None, int | None]:
    """Token counts from the JSON envelope; anything else stays unknown."""
    usage = _envelope(stdout).get("usage")
    if not isinstance(usage, dict):
        return None, None
    counts = cast(dict[str, object], usage)
    return _token_count(counts.get("input_tokens")), _token_count(counts.get("output_tokens"))


def login_required(stdout: bytes) -> bool:
    """The CLI's own JSON result says the profile is not signed in (`Not logged in · /login`)."""
    envelope = _envelope(stdout)
    text = envelope.get("result")
    return (
        envelope.get("type") == "result"
        and envelope.get("is_error") is True
        and isinstance(text, str)
        and ("not logged in" in text.lower() or "/login" in text)
    )


def stop_reason(stdout: bytes) -> str:
    """The reason code for a failed run, named only from the CLI's fixed result subtype."""
    subtype = _envelope(stdout).get("subtype")
    if isinstance(subtype, str) and subtype in _STOP_SUBTYPES:
        return f"CLAUDE_CODE_{subtype.upper()}"
    return "CLAUDE_CODE_EXECUTION_UNAVAILABLE"
