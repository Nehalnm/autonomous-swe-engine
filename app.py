import shutil
import time
import streamlit as st

from agents.graph import stream_autonomous_swe_pipeline
from config import GITHUB_TOKEN
from sandbox.git_manager import _remove_readonly
from sandbox.issue_fetcher import fetch_github_issue
from sandbox.presets import PRESET_SCENARIOS, build_preset_repo

st.set_page_config(
    page_title="Autonomous SWE Engine",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Product styling. Streamlit's theme colors are configured in .streamlit/config.toml.
st.markdown(
    """
    <style>
    .block-container { padding-top: 3rem; padding-bottom: 3rem; max-width: 1220px; }
    h1, h2, h3 { letter-spacing: -0.025em; color: #29252b; }
    .ase-topbar { padding: .15rem 0 .15rem; }
    .ase-topbar [data-testid="stSegmentedControl"] { justify-content: flex-end; }
    .ase-brand { display: flex; align-items: center; gap: .65rem; color: #29252b; }
    .ase-brand-mark { display: grid; place-items: center; width: 2.2rem; height: 2.2rem; border-radius: 9px; background: #d83e5b; color: white; font-weight: 800; font-size: .76rem; letter-spacing: -.03em; }
    .ase-brand-name { display: block; font-weight: 750; font-size: .95rem; line-height: 1.15; }
    .ase-brand-sub { display: block; color: #847b80; font-size: .68rem; margin-top: .12rem; }
    .ase-intro { padding: .1rem 0 1.2rem; }
    .ase-kicker, .ase-panel-label { color: #b23a52; font-size: .69rem; font-weight: 750; letter-spacing: .11em; text-transform: uppercase; }
    .ase-intro h1 { font-size: clamp(2rem, 4vw, 2.8rem); line-height: 1.08; margin: .45rem 0 .45rem; }
    .ase-intro p { color: #716970; font-size: .98rem; max-width: 760px; line-height: 1.5; margin: 0; }
    div[data-testid="stVerticalBlockBorderWrapper"] { border-color: #e8dfd7; border-radius: 15px; background: #fffdfa; }
    div[data-testid="stMetric"] { background: #fffdfa; border: 1px solid #e8dfd7; border-radius: 12px; padding: .75rem .9rem; }
    div[data-testid="stMetricValue"] { font-size: 1.35rem; font-weight: 700; color: #302a30; }
    .stTabs [data-baseweb="tab-list"] { gap: .45rem; border-bottom-color: #e8dfd7; }
    .stTabs [data-baseweb="tab"] { border-radius: 8px 8px 0 0; padding: .55rem .8rem; }
    .stButton > button[kind="primary"] { min-height: 3rem; border-radius: 10px; font-weight: 700; box-shadow: none; }
    .stTextInput input, .stTextArea textarea { border-radius: 9px; background: #fffefa; }
    div[data-testid="stCaptionContainer"], div[data-testid="stCaptionContainer"] p { color: #71666d !important; opacity: 1; }
    .ase-plan-row { display: grid; grid-template-columns: 1.65rem 1fr; gap: .5rem; align-items: start; padding: .42rem 0; border-bottom: 1px solid #f0e9e2; color: #746a70; font-size: .8rem; }
    .ase-plan-row:last-child { border-bottom: 0; }
    .ase-plan-index { color: #bd4059; font: 700 .68rem ui-monospace, monospace; padding-top: .1rem; }
    .ase-plan-row strong { display: block; color: #332d33; font-size: .82rem; margin-bottom: .08rem; }
    .ase-plan-row span { display: block; line-height: 1.4; }
    @media (max-width: 760px) {
      .block-container { padding: 1rem .85rem 2rem; }
      .ase-intro p { font-size: .92rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def render_pipeline_diagram(active_stage: str, passed: bool = False) -> str:
    """Renders a horizontal LangGraph state machine highlighting the active node."""
    stages = [
        ("localize", "1. AST Explorer\\n& Blast Radius"),
        ("generate_candidates", "2. Dual-Patcher\\nTournament (A vs B)"),
        ("evaluate_candidates", "3. Guardrail &\\nPytest Judge"),
        ("finished", "4. Verified Patch\\n& Draft PR"),
    ]
    dot = [
        "digraph Pipeline {",
        "  rankdir=LR;",
        '  bgcolor="transparent";',
        '  node [shape=box, style="rounded,filled", fontname="Inter,Arial", fontsize=11, margin="0.18,0.10", penwidth=1.5];',
        '  edge [color="#64748b", penwidth=1.4];',
    ]
    for key, label in stages:
        if active_stage == "finished" and key == "finished":
            fill = "#e3f2e4" if passed else "#f9e1e4"
            border = "#568e60" if passed else "#c64d62"
            font = "#315d39" if passed else "#81283c"
        elif key == active_stage:
            fill = "#f8dfe4"
            border = "#d83e5b"
            font = "#7e263b"
        else:
            fill = "#fffdfa"
            border = "#e3d9d0"
            font = "#625960"
        dot.append(f'  "{key}" [label="{label}", fillcolor="{fill}", color="{border}", fontcolor="{font}"];')

    dot.append('  "localize" -> "generate_candidates";')
    dot.append('  "generate_candidates" -> "evaluate_candidates";')
    dot.append('  "evaluate_candidates" -> "generate_candidates" [label=" self-heal", style=dashed, fontsize=9, fontcolor="#64748b"];')
    dot.append('  "evaluate_candidates" -> "finished";')
    dot.append("}")
    return "\n".join(dot)


def render_ast_graph(edges: list, target_symbols: list) -> str:
    """Renders a color-coded AST call graph highlighting target symbols vs callers."""
    dot = [
        "digraph AST {",
        "  rankdir=LR;",
        '  bgcolor="transparent";',
        '  node [shape=box, style="rounded,filled", fontname="Inter,Arial", fontsize=11, margin="0.16,0.08"];',
        '  edge [color="#64748b", penwidth=1.3];',
    ]
    nodes = set()
    for src, dst in edges:
        nodes.add(src)
        nodes.add(dst)

    for node in sorted(nodes):
        sym = node.split("::")[-1]
        if sym in target_symbols:
            dot.append(f'  "{node}" [fillcolor="#fee2e2", color="#dc2626", fontcolor="#7f1d1d"];')
        else:
            dot.append(f'  "{node}" [fillcolor="#e0f2fe", color="#0284c7", fontcolor="#0c4a6e"];')

    for src, dst in edges:
        dot.append(f'  "{src}" -> "{dst}";')
    dot.append("}")
    return "\n".join(dot)


# --- Product header and source navigation ---
brand_col, source_col = st.columns([1.05, 1.25], vertical_alignment="center")
with brand_col:
    st.markdown(
        '<div class="ase-topbar"><div class="ase-brand"><span class="ase-brand-mark">SWE</span><div><span class="ase-brand-name">Autonomous SWE Engine</span><span class="ase-brand-sub">Repository repair workspace</span></div></div></div>',
        unsafe_allow_html=True,
    )
with source_col:
    source_mode = st.segmented_control(
        "Start with",
        options=["Benchmark Presets", "GitHub Repository / Issue URL"],
        default="Benchmark Presets",
        label_visibility="collapsed",
    )

st.markdown(
    """
    <section class="ase-intro">
      <div class="ase-kicker">Repository repair</div>
      <h1>Fix an issue. Verify the patch.</h1>
      <p>Choose an example or bring a GitHub issue. The engine maps the affected code, proposes fixes, and checks them against the repository.</p>
    </section>
    """,
    unsafe_allow_html=True,
)

repo_url = ""
issue_desc = ""
selected_preset = None

request_col, plan_col = st.columns([1.65, 1], gap="large")

with request_col:
    with st.container(border=True):
        st.markdown('<div class="ase-panel-label">Repair request</div>', unsafe_allow_html=True)
        if source_mode == "Benchmark Presets":
            selected_preset = st.selectbox(
                "Engineering scenario",
                options=list(PRESET_SCENARIOS.keys()),
            )
            scenario = PRESET_SCENARIOS[selected_preset]
            st.caption(f"Scenario focus: {scenario['tag']}")
            issue_desc = st.text_area(
                "Problem statement",
                value=scenario["issue"],
                height=135,
                help="This description guides repository exploration and patch generation.",
            )
            repo_url = "PRESET_SANDBOX"
        else:
            col_url, col_fetch = st.columns([4, 1], vertical_alignment="bottom")
            with col_url:
                raw_url = st.text_input(
                    "GitHub repository or issue URL",
                    value=st.session_state.get("fetched_repo_url", ""),
                    placeholder="github.com/owner/repository or issue URL",
                )
            with col_fetch:
                fetch_clicked = st.button(
                    "Fetch issue",
                    width="stretch",
                    disabled="/issues/" not in raw_url,
                )

            if fetch_clicked and "/issues/" in raw_url:
                with st.spinner("Fetching GitHub issue…"):
                    ok, parsed_repo, fetched_text, msg = fetch_github_issue(raw_url, GITHUB_TOKEN)
                    if ok:
                        st.session_state["fetched_repo_url"] = parsed_repo
                        st.session_state["fetched_issue_text"] = fetched_text
                        st.toast(msg, icon="✅")
                        st.rerun()
                    else:
                        st.error(msg)

            repo_url = raw_url.split("/issues/")[0] if "/issues/" in raw_url else raw_url
            issue_desc = st.text_area(
                "Issue or bug description",
                value=st.session_state.get("fetched_issue_text", ""),
                height=145,
                placeholder="Describe the behavior to fix, or fetch an issue from GitHub.",
            )

with plan_col:
    with st.container(border=True):
        st.markdown('<div class="ase-panel-label">Run plan</div>', unsafe_allow_html=True)
        st.markdown(
            """
            <div class="ase-plan-row"><b class="ase-plan-index">01</b><span><strong>Map the code</strong>Find the issue's target symbols and nearby callers.</span></div>
            <div class="ase-plan-row"><b class="ase-plan-index">02</b><span><strong>Try two fixes</strong>Compare distinct patch strategies for the same issue.</span></div>
            <div class="ase-plan-row"><b class="ase-plan-index">03</b><span><strong>Run the checks</strong>Keep a patch only when guardrails and tests pass.</span></div>
            """,
            unsafe_allow_html=True,
        )
        max_iters = st.slider("Maximum repair attempts", 1, 5, 3)
        auto_pr = st.checkbox(
            "Open a GitHub draft PR after verification",
            value=False,
            disabled=(source_mode == "Benchmark Presets"),
        )
        st.caption("Tests run in a temporary Git workspace with the app's OS permissions; they are not process-isolated.")
        run_btn = st.button("Start repair", type="primary", width="stretch")
        if auto_pr:
            st.caption("A remote branch and draft PR will be created only after a verified patch is ready.")
        else:
            st.caption("No remote branch is pushed with draft PR creation turned off.")

# --- Live Streaming Pipeline Execution ---
if run_btn:
    if not repo_url.strip() or not issue_desc.strip():
        st.warning("Please provide a valid repository/preset and issue description.")
        st.stop()

    preset_dir = None
    target_url = repo_url.strip()
    start_time = time.perf_counter()

    st.markdown("### Repair run")
    run_status = st.status("Preparing the temporary workspace…", expanded=True)
    progress_slot = st.empty()
    pipeline_slot = st.empty()
    live_log_slot = st.empty()
    result = {}
    stage_progress = {
        "localize": (0.08, "Preparing repository map"),
        "generate_candidates": (0.34, "Generating competing fixes"),
        "evaluate_candidates": (0.72, "Checking guardrails and running pytest"),
        "complete": (0.94, "Finishing verification"),
        "finished": (1.0, "Repair run complete"),
    }

    try:
        if source_mode == "Benchmark Presets" and selected_preset:
            preset_dir = build_preset_repo(selected_preset)
            target_url = str(preset_dir)

        for stage, state in stream_autonomous_swe_pipeline(
            repo_url=target_url,
            issue_description=issue_desc.strip(),
            auto_create_pr=auto_pr,
            max_iterations=max_iters,
        ):
            result = state
            progress_value, progress_label = stage_progress.get(stage, (0.08, "Starting repair run"))
            attempt = state.get("iteration", 0)
            if attempt:
                progress_label += f" · attempt {attempt} of {max_iters}"
            progress_slot.progress(progress_value, text=progress_label)
            run_status.update(
                label=progress_label,
                state="complete" if stage == "finished" and state.get("test_passed") else "error" if stage == "finished" else "running",
                expanded=stage != "finished",
            )
            pipeline_slot.graphviz_chart(
                render_pipeline_diagram(stage, passed=state.get("test_passed", False)),
                width="stretch",
            )
            if state.get("execution_logs"):
                live_log_slot.caption(state["execution_logs"][-1])

        elapsed = round(time.perf_counter() - start_time, 1)
        live_log_slot.empty()
        progress_slot.progress(1.0, text="Verification complete" if result.get("test_passed") else "Run finished without a verified patch")

        # --- Result summary ---
        st.markdown("### Verification result")
        if result.get("test_passed"):
            st.success("A candidate passed the configured guardrails and repository test suite.")
        else:
            st.error("No candidate passed verification within the configured attempt limit.")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Verification", "PASSED ✅" if result.get("test_passed") else "FAILED ❌")
        winner_name = result["best_patch"].strategy_name.split("(")[0].strip() if result.get("best_patch") else "None"
        m2.metric("Winning Agent", winner_name)
        m3.metric("Heal Attempts", f"{result.get('iteration', 1)} / {max_iters}")
        m4.metric("Latency", f"{elapsed}s")

        if source_mode != "Benchmark Presets":
            st.caption(f"**GitHub Publisher:** {result.get('pr_status', 'N/A')}")

        # --- Evidence and artifacts ---
        t_patch, t_trace, t_graph, t_compare = st.tabs(
            ["Verified patch", "Run log", "Repository map", "Candidate comparison"]
        )

        with t_patch:
            if result.get("best_patch"):
                best = result["best_patch"]
                st.markdown(f"**Winning Strategy:** `{best.strategy_name}` — {best.explanation}")
                st.code(result.get("best_diff", ""), language="diff")

                col_dl, col_pr = st.columns([1, 2])
                with col_dl:
                    st.download_button(
                        "Download verified patch",
                        data=result.get("best_diff", ""),
                        file_name="verified_fix.patch",
                        mime="text/plain",
                        width="stretch",
                    )
                with col_pr:
                    with st.expander("📋 Copy-Ready GitHub PR Description"):
                        pr_md = (
                            f"### Autonomous Verified Fix (`{best.strategy_name}`)\n"
                            f"{best.explanation}\n\n"
                            f"**Verification:** Patch syntax and diff checks passed; pytest passed in the temporary Git workspace. "
                            f"Repository tests run with the app's OS permissions, without process isolation."
                        )
                        st.code(pr_md, language="markdown")
            else:
                st.error("No candidate passed all guardrails within the iteration limit.")
                st.code(result.get("last_error_trace", ""), language="text")

        with t_trace:
            for log in result.get("execution_logs", []):
                if "Blocked by Guardrails" in log or "FAILED" in log:
                    st.error(log)
                elif "PASSED" in log or "🏆" in log:
                    st.success(log)
                else:
                    st.write(log)

        with t_graph:
            edges = result.get("ast_edges", [])
            loc = result.get("localization")
            target_syms = loc.target_symbols if loc else []
            if edges:
                st.caption("Red marks localized targets. Blue marks connected callers and callees.")
                st.graphviz_chart(
                    render_ast_graph(edges, target_syms),
                    width="stretch",
                    alt="Repository call graph showing localized targets and their connected symbols",
                )
            else:
                st.info("No cross-file function call edges detected in this repository.")
            st.code(result.get("blast_radius_context", ""), language="text")

        with t_compare:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("#### 🩺 Candidate A (Surgical)")
                if result.get("candidate_a"):
                    st.caption(result["candidate_a"].explanation)
                    for e in result["candidate_a"].edits:
                        st.code(e.replace_block, language="python")
            with c2:
                st.markdown("#### 🛡️ Candidate B (Defensive)")
                if result.get("candidate_b"):
                    st.caption(result["candidate_b"].explanation)
                    for e in result["candidate_b"].edits:
                        st.code(e.replace_block, language="python")

    except Exception:
        run_status.update(
            label="Run stopped before verification completed",
            state="error",
            expanded=False,
        )
        st.error("The repair run could not finish. Check the app logs, then retry the issue.")

    finally:
        if preset_dir and preset_dir.exists():
            shutil.rmtree(preset_dir, onerror=_remove_readonly)

