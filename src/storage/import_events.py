
import json
from pathlib import Path

from src.storage.database import (
    initialize_database,
    insert_event,
)


# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Original Antigravity event log
JSONL_PATH = (
    PROJECT_ROOT
    / "experiments"
    / "antigravity-hook-poc"
    / "logs"
    / "events.jsonl"
)


def normalize_event(raw_event: dict) -> dict:
    """
    Convert a raw Antigravity event into our internal schema.
    """

    return {
        "schema_version": "1.0",
        "source": "antigravity",
        "event_type": "tool_execution",

        "received_at": raw_event.get("receipt_timestamp_utc"),
        "hook_event_name": raw_event.get("hook_event_name"),

        "conversation_id": raw_event.get("conversation_id"),
        "tool_call_id": raw_event.get("tool_call_id"),
        "tool_name": raw_event.get("tool_name"),

        "step_idx": raw_event.get("step_idx"),
        "had_error": raw_event.get("had_error"),

        "model_name": raw_event.get("model_name"),
        "workspace_count": raw_event.get("workspace_count"),
    }


def import_events() -> None:
    """
    Read JSONL events, normalize them, validate them,
    and insert them into SQLite.
    """

    if not JSONL_PATH.exists():
        raise FileNotFoundError(
            f"Event log not found: {JSONL_PATH}"
        )

    initialize_database()

    inserted = 0
    duplicates = 0
    failed = 0

    with JSONL_PATH.open("r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                raw_event = json.loads(line)

                if not isinstance(raw_event, dict):
                    raise ValueError("JSON event must be an object")

                normalized_event = normalize_event(raw_event)

                result = insert_event(normalized_event)

                if result == "inserted":
                    inserted += 1
                elif result == "duplicate":
                    duplicates += 1

            except (json.JSONDecodeError, ValueError, TypeError) as error:
                failed += 1
                print(
                    f"Line {line_number} rejected: {error}"
                )

            except Exception as error:
                failed += 1
                print(
                    f"Line {line_number} failed: "
                    f"{type(error).__name__}: {error}"
                )

    print("\n========== IMPORT SUMMARY ==========")
    print("Source file:", JSONL_PATH.name)
    print("New events inserted:", inserted)
    print("Duplicates skipped:", duplicates)
    print("Failed events:", failed)
    print("Total processed:", inserted + duplicates + failed)
    print("====================================")


if __name__ == "__main__":
    import_events()
