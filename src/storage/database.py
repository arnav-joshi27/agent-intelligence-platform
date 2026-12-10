
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
from contextlib import contextmanager


# ============================================================
# 1. DATABASE CONFIGURATION
# ============================================================

# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Persistent database location
DATABASE_DIR = PROJECT_ROOT / "data"
DATABASE_PATH = DATABASE_DIR / "events.db"


# ============================================================
# 2. DATABASE CONNECTION
# ============================================================

def get_connection() -> sqlite3.Connection:
    """
    Create and return a connection to the SQLite database.
    """

    DATABASE_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=10
    )

    connection.row_factory = sqlite3.Row

    # Enforce foreign-key constraints
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


@contextmanager
def database_connection():
    """
    Safely manage database connections.

    - Commits successful transactions.
    - Rolls back failed transactions.
    - Always closes the connection.
    """

    connection = get_connection()

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ============================================================
# 3. DATABASE INITIALIZATION
# ============================================================

def initialize_database() -> None:
    """
    Create the events table and its initial indexes.
    """

    with database_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,

                schema_version TEXT NOT NULL,
                source TEXT NOT NULL,
                event_type TEXT NOT NULL,

                received_at TEXT NOT NULL,
                hook_event_name TEXT NOT NULL,

                conversation_id TEXT,
                tool_call_id TEXT,
                tool_name TEXT,

                step_idx INTEGER,

                had_error INTEGER NOT NULL
                    CHECK (had_error IN (0, 1)),

                model_name TEXT,

                workspace_count INTEGER
                    CHECK (
                        workspace_count IS NULL
                        OR workspace_count >= 0
                    )
            )
        """)

        # Index for conversation-based filtering
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_events_conversation_id
            ON events (conversation_id)
        """)

        # Index for time-based filtering
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_events_received_at
            ON events (received_at)
        """)

        # Index for tool-based filtering
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_events_tool_name
            ON events (tool_name)
        """)

        # Antigravity-specific duplicate protection
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_events_antigravity_identity
            ON events (
                source,
                conversation_id,
                tool_call_id,
                step_idx,
                hook_event_name
            )
            WHERE source = 'antigravity'
              AND conversation_id IS NOT NULL
              AND tool_call_id IS NOT NULL
              AND step_idx IS NOT NULL
              AND hook_event_name IS NOT NULL
        """)


# ============================================================
# 4. EVENT VALIDATION
# ============================================================

def validate_event(event: dict) -> None:
    """
    Validate a normalized event before database insertion.
    """

    if not isinstance(event, dict):
        raise ValueError("Event must be a dictionary")

    # Required fields
    required_fields = [
        "schema_version",
        "source",
        "event_type",
        "received_at",
        "hook_event_name",
        "had_error",
    ]

    for field in required_fields:
        if field not in event or event[field] is None:
            raise ValueError(f"Missing required field: {field}")

    # Required string fields
    string_fields = [
        "schema_version",
        "source",
        "event_type",
        "hook_event_name",
        "received_at",
    ]

    for field in string_fields:
        if not isinstance(event[field], str) or not event[field].strip():
            raise ValueError(f"Invalid value for {field}")

    # Validate ISO 8601 timestamp
    try:
        timestamp = datetime.fromisoformat(
            event["received_at"].replace("Z", "+00:00")
        )

    except ValueError:
        raise ValueError(
            "received_at must be a valid ISO 8601 timestamp"
        )

    # Timestamp must explicitly represent UTC
    if timestamp.tzinfo is None or timestamp.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("received_at must use UTC")

    # Validate error indicator
    if type(event["had_error"]) is not bool:
        raise ValueError("had_error must be a boolean")

    # Validate optional string fields
    optional_string_fields = [
        "conversation_id",
        "tool_call_id",
        "tool_name",
        "model_name",
    ]

    for field in optional_string_fields:
        value = event.get(field)

        if value is not None and not isinstance(value, str):
            raise ValueError(f"{field} must be a string or None")

    # Validate optional integer fields
    for field in ["step_idx", "workspace_count"]:

        value = event.get(field)

        if value is not None and type(value) is not int:
            raise ValueError(f"{field} must be an integer")

        if value is not None and value < 0:
            raise ValueError(f"{field} cannot be negative")


# ============================================================
# 5. EVENT INSERTION
# ============================================================

def insert_event(event: dict) -> str:
    """
    Insert a normalized event into SQLite.

    Returns:
        'inserted'  -> Event successfully inserted.
        'duplicate' -> Event already exists.
    """

    # Validate before touching the database
    validate_event(event)

    # Generate a unique internal event ID
    event_id = str(uuid4())

    values = (
        event_id,
        event["schema_version"],
        event["source"],
        event["event_type"],
        event["received_at"],
        event["hook_event_name"],
        event.get("conversation_id"),
        event.get("tool_call_id"),
        event.get("tool_name"),
        event.get("step_idx"),
        int(event["had_error"]),
        event.get("model_name"),
        event.get("workspace_count"),
    )

    with database_connection() as connection:

        cursor = connection.execute(
            """
            INSERT INTO events (
                id,
                schema_version,
                source,
                event_type,
                received_at,
                hook_event_name,
                conversation_id,
                tool_call_id,
                tool_name,
                step_idx,
                had_error,
                model_name,
                workspace_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT (
                source,
                conversation_id,
                tool_call_id,
                step_idx,
                hook_event_name
            )
            WHERE source = 'antigravity'
              AND conversation_id IS NOT NULL
              AND tool_call_id IS NOT NULL
              AND step_idx IS NOT NULL
              AND hook_event_name IS NOT NULL

            DO NOTHING
            """,
            values,
        )

        if cursor.rowcount == 1:
            return "inserted"

        return "duplicate"


# ============================================================
# 6. DIRECT EXECUTION
# ============================================================

if __name__ == "__main__":

    initialize_database()

    print(
        f"Database initialized successfully: {DATABASE_PATH}"
    )
