# Event Schema v1

## 1. Purpose

Define a normalized event structure for capturing and storing coding-agent activity.

The schema is designed to support multiple agent integrations, beginning with Antigravity.

## 2. Design principles

- Use a common internal event format across integrations.
- Preserve the original event timestamp semantics.
- Generate an internal UUID for every stored event.
- Keep agent-specific metadata distinguishable.
- Avoid storing prompts, source code, tool arguments, credentials, or raw error messages.
- Support duplicate detection.
- Keep the schema extensible for future integrations.

## 3. Event fields

| Field | SQLite type | Required | Description |
|---|---|---|---|
| id | TEXT | Yes | Internally generated UUID primary key |
| schema_version | TEXT | Yes | Internal schema version, initially 1.0 |
| source | TEXT | Yes | Agent identifier, initially antigravity |
| event_type | TEXT | Yes | Normalized category, initially tool_execution |
| received_at | TEXT | Yes | UTC timestamp when the monitor received the event |
| hook_event_name | TEXT | Yes | Original agent hook event name |
| conversation_id | TEXT | No | Agent conversation identifier |
| tool_call_id | TEXT | No | Original tool-call identifier |
| tool_name | TEXT | No | Name of the executed tool |
| step_idx | INTEGER | No | Agent execution step |
| had_error | INTEGER | Yes | Boolean represented as 0 or 1 |
| model_name | TEXT | No | Model identifier |
| workspace_count | INTEGER | No | Number of workspaces |

## 4. Antigravity mapping

| Original JSONL field | Normalized field |
|---|---|
| receipt_timestamp_utc | received_at |
| hook_event_name | hook_event_name |
| conversation_id | conversation_id |
| tool_call_id | tool_call_id |
| tool_name | tool_name |
| step_idx | step_idx |
| had_error | had_error |
| model_name | model_name |
| workspace_count | workspace_count |

Additional normalized values:

- source = antigravity
- event_type = tool_execution
- schema_version = 1.0
- id = internally generated UUID

## 5. Validation rules

- id must be a valid internally generated UUID.
- schema_version, source, event_type and received_at must not be empty.
- received_at must be a valid ISO 8601 UTC timestamp.
- received_at represents monitor receipt time, not tool execution start time.
- had_error must be either 0 or 1.
- step_idx, when provided, must be an integer.
- workspace_count, when provided, must be a non-negative integer.
- Optional agent metadata may be NULL when unavailable.
- Raw prompts, source code, tool arguments, credentials and raw error messages must not be stored.

## 6. Duplicate detection

For Antigravity events, use the following identity fields:

source + conversation_id + tool_call_id + step_idx + hook_event_name

Apply duplicate detection only when all five identity fields are present.

If any identity field is missing, do not apply this deduplication rule.

The UUID remains the primary key for every stored record.

SQLite UNIQUE constraints involving NULL values require additional handling because NULL values do not compare equal for uniqueness enforcement.

## 7. Initial database design

Database: events.db

Table: events

Indexes initially planned:

- conversation_id
- received_at
- tool_name

Additional indexes will be introduced only when justified by actual query patterns.

## 8. Existing experiment

The initial Antigravity experiment contains:

- Total events: 13
- Events without reported errors: 12
- Events with reported errors: 1
- Duplicate tool-call identifiers: 0

Tool distribution:

- run_command: 5
- read_file: 6
- write_file: 1
- search_web: 1

## 9. Future extensions

Potential future tables:

- sessions
- requirements
- requirement_evidence

These are intentionally excluded from version 1.

## 10. Versioning

Current version: 1.0

Schema changes must be documented and introduced through controlled database migrations.
