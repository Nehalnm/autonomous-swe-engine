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

# Engineering workbench styling. Streamlit's theme colors are configured in .streamlit/config.toml.
st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; padding-bottom: 3rem; max-width: 1160px; }
    h1, h2, h3 { letter-spacing: -0.035em; }
    .ase-hero { padding: .4rem 0 1.1rem; }
    .ase-kicker { display: flex; align-items: center; gap: .55rem; color: #8fa7ca; font-size: .73rem; font-weight: 700; letter-spacing: .13em; text-transform: uppercase; }
    .ase-kicker-dot { width: .48rem; height: .48rem; border-radius: 50%; background: #42d6bd; box-shadow: 0 0 14px #42d6bd88; }
    .ase-hero h1 { font-size: clamp(2.35rem, 5vw, 3.6rem); line-height: 1.03; margin: .85rem 0 .75rem; max-width: 850px; }
    .ase-hero h1 span { color: #71a7ff; }
    .ase-hero p { color: #aab8cf; font-size: 1.05rem; max-width: 760px; line-height: 1.55; margin: 0; }
    .ase-flow { display: grid; grid-template-columns: repeat(3, 1fr); gap: .8rem; margin: .7rem 0 1.4rem; }
    .ase-flow-step { display: flex; gap: .75rem; align-items: center; border: 1px solid #293750; border-radius: 14px; padding: .8rem .95rem; background: linear-gradient(145deg, #151f33, #101827); }
    .ase-flow-number { display: grid; place-items: center; flex: 0 0 2rem; height: 2rem; border-radius: 9px; color: #a9c9ff; background: #233b5e; font-size: .78rem; font-weight: 750; }
    .ase-flow-step strong { display: block; font-size: .91rem; }
    .ase-flow-step small { display: block; color: #93a4bf; font-size: .75rem; margin-top: .08rem; }
    div[data-testid="stVerticalBlockBorderWrapper"] { border-color: #2a3850; border-radius: 16px; }
    div[data-testid="stMetric"] { background: #121c2d; border: 1px solid #293750; border-radius: 14px; padding: .85rem 1rem; }
    div[data-testid="stMetricValue"] { font-size: 1.45rem; font-weight: 700; }
    .stTabs [data-baseweb="tab-list"] { gap: .55rem; border-bottom-color: #293750; }
    .stTabs [data-baseweb="tab"] { border-radius: 9px 9px 0 0; padding: .65rem .85rem; }
    .stButton > button[kind="primary"] { min-height: 3.15rem; border-radius: 12px; font-weight: 700; box-shadow: 0 8px 28px #3478f633; }
    .stTextInput input, .stTextArea textarea { border-radius: 10px; }
    @media (max-width: 760px) {
      .block-container { padding: 1.2rem .9rem 2rem; }
      .ase-flow { grid-template-columns: 1fr; gap: .5rem; }
      .ase-hero p { font-size: .95rem; }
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
            fill = "#dcfce7" if passed else "#fee2e2"
            border = "#16a34a" if passed else "#dc2626"
            font = "#14532d" if passed else "#7f1d1d"
        elif key == active_stage:
            fill = "#dbeafe"
            border = "#2563eb"
            font = "#1e3a8a"
        else:
            fill = "#f8fafc"
            border = "#cbd5e1"
            font = "#475569"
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


# --- Product introduction ---
st.markdown(
    """
    <section class="ase-hero">
      <div class="ase-kicker"><span class="ase-kicker-dot"></span> Autonomous engineering workbench · v2</div>
      <h1>From bug report to<br><span>verified patch.</span></h1>
      <p>Map the code around an issue, compare two independent fix strategies, then keep the patch that passes the repository's checks.</p>
    </section>
    <div class="ase-flow" aria-label="Repair workflow">
      <div class="ase-flow-step"><span class="ase-flow-number">01</span><div><strong>Locate</strong><small>Trace symbols and callers</small></div></div>
      <div class="ase-flow-step"><span class="ase-flow-number">02</span><div><strong>Compete</strong><small>Generate surgical and defensive fixes</small></div></div>
      <div class="ase-flow-step"><span class="ase-flow-number">03</span><div><strong>Verify</strong><small>Run guardrails and pytest</small></div></div>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.container(border=True):
    st.markdown("### Choose a repair task")
    st.caption("Start with a ready-to-run scenario or connect a GitHub repository and issue.")
    source_mode = st.segmented_control(
        "Workspace source",
        options=["Benchmark Presets", "GitHub Repository / Issue URL"],
        default="Benchmark Presets",
    )

repo_url = ""
issue_desc = ""
selected_preset = None

with st.container(border=True):
    if source_mode == "Benchmark Presets":
        selected_preset = st.selectbox(
            "Engineering scenario",
            options=list(PRESET_SCENARIOS.keys()),
        )
        scenario = PRESET_SCENARIOS[selected_preset]
        st.caption(f"**Scenario focus:** {scenario['tag']} · Runs in a temporary Git workspace.")
        issue_desc = st.text_area(
            "Problem statement",
            value=scenario["issue"],
            height=110,
            help="This description guides repository exploration and patch generation.",
        )
        repo_url = "PRESET_SANDBOX"

    else:
        col_url, col_fetch = st.columns([4, 1], vertical_alignment="bottom")
        with col_url:
            raw_url = st.text_input(
                "GitHub repository or issue URL",
                value=st.session_state.get("fetched_repo_url", ""),
                placeholder="https://github.com/owner/repository or an issue URL",
            )
        with col_fetch:
            fetch_clicked = st.button(
                "Fetch issue",
                icon="📥",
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
            height=120,
            placeholder="Describe the behavior to fix, or fetch the issue from GitHub.",
        )

# --- Compact Collapsible Advanced Options ---
with st.expander("Execution settings", expanded=False):
    c_opt1, c_opt2 = st.columns(2)
    with c_opt1:
        max_iters = st.slider("Maximum repair attempts", 1, 5, 3)
    with c_opt2:
        auto_pr = st.checkbox(
            "Open a GitHub draft PR after verification",
            value=False,
            disabled=(source_mode == "Benchmark Presets"),
        )
    st.caption("Repository tests run in a temporary Git workspace with the app's OS permissions; this is not process-level isolation.")

run_btn = st.button("Run verified fix", type="primary", icon="🚀", width="stretch")
st.caption("Changes are evaluated in a temporary Git workspace. A remote branch is pushed only if draft PR creation is enabled.")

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

