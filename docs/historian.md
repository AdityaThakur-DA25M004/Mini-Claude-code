# Development Historian

## Purpose

The Historian continuously observes coding activity.

It is NOT an autonomous agent.
It never edits code.
It never plans.
It only records.

---

## Responsibilities

Record:
- repository searches
- files opened
- files modified
- patches
- test execution
- review results
- failures
- retries

---

## Event Model

Every event contains:

```python
class Event:
    timestamp: float
    session_id: str
    tool_name: str
    event_type: str
    metadata: dict
```

Example:

```json
{
    "event": "file_modified",
    "file": "auth.py",
    "lines_added": 28,
    "lines_removed": 7,
    "reason": "Implement JWT validation"
}
```

`reason` is recorded only when a tool explicitly provides one. The Historian
never infers or fabricates a reason that was not stated.

---

## Event Types

- RepositorySearch
- FileRead
- FileWrite
- PatchApplied
- TestRun
- ReviewRun
- Error
- Retry
- SummaryCreated
- ArchitectureDecision

---

## Timeline

The Historian builds a timeline from recorded events, e.g.:

```
09:10  Repository Search
09:14  Patch Applied
09:15  Tests Failed
09:18  Bug Fixed
09:20  Tests Passed
```

---

## Incremental Summary

Every N events, generate a summary covering:
- completed work
- modified files
- remaining work
- failed tests
- architecture changes

Store the summary. Raw context may be discarded after summarizing if
desired, to keep memory bounded over long sessions.

---

## Resume Feature

When requested, the Historian returns:
- Goal
- Completed
- Remaining
- Modified Files
- Open Issues
- Architecture Decisions
- Recent Timeline

---

## Why Changed

The Historian should answer "Why was auth.py modified?" using stored event
metadata (the `reason` field, if one was given) instead of asking the LLM to
infer history. If no reason was recorded, say so plainly — do not guess.

---

## Future Extensions

Possible future additions (optional, not required for the core feature):
- Git integration
- ADR generation
- Changelog generation
- Commit message generation

The core Historian should remain lightweight. These are extensions, not
prerequisites.
