
"""
Antigravity PostToolUse Hook Capture
------------------------------------
Purpose:
    Capture safe metadata from Antigravity tool executions.

Storage:
    1. Append events to the local JSONL log.
    2. Store normalized events in SQLite.

Privacy:
    Never persist prompts, source code, tool arguments, raw errors,
    transcript paths, artifact paths, or absolute workspace paths.

Reliability:
    Always print {} and exit with code 0 so monitoring does not
    intentionally interrupt the coding agent.

    JSONL and SQLite persistence are attempted independently.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

# Resolve the project root from this script's location.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

LOG_PATH = (
    PROJECT_ROOT
    / "experiments"
    / "antigravity-hook-poc"
    / "logs"
    / "events.jsonl"
)


# ============================================================
# 2. HOOK RESPONSE
# ============================================================

def emit_success() -> None:
    """Return the documented empty JSON response."""

    sys.stdout.write("{}\n")
    sys.stdout.flush()


# ============================================================
# 3. SAFE DATA EXTRACTION
# ============================================================

def safe_string(
    value: Any,
    max_length: int = 200
) -> str | None:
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
    """
    Extract only explicitly permitted metadata
    from the Antigravity hook payload.
    """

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


# ============================================================
# 4. JSONL DUPLICATE DETECTION
# ============================================================

def is_duplicate(
    record: dict[str, Any],
    log_path: Path
) -> bool:
    """
    Avoid recording the same identifiable tool event twice.

    Duplicate identity:
        conversation_id
        tool_call_id
        step_idx
        hook_event_name
    """

    current_key = (
        record.get("conversation_id"),
        record.get("tool_call_id"),
        record.get("step_idx"),
        record.get("hook_event_name"),
    )

    # Apply duplicate detection only when all identity
    # fields are available.
    if any(value is None for value in current_key):
        return False

    if not log_path.exists():
        return False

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


# ============================================================
# 5. JSONL STORAGE
# ============================================================

def save_record(record: dict[str, Any]) -> str:
    """
    Append one sanitized event to the local JSONL log.

    Returns:
        inserted
        duplicate
    """

    LOG_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    if is_duplicate(record, LOG_PATH):

        print(
            "capture_event: JSONL duplicate skipped",
            file=sys.stderr
        )

        return "duplicate"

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
        "capture_event: JSONL event recorded",
        file=sys.stderr
    )

    return "inserted"


# ============================================================
# 6. EVENT NORMALIZATION
# ============================================================

def normalize_event(record: dict[str, Any]) -> dict[str, Any]:
    """
    Convert the raw Antigravity event into our
    internal Event Schema v1.
    """

    return {
        "schema_version": "1.0",

        "source": "antigravity",

        "event_type": "tool_execution",

        "received_at": record["receipt_timestamp_utc"],

        "hook_event_name": record["hook_event_name"],

        "conversation_id": record["conversation_id"],

        "tool_call_id": record["tool_call_id"],

        "tool_name": record["tool_name"],

        "step_idx": record["step_idx"],

        "had_error": record["had_error"],

        "model_name": record["model_name"],

        "workspace_count": record["workspace_count"],
    }


# ============================================================
# 7. SQLITE STORAGE
# ============================================================

def save_to_database(record: dict[str, Any]) -> str:
    """
    Normalize and insert an event into SQLite.

    The database is initialized automatically if necessary.

    Returns:
        inserted
        duplicate
    """

    # Add the project root to Python's import path.
    # This allows the hook script to import the database
    # module regardless of its working directory.

    project_root_string = str(PROJECT_ROOT)

    if project_root_string not in sys.path:
        sys.path.insert(0, project_root_string)

    # Import inside the function so an import failure
    # cannot prevent the hook from returning its response.
    from src.storage.database import (
        initialize_database,
        insert_event,
    )

    # Ensure the database and required indexes exist.
    initialize_database()

    # Convert raw Antigravity metadata into Event Schema v1.
    normalized_event = normalize_event(record)

    # Validate and persist the normalized event.
    return insert_event(normalized_event)


# ============================================================
# 8. EVENT PROCESSING
# ============================================================

def process_event(raw_input: bytes) -> None:
    """
    Parse, sanitize, and persist the incoming hook payload.

    JSONL and SQLite writes are independent:
    failure in one does not prevent attempting the other.
    """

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

        # Extract safe metadata once.
        record = build_record(payload)

        # ----------------------------------------------------
        # Attempt 1: JSONL persistence
        # ----------------------------------------------------

        try:

            save_record(record)

        except Exception as exc:

            # Do not expose payload contents or raw errors.
            print(
                f"capture_event: JSONL failure: "
                f"{type(exc).__name__}",
                file=sys.stderr
            )

        # ----------------------------------------------------
        # Attempt 2: SQLite persistence
        # ----------------------------------------------------

        # Always attempt SQLite, even if the JSONL event
        # already exists or its write failed.
        #
        # SQLite's unique index independently protects
        # against duplicate database records.

        try:

            database_result = save_to_database(record)

            print(
                f"capture_event: SQLite {database_result}",
                file=sys.stderr
            )

        except Exception as exc:

            # Never expose event contents or raw error details.
            print(
                f"capture_event: SQLite failure: "
                f"{type(exc).__name__}",
                file=sys.stderr
            )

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

    except Exception as exc:

        # Do not expose payload contents in error messages.
        print(
            f"capture_event: unexpected "
            f"{type(exc).__name__}",
            file=sys.stderr
        )


# ============================================================
# 9. MAIN ENTRY POINT
# ============================================================

def main() -> int:

    raw_input = sys.stdin.buffer.read()

    process_event(raw_input)

    emit_success()

    return 0


if __name__ == "__main__":

    try:

        raise SystemExit(main())

    except Exception:

        # Last-resort protection:
        # don't intentionally block the coding agent.

        try:
            emit_success()

        finally:
            raise SystemExit(0)
