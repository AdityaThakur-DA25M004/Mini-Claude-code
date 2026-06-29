"""TaskDecomposer: convert a Goal into a Task DAG using intent-based templates.

Each intent maps to a list of (TaskType, description, dep_indices, tool_candidates,
risk_score) tuples. Dependencies reference earlier tasks by index within the same
template — resolved to stable task_ids at decomposition time.
"""

from __future__ import annotations

import time
import uuid

from agent.planning.exceptions import TaskDecompositionError
from agent.planning.models import Goal, Task, TaskStatus, TaskType
from agent.planning.validators import validate_dag


# Template definition:
#   (TaskType, description, dep_indices, tool_candidates, risk_score)
# dep_indices: zero-based indices into the *same* template list (resolved → task_ids).
_TEMPLATES: dict[str, list[tuple[TaskType, str, list[int], tuple[str, ...], float]]] = {
    "rename": [
        (TaskType.Locate, "Locate class or function definition",    [],      ("read_file", "retrieve_context"), 0.1),
        (TaskType.Locate, "Locate all callers and imports",         [0],     ("read_file", "retrieve_context"), 0.1),
        (TaskType.Edit,   "Update definition and all callers",      [0, 1],  ("write_and_test",),               0.5),
        (TaskType.Test,   "Run tests to verify rename",             [2],     ("run_tests",),                    0.3),
    ],
    "fix": [
        (TaskType.Locate, "Locate buggy code",                      [],      ("read_file", "retrieve_context"), 0.1),
        (TaskType.Read,   "Read surrounding context",               [0],     ("read_file",),                    0.1),
        (TaskType.Edit,   "Apply fix",                              [0, 1],  ("write_and_test",),               0.5),
        (TaskType.Test,   "Run tests to confirm fix",               [2],     ("run_tests",),                    0.3),
        (TaskType.Verify, "Verify fix is complete",                 [3],     (),                                0.2),
    ],
    "generate": [
        (TaskType.Generate, "Generate new code or package",         [],      ("write_and_test",),               0.3),
        (TaskType.Test,     "Run generated tests",                  [0],     ("run_tests",),                    0.2),
    ],
    "test": [
        (TaskType.Locate, "Locate target code to test",             [],      ("read_file", "retrieve_context"), 0.1),
        (TaskType.Read,   "Read implementation under test",         [0],     ("read_file",),                    0.1),
        (TaskType.Test,   "Generate and run tests",                 [0, 1],  ("run_tests", "write_and_test"),   0.3),
    ],
    "review": [
        (TaskType.Locate, "Locate code under review",               [],      ("read_file", "retrieve_context"), 0.1),
        (TaskType.Read,   "Read file contents",                     [0],     ("read_file",),                    0.1),
        (TaskType.Review, "Run structured review",                  [0, 1],  ("review_code",),                  0.2),
    ],
    "refactor": [
        (TaskType.Locate, "Locate code to refactor",                [],      ("read_file", "retrieve_context"), 0.1),
        (TaskType.Read,   "Read and understand existing code",      [0],     ("read_file",),                    0.1),
        (TaskType.Edit,   "Apply refactoring",                      [0, 1],  ("write_and_test",),               0.5),
        (TaskType.Test,   "Run tests post-refactor",                [2],     ("run_tests",),                    0.3),
        (TaskType.Review, "Review refactored code",                 [2, 3],  ("review_code",),                  0.2),
    ],
    "chat": [
        (TaskType.Retrieve, "Retrieve relevant repository context", [],      ("retrieve_context",),             0.1),
    ],
}

# ContextPurpose value string per task type.
_TASK_PURPOSE: dict[TaskType, str] = {
    TaskType.Locate:   "Retrieval",
    TaskType.Read:     "Retrieval",
    TaskType.Edit:     "Editing",
    TaskType.Test:     "Testing",
    TaskType.Review:   "Review",
    TaskType.Verify:   "Review",
    TaskType.Generate: "Planning",
    TaskType.Retrieve: "Retrieval",
}


class TaskDecomposer:
    """Converts a Goal into an ordered tuple of Tasks forming a valid DAG."""

    def decompose(self, goal: Goal) -> tuple[Task, ...]:
        """Expand goal intent into a structured task DAG."""
        template = _TEMPLATES.get(goal.intent, _TEMPLATES["chat"])
        task_ids = ["task_" + uuid.uuid4().hex for _ in template]
        now = time.time()

        tasks: list[Task] = []
        for i, (task_type, description, dep_indices, tools, risk) in enumerate(template):
            deps = tuple(task_ids[j] for j in dep_indices)
            tasks.append(
                Task(
                    task_id=task_ids[i],
                    goal_id=goal.goal_id,
                    correlation_id=goal.correlation_id,
                    task_type=task_type,
                    description=description,
                    depends_on=deps,
                    tool_candidates=tools,
                    risk_score=risk,
                    context_purpose=_TASK_PURPOSE.get(task_type, "Chat"),
                    created_at=now,
                    updated_at=now,
                )
            )

        try:
            validate_dag(tasks)
        except Exception as exc:
            raise TaskDecompositionError(f"Generated invalid DAG: {exc}") from exc

        return tuple(tasks)
