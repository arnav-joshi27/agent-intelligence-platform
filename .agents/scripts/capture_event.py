
"""
Antigravity PostToolUse Hook Capture
------------------------------------
Purpose:
    Capture safe metadata from Antigravity tool executions.

Privacy:
    Never persist prompts, source code, tool arguments, raw errors,
    transcript paths, artifact paths, or absolute workspace paths.

Reliability:
    Always print {} and exit with code 0 so monitoring does not
    intentionally interrupt the coding agent.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# Resolve the project root from this script's location.
# This avoids depending on the working directory used by Antigravity.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

LOG_PATH = (
    PROJECT_ROOT
    / "experiments"
    / "antigravity-hook-poc"
    / "logs"
    / "events.jsonl"
)


def emit_success() -> None:
    """Return the documented empty JSON response."""
    sys.stdout.write("{}\n")
    sys.stdout.flush()


def safe_string(value: Any, max_length: int = 200) -> str | None:
    """Accept only non-empty strings and limit their size."""
    if not isinstance(value, str) or not value:
        return None

    return value[:max_length]


def safe_integer(value: Any) -> int | None:
    """Accept integers, but reject booleans."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None

    return value


def build_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract only explicitly permitted metadata."""

    tool_call = payload.get("toolCall")

    if not isinstance(tool_call, dict):
        tool_call = {}

    error = payload.get("error")
    workspace_paths = payload.get("workspacePaths")

    return {
        "receipt_timestamp_utc": datetime.now(
            timezone.utc
        ).isoformat(),

        "hook_event_name": safe_string(
            payload.get("hookEventName")
        ) or "PostToolUse",

        "conversation_id": safe_string(
            payload.get("conversationId")
        ),

        "tool_call_id": safe_string(
            tool_call.get("id")
        ),

        "tool_name": safe_string(
            tool_call.get("name")
        ),

        "step_idx": safe_integer(
            payload.get("stepIdx")
        ),

        # Store only whether an error occurred.
        "had_error": (
            isinstance(error, str) and len(error) > 0
        ),

        "model_name": safe_string(
            payload.get("modelName")
        ),

        # Never store actual workspace paths.
        "workspace_count": (
            len(workspace_paths)
            if isinstance(workspace_paths, list)
            else None
        ),
    }


def is_duplicate(
    record: dict[str, Any],
    log_path: Path
) -> bool:
    """Avoid recording the same identifiable tool event twice."""

    tool_id = record.get("tool_call_id")

    if not tool_id or not log_path.exists():
        return False

    current_key = (
        record.get("conversation_id"),
        tool_id,
        record.get("step_idx"),
        record.get("hook_event_name"),
    )

    try:
        with log_path.open("r", encoding="utf-8") as file:
            for line in file:
                try:
                    previous = json.loads(line)

                    if not isinstance(previous, dict):
                        continue

                    previous_key = (
                        previous.get("conversation_id"),
                        previous.get("tool_call_id"),
                        previous.get("step_idx"),
                        previous.get("hook_event_name"),
                    )

                    if previous_key == current_key:
                        return True

                except json.JSONDecodeError:
                    continue

    except OSError:
        # If reading the old log fails, don't block capture.
        return False

    return False


def save_record(record: dict[str, Any]) -> None:
    """Append one sanitized event to the local JSONL log."""

    LOG_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    if is_duplicate(record, LOG_PATH):
        print(
            "capture_event: duplicate skipped",
            file=sys.stderr
        )
        return

    serialized = json.dumps(
        record,
        ensure_ascii=True,
        separators=(",", ":")
    )

    with LOG_PATH.open(
        "a",
        encoding="utf-8",
        newline="\n"
    ) as file:
        file.write(serialized + "\n")

    print(
        "capture_event: event recorded",
        file=sys.stderr
    )


def process_event(raw_input: bytes) -> None:
    """Parse, sanitize, and persist the incoming hook payload."""

    try:
        decoded = raw_input.decode("utf-8-sig").strip()

        if not decoded:
            print(
                "capture_event: empty input",
                file=sys.stderr
            )
            return

        payload = json.loads(decoded)

        if not isinstance(payload, dict):
            print(
                "capture_event: expected a JSON object",
                file=sys.stderr
            )
            return

        record = build_record(payload)
        save_record(record)

    except UnicodeDecodeError:
        print(
            "capture_event: invalid UTF-8 input",
            file=sys.stderr
        )

    except json.JSONDecodeError:
        print(
            "capture_event: invalid JSON input",
            file=sys.stderr
        )

    except OSError:
        print(
            "capture_event: log write failed",
            file=sys.stderr
        )

    except Exception as exc:
        # Do not expose payload contents in error messages.
        print(
            f"capture_event: unexpected {type(exc).__name__}",
            file=sys.stderr
        )


def main() -> int:
    raw_input = sys.stdin.buffer.read()
    process_event(raw_input)
    emit_success()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        # Last-resort protection: don't intentionally block the agent.
        try:
            emit_success()
        finally:
            raise SystemExit(0)
