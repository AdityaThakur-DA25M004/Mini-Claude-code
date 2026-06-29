"""Streamlit app for Mini Claude Code — chat, repo, review, evals, runs, files, PR bot."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import streamlit as st

from agent.graph import graph
from agent.memory import MemoryStore
from agent.run_history import RunHistory
from agent.workspace.patcher import Workspace
from agent.workspace.test_runner import apply_patch_and_test, run_tests
from config import settings
from github_integration.pr_bot import PRReviewBot
from github_integration.repo_loader import (
    add_repo_to_index,
    load_manifest,
    remove_repo_from_index,
    repo_label,
)
from retrieval.repo_summary import (
    format_authors_for_prompt,
    format_for_prompt,
    format_multi_authors,
    format_multi_overview,
    is_author_query,
    is_index_query,
    is_overview_query,
    load_all_summaries,
    load_summary,
)
from agent.historian.context import set_session_id
from agent.historian.instance import get_historian
from review.reviewer import Reviewer
from review.test_generator import TestGenerator

st.set_page_config(page_title="Mini Claude Code", layout="wide")
st.title("Mini Claude Code")

history = RunHistory()

# ── Robust path resolution ────────────────────────────────────────────────────
# Find the project root by walking up until we see a known marker (repo_index or
# the cloned source). This avoids the brittle assumption that app.py is exactly
# at <root>/ui/app.py.
def _find_project_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in [here.parent.parent, here.parent, *here.parents]:
        if (candidate / "repo_index").exists() or (candidate / "config.py").exists():
            return candidate
    # Fallback: parent of ui/
    return here.parent.parent


_PROJECT_ROOT = _find_project_root()
_INDEX_DIR = _PROJECT_ROOT / "repo_index"
_STORE_PATH = _INDEX_DIR / "store.pkl"

_ROLE_MAP = {"human": "user", "ai": "assistant", "user": "user", "assistant": "assistant"}

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.subheader("⚡ Session")
    session_id = st.text_input("Session ID", value="default")
    stat_turns = st.empty()
    stat_latency = st.empty()
    st.caption(f"Model: `{settings.anthropic_model}`")
    st.caption(f"Prompt: `{settings.prompt_version}`")
    # Surface index status so the user knows why the RAG box is on/off
    if _STORE_PATH.exists():
        st.caption(f"📂 Index: `{_STORE_PATH.name}` ✓")
    else:
        st.caption("📂 Index: none — use Repository tab")

# ── Historian (must be initialized before any tab processes events) ───────────
set_session_id(session_id)
historian = get_historian()

if "turn_count" not in st.session_state:
    st.session_state.turn_count = 0
if "total_latency" not in st.session_state:
    st.session_state.total_latency = 0.0


def _refresh_stats() -> None:
    stat_turns.metric("Turns", st.session_state.turn_count)
    avg = st.session_state.total_latency / max(1, st.session_state.turn_count)
    stat_latency.metric("Avg latency", f"{avg:.1f}s")


_refresh_stats()

tabs = st.tabs(["Chat", "Repository", "Review", "Evals", "Runs", "Files", "PR Bot", "Historian", "Help"])
tab_chat, tab_repo, tab_review, tab_evals, tab_runs, tab_files, tab_pr, tab_historian, tab_help = tabs


# ── Helpers ───────────────────────────────────────────────────────────────────
def _content(msg: Any) -> str:
    """Extract ONLY user-facing text; drop tool_use / tool_result / thinking blocks."""
    if isinstance(msg, dict):
        c = msg.get("content", "")
    else:
        c = getattr(msg, "content", msg)

    if isinstance(c, list):
        texts: list[str] = []
        for block in c:
            if isinstance(block, dict):
                if block.get("type") == "text" and block.get("text"):
                    texts.append(block["text"])
            elif isinstance(block, str):
                texts.append(block)
            else:
                btype = getattr(block, "type", None)
                btext = getattr(block, "text", None)
                if (btype == "text" or btype is None) and btext:
                    texts.append(btext)
        return "\n".join(t for t in texts if t).strip()

    return str(c).strip() if c is not None else ""


def _is_assistant_text(msg: Any) -> bool:
    """True if a message is a final assistant text turn (not a tool message)."""
    if isinstance(msg, dict):
        role = msg.get("role", "")
        if role == "tool":
            return False
        return role in ("assistant", "ai")
    mtype = getattr(msg, "type", "")
    if mtype == "tool":
        return False
    if mtype in ("ai", "assistant"):
        return bool(_content(msg))
    return False


def _normalize_role(m: Any) -> str:
    if isinstance(m, dict):
        return _ROLE_MAP.get(m.get("role", "assistant"), "assistant")
    return _ROLE_MAP.get(getattr(m, "type", "assistant"), "assistant")


def _retrieve_context(prompt: str, k: int = 5, scope: list[str] | None = None) -> tuple[str, str]:
    """Return (context_text, status): 'summary'|'author'|'chunks'|'miss'|'no_index'|'error'.

    scope: optional list of repo labels to restrict retrieval to. None/empty
    means search across ALL indexed repos.
    """
    if not _STORE_PATH.exists():
        return "", "no_index"

    summaries = load_all_summaries(_INDEX_DIR)

    # Meta-question about the index itself ("which repos are indexed?") →
    # ALWAYS list every indexed repo, ignoring scope. Must come first so it
    # doesn't fall through to chunk search (which only sees a subset).
    if is_index_query(prompt):
        if summaries:
            return format_multi_overview(summaries), "summary"
        return "No repositories are indexed.", "summary"

    # If a scope is set, narrow the summaries used for overview/author answers
    scoped_summaries = (
        {k_: v for k_, v in summaries.items() if k_ in scope} if scope else summaries
    )

    # Author questions → compact metadata, across the scoped repos
    if is_author_query(prompt):
        if len(scoped_summaries) == 1:
            only = next(iter(scoped_summaries.values()))
            return format_authors_for_prompt(only), "author"
        if scoped_summaries:
            return format_multi_authors(scoped_summaries), "author"

    # Overview questions → repo summary/summaries
    if is_overview_query(prompt):
        if len(scoped_summaries) == 1:
            only = next(iter(scoped_summaries.values()))
            return format_for_prompt(only), "summary"
        if scoped_summaries:
            return format_multi_overview(scoped_summaries), "summary"

    # Code questions → semantic search over the shared store, repo-scoped
    try:
        from retrieval.store import VectorStore
        store = VectorStore.load(str(_STORE_PATH))
        chunks = store.search(prompt, k=k, repos=scope or None)
    except Exception as exc:
        return "", f"error: {exc}"
    if not chunks:
        return "", "miss"
    parts = [
        f"# [{getattr(c, 'repo', '?')}] {c.file_path} lines {c.start_line}-{c.end_line}\n{c.text}"
        for c in chunks
    ]
    return "\n\n".join(parts), "chunks"


def _run_chat_turn(prompt: str, use_rag: bool, target_placeholder: Any = None,
                   scope: list[str] | None = None) -> None:
    """Process one chat turn: retrieve, stream/invoke graph, persist clean history.

    scope restricts retrieval to specific repo labels (None = all repos).
    If target_placeholder is given, the assistant response is streamed into it.
    """
    st.session_state.messages.append({"role": "user", "content": prompt})
    memory.append_message(session_id, "user", prompt)

    graph_messages = list(st.session_state.messages)
    rag_status = "skipped"
    if use_rag:
        context_text, rag_status = _retrieve_context(prompt, scope=scope)
        if context_text:
            if settings.enable_context_manager:
                from agent.context import ContextPurpose, get_context_manager
                bundle = get_context_manager().build_context(
                    prompt,
                    purpose=ContextPurpose.Chat,
                    run_id="",
                    session_id=session_id,
                    conversation=list(st.session_state.messages[:-1]),
                    retrieval_text=context_text,
                    retrieval_query=prompt,
                )
                graph_messages[-1] = {"role": "user", "content": bundle.assembled_prompt}
            else:
                graph_messages[-1] = {
                    "role": "user",
                    "content": (
                        "Use the following repository context to answer:\n\n"
                        f"{context_text}\n\n---\n\nQuestion: {prompt}"
                    ),
                }

    t0 = time.perf_counter()
    content = ""
    streamed = False
    result = None

    # The existing graph execution path, unchanged, factored into a closure so
    # the Run Manager can bracket it when ENABLE_RUN_MANAGER is on. The closure
    # mutates `content`, `streamed`, and `result` for the cost logic below.
    #
    # Stream tokens live into `target_placeholder` if one was supplied, else
    # fall back to a blocking invoke. Streaming uses graph.stream(stream_mode=
    # "messages"), which yields (message_chunk, metadata) tuples as tokens arrive.
    #
    # During a tool-calling loop the model produces MULTIPLE turns: intermediate
    # narration ("Let me search the repo…"), tool calls, tool results (file
    # contents!), then a FINAL answer turn. We must show ONLY the final answer:
    #   - never accumulate tool-role messages (those are raw file dumps), and
    #   - reset the accumulator whenever a tool result arrives, so narration and
    #     file contents from earlier in the loop don't prepend to the answer.
    def _engine() -> None:
        nonlocal content, streamed, result
        if target_placeholder is not None and hasattr(graph, "stream"):
            try:
                acc = ""
                saw_any = False
                for chunk, _meta in graph.stream(
                    {"messages": graph_messages, "correction_count": 0},
                    stream_mode="messages",
                ):
                    ctype = getattr(chunk, "type", None)
                    if isinstance(chunk, dict):
                        ctype = chunk.get("role", ctype)

                    # A tool result just came back → the model is about to produce
                    # a fresh turn. Discard everything streamed so far
                    # (narration/file dumps) and start clean.
                    if ctype == "tool":
                        acc = ""
                        continue

                    # Only accumulate genuine assistant TEXT (skip tool_use args).
                    if ctype in ("ai", "assistant", None):
                        piece = _content(chunk)
                        if piece:
                            acc += piece
                            saw_any = True
                            target_placeholder.markdown(acc + " ▌")

                if saw_any and acc.strip():
                    content = acc.strip()
                    target_placeholder.markdown(content)
                    streamed = True
            except Exception:
                content = ""

        if not streamed:
            try:
                result = graph.invoke({"messages": graph_messages, "correction_count": 0})
                returned_messages = result.get("messages", graph_messages)
                for m in reversed(returned_messages):
                    if _is_assistant_text(m):
                        content = _content(m)
                        break
                if not content:
                    content = _content(returned_messages[-1]) if returned_messages else ""
            except Exception as exc:
                content = f"Error: {exc}"
            if target_placeholder is not None:
                target_placeholder.markdown(content or "_(no response)_")

    # Flag off: run the engine directly (behavior unchanged).
    # ENABLE_PLANNER_STACK=true: PlannerStack owns transitions (requires RunManager).
    # ENABLE_RUN_MANAGER=true only: RunManager brackets, DefaultExecutionStrategy.
    if settings.enable_planner_stack and settings.enable_run_manager:
        from agent.planning import get_planner_stack
        from agent.run_manager import get_run_manager

        strategy = get_planner_stack().create_execution_strategy(
            prompt, correlation_id=session_id
        )
        get_run_manager().execute(
            "chat: " + prompt,
            executor=_engine,
            execution_strategy=strategy,
            session_id=session_id,
        )
    elif settings.enable_run_manager:
        from agent.run_manager import get_run_manager

        get_run_manager().execute(
            "chat: " + prompt, executor=_engine, session_id=session_id
        )
    else:
        _engine()

    latency = time.perf_counter() - t0

    # Compute cost. The non-streaming path returns state with cost_usd; the
    # streaming path doesn't expose usage, so estimate from text length
    # (~4 chars/token) as a best-effort figure.
    from utils.cost import cost_for_tokens
    turn_cost = 0.0
    if not streamed and isinstance(locals().get("result"), dict):
        turn_cost = result.get("cost_usd", 0.0) or 0.0
    if turn_cost == 0.0:
        # Estimate: input = full prompt context, output = response text
        in_est = sum(len(str(_content(m))) for m in graph_messages) // 4
        out_est = len(content) // 4
        turn_cost = cost_for_tokens(settings.anthropic_model, in_est, out_est)

    st.session_state.messages.append(
        {"role": "assistant", "content": content, "_rag": rag_status}
    )
    memory.append_message(session_id, "assistant", content)
    history.record(
        "chat", prompt, settings.anthropic_model,
        cost_usd=turn_cost,
        latency_s=latency, prompt_version=settings.prompt_version,
        metadata={"rag": rag_status},
    )
    st.session_state.turn_count += 1
    st.session_state.total_latency += latency


# ══ Chat ══════════════════════════════════════════════════════════════════════
with tab_chat:
    memory = MemoryStore()

    if st.session_state.get("_loaded_session") != session_id:
        st.session_state.messages = memory.load_messages(session_id)
        st.session_state._loaded_session = session_id

    # The RAG toggle goes ABOVE the history. Recompute index existence live so
    # it enables as soon as a repo is indexed (no restart needed).
    index_exists = _STORE_PATH.exists()
    indexed_repos = list(load_all_summaries(_INDEX_DIR).keys()) if index_exists else []

    rag_col, scope_col = st.columns([1, 2])
    with rag_col:
        use_rag = st.checkbox(
            "Use indexed repository context",
            value=st.session_state.get("_use_rag", index_exists),
            disabled=not index_exists,
            key="_use_rag",
            help="Search across the repos selected on the right."
            if index_exists else "No index found. Index a repo in the Repository tab first.",
        )
    with scope_col:
        # Multi-select which repos to search. Empty selection = ALL repos.
        scope = st.multiselect(
            "Repos to search (leave empty for all)",
            options=indexed_repos,
            default=[],
            disabled=not (index_exists and use_rag),
            help="Pick one or more repos, or leave empty to search everything. "
                 "Select two to ask comparison questions.",
        )
    active_scope = scope or None  # None means all

    # Message history lives in a fixed-height SCROLL CONTAINER. New turns append
    # to the bottom of this container, and the input box sits directly below it —
    # giving correct chat order even though we're inside a tab (where st.chat_input
    # cannot float to the true viewport bottom).
    history_box = st.container(height=460)
    with history_box:
        for msg in st.session_state.messages:
            role = _normalize_role(msg)
            text = _content(msg)
            if not text:
                continue
            with st.chat_message(role):
                # Show the RAG badge for assistant turns that used retrieval
                rag = msg.get("_rag") if isinstance(msg, dict) else None
                if rag == "summary":
                    st.caption("📘 repo summary")
                elif rag == "author":
                    st.caption("👤 repo authorship (metadata)")
                elif rag == "chunks":
                    st.caption("🔎 indexed code chunks")
                st.markdown(text)

    # Input box AFTER the history container → always rendered below it.
    if prompt := st.chat_input("Ask for code, fixes, or explanations"):
        # Render the new user + assistant turns INSIDE the scroll container so
        # they appear at the bottom of the chat history, in order.
        with history_box:
            st.chat_message("user").markdown(prompt)
            with st.chat_message("assistant"):
                stream_placeholder = st.empty()
                _run_chat_turn(prompt, use_rag, target_placeholder=stream_placeholder,
                               scope=active_scope)
        _refresh_stats()


# ══ Repository ════════════════════════════════════════════════════════════════
with tab_repo:
    st.caption("Index multiple repositories. Chat can search across all of them or a selected subset.")
    repo_url = st.text_input("GitHub repository URL", placeholder="https://github.com/owner/repo")
    repo_url = (repo_url or "").strip()
    col_idx, col_q = st.columns([1, 2])
    with col_idx:
        if st.button("Add to index", type="primary") and repo_url:
            with st.spinner("Cloning and indexing…"):
                try:
                    store = add_repo_to_index(repo_url, index_dir=str(_INDEX_DIR))
                    st.success(f"Indexed {repo_label(repo_url)} — store now holds {store.size()} chunks")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Failed: {exc}")
    with col_q:
        query = st.text_input("Search indexed context (all repos)")
        if query and _STORE_PATH.exists():
            from retrieval.store import VectorStore
            store = VectorStore.load(str(_STORE_PATH))
            for chunk in store.search(query):
                label = getattr(chunk, "repo", "?")
                with st.expander(f"[{label}] {chunk.file_path}  {chunk.start_line}–{chunk.end_line}"):
                    st.code(chunk.text, language=chunk.language)

    # ── Indexed repositories list with per-repo delete ────────────────────────
    st.divider()
    st.subheader("Indexed repositories")
    manifest = load_manifest(_INDEX_DIR)
    repos = manifest.get("repos", {})
    if not repos:
        st.info("No repositories indexed yet. Add one above.")
    else:
        total_chunks = sum(r.get("chunks", 0) for r in repos.values())
        st.caption(f"{len(repos)} repos · {total_chunks} total chunks")
        for label, meta in sorted(repos.items()):
            c1, c2, c3 = st.columns([3, 1, 1])
            c1.markdown(f"**{label}**  \n`{meta.get('url', '')}`")
            c2.metric("chunks", meta.get("chunks", 0))
            if c3.button("🗑 Remove", key=f"rm_{label}"):
                with st.spinner(f"Removing {label}…"):
                    remove_repo_from_index(label, index_dir=str(_INDEX_DIR))
                    st.rerun()


# ══ Review ════════════════════════════════════════════════════════════════════
with tab_review:
    code_input = st.text_area("Paste code to review", height=240)
    lang = st.selectbox("Language", ["python", "javascript", "typescript", "diff"])
    ctx = st.text_input("Context (optional)")
    run_tdd = st.checkbox("Run TDD loop (generate → sandbox → fix)")

    if st.button("Review and generate tests", type="primary") and code_input:
        reviewer, generator = Reviewer(), TestGenerator()
        t0 = time.perf_counter()
        with st.spinner("Reviewing…"):
            review = reviewer.review(code_input, lang, context=ctx)
        left, right = st.columns(2)
        with left:
            st.subheader("Review")
            c1, c2 = st.columns(2)
            c1.metric("Score", f"{review.score}/10")
            c2.metric("Risk", review.risk.upper())
            st.write(review.summary)
            for issue in review.issues:
                icon = {"error": "🔴", "warning": "🟡", "info": "🔵"}.get(issue.severity, "⚪")
                st.markdown(f"{icon} **L{issue.line}** — {issue.message}  \n_{issue.suggestion}_")
            if review.metrics:
                m = review.metrics
                mc1, mc2, mc3 = st.columns(3)
                mc1.metric("LOC", m.loc)
                mc2.metric("Avg cx", m.avg_complexity)
                mc3.metric("Maintainability", f"{m.maintainability_index:.0f}")
        with right:
            st.subheader("Tests")
            tdd_passed = None
            if run_tdd:
                with st.spinner("TDD loop…"):
                    tdd = generator.generate_and_run(code_input, language=lang)
                tdd_passed = tdd.passed
                st.caption("✅ Passed" if tdd.passed else f"❌ Failed ({tdd.iterations_taken} iters)")
                st.code(tdd.tests_code, language="python")
                if tdd.final_code != code_input:
                    st.subheader("Fixed code")
                    st.code(tdd.final_code, language=lang)
            else:
                st.code(generator.generate(code_input, lang), language="python")
        review_cost = getattr(reviewer, "last_cost", 0.0)
        gen_cost = getattr(generator, "total_cost", 0.0)
        history.record("review", code_input[:200], settings.anthropic_model,
                       cost_usd=review_cost + gen_cost,
                       latency_s=time.perf_counter() - t0, test_passed=tdd_passed,
                       prompt_version=settings.prompt_version)


# ══ Evals ═════════════════════════════════════════════════════════════════════
with tab_evals:
    st.subheader("HumanEval report")
    results_file = _PROJECT_ROOT / "evals" / "results" / "latest.json"
    chart_file = _PROJECT_ROOT / "evals" / "results" / "report_chart.png"
    md_file = _PROJECT_ROOT / "evals" / "results" / "report.md"

    col_run, col_n = st.columns([1, 1])
    with col_n:
        n_problems = st.slider("Problems", 5, 20, 5)
    with col_run:
        if st.button("Run eval", type="primary"):
            with st.spinner(f"Running {n_problems} HumanEval problems…"):
                import asyncio
                from evals.humaneval_runner import run_eval
                from evals.report import generate
                try:
                    asyncio.run(run_eval(num_problems=n_problems))
                    if results_file.exists():
                        generate(results_file)
                    st.success("Eval complete")
                except Exception as exc:
                    st.error(f"Eval failed: {exc}")

    if md_file.exists():
        st.markdown(md_file.read_text(encoding="utf-8"))
    if chart_file.exists() and chart_file.stat().st_size > 0:
        st.image(str(chart_file))
    if not md_file.exists():
        st.info("No report yet. Run an eval above or `make eval`.")


# ══ Runs dashboard ════════════════════════════════════════════════════════════
with tab_runs:
    st.subheader("Run history")
    stats = history.stats()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total runs", stats["total_runs"])
    c2.metric("Total cost", f"${stats['total_cost_usd']:.4f}")
    c3.metric("Avg latency", f"{stats['avg_latency_s']:.1f}s")
    c4.metric("Pass rate", f"{stats['pass_rate']:.0%}" if stats["pass_rate"] is not None else "—")

    if stats["by_kind"]:
        st.caption("Runs by type")
        st.bar_chart(stats["by_kind"])

    kind_filter = st.selectbox("Filter", ["all", "chat", "review", "eval", "patch", "pr_review"])
    runs = history.list_runs(None if kind_filter == "all" else kind_filter, limit=100)
    if runs:
        st.dataframe(
            [
                {
                    "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(r.created_at)),
                    "kind": r.kind,
                    "model": r.model,
                    "prompt": r.prompt[:60],
                    "cost": f"${r.cost_usd:.4f}",
                    "latency": f"{r.latency_s:.1f}s",
                    "test": "✅" if r.test_passed else "❌" if r.test_passed is False else "—",
                }
                for r in runs
            ],
            use_container_width=True,
        )
    else:
        st.info("No runs recorded yet.")


# ══ Files (editing mode) ══════════════════════════════════════════════════════
with tab_files:
    st.subheader("Project file editor")
    ws_root = st.text_input("Workspace root", value="workspace_demo")
    ws = Workspace(ws_root)

    col_tree, col_edit = st.columns([1, 2])
    with col_tree:
        st.caption("Files")
        tree = ws.file_tree()
        selected = st.selectbox("Open file", ["—"] + tree) if tree else None
        new_name = st.text_input("Or new file path", placeholder="src/example.py")

    with col_edit:
        target = new_name or (selected if selected and selected != "—" else "")
        if target:
            current = ws.read(target)
            edited = st.text_area("Content", value=current, height=320, key=f"edit_{target}")

            change = ws.propose_write(target, edited)
            added, removed = change.stat()
            st.caption(f"Pending: +{added} −{removed} lines")
            if change.diff():
                with st.expander("Preview diff"):
                    st.code(change.diff(), language="diff")

            run_after = st.checkbox("Run tests after writing", value=True)
            if st.button("Apply change", type="primary"):
                proposal = ws.propose_patch({target: edited}, summary=f"Edit {target}")
                t0 = time.perf_counter()
                if run_after:
                    result, written, rolled = apply_patch_and_test(ws, proposal)
                    if result.passed:
                        st.success(f"{result.summary} — wrote {', '.join(written)}")
                    elif rolled:
                        st.error(f"{result.summary} — changes rolled back")
                        st.code(result.stdout[-1500:] or result.stderr[-1500:])
                    history.record("patch", f"Edit {target}", settings.anthropic_model,
                                   latency_s=time.perf_counter() - t0, test_passed=result.passed)
                else:
                    ws.apply(proposal)
                    ws.clear_backups()
                    st.success(f"Wrote {target} (tests skipped)")
                    history.record("patch", f"Edit {target}", settings.anthropic_model,
                                   latency_s=time.perf_counter() - t0)
        else:
            st.info("Select a file or enter a new path to begin editing.")


# ══ PR Bot ════════════════════════════════════════════════════════════════════
with tab_pr:
    st.subheader("GitHub PR review bot")
    repo_name = st.text_input("Repository", placeholder="owner/repo")
    pr_num = st.number_input("PR number", min_value=1, step=1, value=1)
    cols = st.columns(3)
    suggest = cols[0].checkbox("Suggest patches")
    do_post = cols[1].checkbox("Post comment to GitHub")

    if st.button("Review PR", type="primary") and repo_name:
        if do_post:
            st.warning("This will post a public comment on the PR.")
        bot = PRReviewBot()
        t0 = time.perf_counter()
        with st.spinner("Fetching and reviewing PR…"):
            try:
                result = bot.run(repo_name, int(pr_num),
                                 suggest_patches=suggest, post=do_post)
                c1, c2, c3 = st.columns(3)
                c1.metric("Files", len(result.files))
                c2.metric("Avg score", f"{result.avg_score}/10")
                c3.metric("Risk", result.overall_risk.upper())
                if result.posted:
                    st.success(f"Comment posted: {result.comment_url}")
                st.markdown("### Comment preview")
                st.markdown(result.comment_body)
                history.record("pr_review", f"{repo_name}#{pr_num}", settings.anthropic_model,
                               cost_usd=getattr(result, "cost_usd", 0.0),
                               latency_s=time.perf_counter() - t0,
                               metadata={"posted": result.posted})
            except Exception as exc:
                st.error(f"PR review failed: {exc}")


# ══ Historian ════════════════════════════════════════════════════════════════
with tab_historian:
    st.subheader("Development Historian")
    st.caption("Passive observer of coding activity — records events, never edits code.")

    hist_tabs = st.tabs(["Timeline", "Summary", "Why Changed", "Resume", "Progress"])

    with hist_tabs[0]:
        tl_limit = st.slider("Max events", 10, 100, 30, key="tl_limit")
        tl = historian.timeline(session_id=session_id, limit=tl_limit)
        if tl:
            st.dataframe(
                [
                    {
                        "time": time.strftime("%H:%M:%S", time.localtime(e["timestamp"])),
                        "event": e["event_type"],
                        "tool": e["tool_name"],
                        "details": json.dumps(e["metadata"], default=str)[:120],
                    }
                    for e in tl
                ],
                use_container_width=True,
            )
        else:
            st.info("No events recorded yet for this session.")

    with hist_tabs[1]:
        summary_text = historian.get_summary(session_id=session_id)
        st.text(summary_text)

    with hist_tabs[2]:
        file_query = st.text_input("File path", placeholder="auth.py", key="why_file")
        if file_query:
            result = historian.why_changed(file_query, session_id=session_id)
            st.text(result)

    with hist_tabs[3]:
        resume_data = historian.resume(session_id)
        st.metric("Total events", resume_data["total_events"])
        if resume_data["modified_files"]:
            st.write("**Modified files:**", ", ".join(resume_data["modified_files"]))
        if resume_data["open_issues"]:
            st.write("**Open issues:**")
            for issue in resume_data["open_issues"]:
                st.write(f"- {issue}")
        st.text(resume_data["summary"])

    with hist_tabs[4]:
        progress = historian.feature_progress(session_id)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Files modified", len(progress["files_modified"]))
        c2.metric("Tests passed", progress["tests_passed"])
        c3.metric("Tests failed", progress["tests_failed"])
        c4.metric("Errors", progress["errors"])
        mc1, mc2 = st.columns(2)
        mc1.metric("Searches", progress["searches"])
        mc2.metric("Reviews", progress["reviews"])


# ══ Help ══════════════════════════════════════════════════════════════════════
with tab_help:
    st.subheader("What each tab does")
    st.caption(
        "Mini Claude Code is a coding-agent workbench. Index GitHub repos, then "
        "chat with them, review code, run evals, edit files under test, and review PRs."
    )

    with st.expander("💬 Chat — ask questions about your indexed repositories", expanded=True):
        st.markdown(
            "- Ask about code, architecture, or specific files across the repositories you've indexed.\n"
            "- **Use indexed repository context**: when on, answers are grounded in the indexed code "
            "(retrieval-augmented). When off, you get general model knowledge only.\n"
            "- **Repos to search**: pick one or more repos to scope the search, or leave empty to search "
            "all of them. Select two to ask comparison questions (e.g. *how does Flask differ from Starlette?*).\n"
            "- The model can call tools to read files and list directories, so you can ask "
            "*what does scripts/build contain?* or *list the files in the lib folder*.\n"
            "- Badges show how an answer was sourced: 📘 repo summary, 👤 authorship, 🔎 indexed code chunks."
        )

    with st.expander("📂 Repository — index and manage repositories"):
        st.markdown(
            "- Paste a GitHub URL and click **Add to index** to clone, chunk, and embed a repository.\n"
            "- Multiple repos accumulate in a shared index — adding one doesn't remove the others.\n"
            "- **Search indexed context** runs a quick semantic search across everything indexed.\n"
            "- The **Indexed repositories** list shows each repo with its chunk count and a 🗑 Remove button.\n"
            "- Re-adding a repo refreshes it in place (no duplicates)."
        )

    with st.expander("🔍 Review — get an AI code review with optional tests"):
        st.markdown(
            "- Paste code, pick its language, and click **Review and generate tests**.\n"
            "- You get a score out of 10, a risk level, specific issues with line numbers and suggestions, "
            "and (for Python) static metrics like complexity and maintainability.\n"
            "- **Run TDD loop**: generates pytest tests, runs them in a sandbox, and if they fail, "
            "attempts to fix the code automatically and re-run — a generate → test → fix cycle.\n"
            "- Use the **Context** box to tell the reviewer what the code is meant to do; it makes reviews sharper."
        )

    with st.expander("📊 Evals — measure model performance on HumanEval"):
        st.markdown(
            "- Runs a set of HumanEval coding problems and reports a pass rate with a chart.\n"
            "- Use the slider to choose how many problems to run (more = slower but more representative).\n"
            "- Results are saved, so the report stays visible until you run a new eval.\n"
            "- Useful for benchmarking the configured model or comparing prompt versions."
        )

    with st.expander("📈 Runs — dashboard of everything you've done"):
        st.markdown(
            "- Every chat, review, eval, file edit, and PR review is logged here.\n"
            "- Top metrics: total runs, total cost (USD), average latency, and test pass rate.\n"
            "- Filter by run type and inspect each run's model, cost, latency, and test result.\n"
            "- **Note on cost**: file edits in the Files tab show $0 because they don't call the model — "
            "they only run your manual edit through the sandbox."
        )

    with st.expander("📝 Files — edit code safely under test"):
        st.markdown(
            "- A workspace editor that pairs every save with a test run.\n"
            "- Pick a file or enter a new path, edit the content, and preview the exact diff before applying.\n"
            "- **Run tests after writing**: if the tests pass, the change is kept; if they fail, the change is "
            "**automatically rolled back** so your file is never left broken.\n"
            "- The test runner uses pytest, so target files should have `test_*` functions to exercise. "
            "Non-Python files will report no tests."
        )

    with st.expander("🤖 PR Bot — review a GitHub pull request"):
        st.markdown(
            "- Enter `owner/repo` and a PR number to fetch the PR and review each changed file.\n"
            "- You get per-file scores, an overall risk level, and a full comment preview.\n"
            "- **Suggest patches**: also generates concrete improvement suggestions per file.\n"
            "- **Post comment to GitHub**: ⚠️ actually posts the review as a public PR comment. Leave it OFF "
            "to preview safely; only turn it on for repos you own or maintain.\n"
            "- Requires a `GITHUB_TOKEN` environment variable. The top-line risk reflects the highest-risk "
            "file — scan the per-file breakdown to see what drove it."
        )

    st.divider()
    st.subheader("Typical workflow")
    st.markdown(
        "1. **Repository** → add one or more GitHub repos.\n"
        "2. **Chat** → turn on indexed context, optionally scope to specific repos, and ask away.\n"
        "3. **Review / Files** → get reviews or edit code under test.\n"
        "4. **PR Bot** → review pull requests (preview first, post only when ready).\n"
        "5. **Runs** → check cost, latency, and history of everything."
    )
    st.caption(
        "Tip: scope the Chat repo selector to a single repo for focused answers, or select two to compare them."
    )