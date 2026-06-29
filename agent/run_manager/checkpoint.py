"""Checkpoint serialization helpers — pure and store-agnostic.

Keeps the Run <-> RunCheckpoint conversion logic in one place so neither the
RunStore nor the RunManager has to know how a snapshot is shaped.
"""

from __future__ import annotations

from typing import Any

from agent.run_manager.models import Run, RunCheckpoint


def make_checkpoint(
    run: Run,
    graph_state: dict[str, Any] | None = None,
    *,
    workspace_snapshot: dict[str, Any] | None = None,
    patch_queue: dict[str, Any] | None = None,
    context_bundle: dict[str, Any] | None = None,
) -> RunCheckpoint:
    """Build an immutable checkpoint capturing ``run`` and the execution state.

    ``graph_state`` and the workspace/patch/context references are opaque to the
    Run Manager — they are persisted as-is so a later resume can reconstruct the
    complete execution state.
    """
    return RunCheckpoint(
        run_id=run.run_id,
        state=run.state,
        run_snapshot=run.model_dump(mode="json"),
        graph_state=dict(graph_state or {}),
        workspace_snapshot=dict(workspace_snapshot or {}),
        patch_queue=dict(patch_queue or {}),
        context_bundle=dict(context_bundle or {}),
    )


def restore_run(checkpoint: RunCheckpoint) -> Run:
    """Rebuild the :class:`Run` captured in ``checkpoint``."""
    return Run.model_validate(checkpoint.run_snapshot)
