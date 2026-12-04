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

# Clean SaaS typography & spacing
st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; padding-bottom: 2.5rem; max-width: 1120px; }
    div[data-testid="stMetricValue"] { font-size: 1.35rem; font-weight: 600; }
    .stTabs [data-baseweb="tab-list"] { gap: 1.2rem; }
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


# --- Header ---
st.title("⚡ Autonomous SWE Engine")
st.caption("Test-Verified Multi-Agent Bug Resolution • AST Blast-Radius Analysis • Anti-Cheating Sandbox")

# --- Clean Mode Selector ---
source_mode = st.segmented_control(
    "Workspace Source",
    options=["Benchmark Presets", "GitHub Repository / Issue URL"],
    default="Benchmark Presets",
    label_visibility="collapsed",
)

repo_url = ""
issue_desc = ""
selected_preset = None

if source_mode == "Benchmark Presets":
    selected_preset = st.selectbox(
        "Select Engineering Scenario",
        options=list(PRESET_SCENARIOS.keys()),
    )
    scenario = PRESET_SCENARIOS[selected_preset]
    st.caption(f"**Focus Area:** {scenario['tag']}")
    issue_desc = st.text_area("Problem Specification", value=scenario["issue"], height=95)
    repo_url = "PRESET_SANDBOX"

else:
    col_url, col_fetch = st.columns([4, 1], vertical_alignment="bottom")
    with col_url:
        raw_url = st.text_input(
            "GitHub Repository or Issue URL",
            value=st.session_state.get("fetched_repo_url", ""),
            placeholder="https://github.com  OR  https://github.com/issues/42",
        )
    with col_fetch:
        fetch_clicked = st.button("📥 Fetch Issue", use_container_width=True)

    if fetch_clicked and "/issues/" in raw_url:
        with st.spinner("Fetching GitHub issue..."):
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
        "Issue / Bug Description",
        value=st.session_state.get("fetched_issue_text", ""),
        height=105,
        placeholder="Describe the bug or click 'Fetch Issue' above after pasting a GitHub Issue URL...",
    )

# --- Compact Collapsible Advanced Options ---
with st.expander("⚙️ Sandbox & Guardrail Settings", expanded=False):
    c_opt1, c_opt2 = st.columns(2)
    with c_opt1:
        max_iters = st.slider("Max Self-Heal Iterations", 1, 5, 3)
    with c_opt2:
        auto_pr = st.checkbox(
            "Open GitHub Draft PR on Verification Success",
            value=False,
            disabled=(source_mode == "Benchmark Presets"),
        )

run_btn = st.button("🚀 Run Autonomous Fix & Verification", type="primary", use_container_width=True)

# --- Live Streaming Pipeline Execution ---
if run_btn:
    if not repo_url.strip() or not issue_desc.strip():
        st.warning("Please provide a valid repository/preset and issue description.")
        st.stop()

    preset_dir = None
    target_url = repo_url.strip()
    start_time = time.perf_counter()

    pipeline_slot = st.empty()
    live_log_slot = st.empty()
    result = {}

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
            pipeline_slot.graphviz_chart(
                render_pipeline_diagram(stage, passed=state.get("test_passed", False)),
                use_container_width=True,
            )
            if state.get("execution_logs"):
                live_log_slot.info(f"**Live Step:** {state['execution_logs'][-1]}")

        elapsed = round(time.perf_counter() - start_time, 1)
        live_log_slot.empty()

        # --- Clean Summary Metrics ---
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Verification", "PASSED ✅" if result.get("test_passed") else "FAILED ❌")
        winner_name = result["best_patch"].strategy_name.split("(")[0].strip() if result.get("best_patch") else "None"
        m2.metric("Winning Agent", winner_name)
        m3.metric("Heal Attempts", f"{result.get('iteration', 1)} / {max_iters}")
        m4.metric("Latency", f"{elapsed}s")

        if source_mode != "Benchmark Presets":
            st.caption(f"**GitHub Publisher:** {result.get('pr_status', 'N/A')}")

        # --- Clean Tabbed Results ---
        t_patch, t_trace, t_graph, t_compare = st.tabs(
            ["📄 Verified Patch", "📡 Execution & Guardrail Log", "🕸️ AST Dependency Graph", "⚔️ Candidate Comparison"]
        )

        with t_patch:
            if result.get("best_patch"):
                best = result["best_patch"]
                st.markdown(f"**Winning Strategy:** `{best.strategy_name}` — {best.explanation}")
                st.code(result.get("best_diff", ""), language="diff")

                col_dl, col_pr = st.columns([1, 2])
                with col_dl:
                    st.download_button(
                        "⬇️ Download Verified .patch",
                        data=result.get("best_diff", ""),
                        file_name="verified_fix.patch",
                        mime="text/plain",
                        use_container_width=True,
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
                st.caption("🔴 Red = Localized Target Function  |  🔵 Blue = Affected Caller / Callee")
                st.graphviz_chart(render_ast_graph(edges, target_syms), use_container_width=True)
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

    finally:
        if preset_dir and preset_dir.exists():
            shutil.rmtree(preset_dir, onerror=_remove_readonly)

