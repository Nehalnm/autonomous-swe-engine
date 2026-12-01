import shutil
import time
import streamlit as st

from agents.graph import run_autonomous_swe_pipeline
from analysis.ast_graph import RepoASTGraph
from sandbox.git_manager import _remove_readonly
from sandbox.issue_fetcher import fetch_github_issue
from sandbox.presets import PRESET_SCENARIOS, build_preset_repo
from config import GITHUB_TOKEN

st.set_page_config(
    page_title="Autonomous SWE Engine",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Subtle clean styling
st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; padding-bottom: 2rem; max-width: 1150px; }
    div[data-testid="stMetricValue"] { font-size: 1.4rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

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
with st.expander("⚙️ Sandbox & Guardrail Configuration", expanded=False):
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

# --- Pipeline Execution ---
if run_btn:
    if not repo_url.strip() or not issue_desc.strip():
        st.warning("Please provide a valid repository/preset and issue description.")
        st.stop()

    preset_dir = None
    target_url = repo_url.strip()
    start_time = time.perf_counter()

    try:
        with st.status("Running autonomous engineering pipeline...", expanded=True) as status:
            if source_mode == "Benchmark Presets" and selected_preset:
                st.write(f"📦 Initializing isolated sandbox for **{selected_preset}**...")
                preset_dir = build_preset_repo(selected_preset)
                target_url = str(preset_dir)

                # Build visual DOT graph before cleanup
                ast_preview = RepoASTGraph(preset_dir)
                ast_preview.build()
                st.session_state["ast_edges"] = list(ast_preview.graph.edges())

            st.write("🧠 Localizing AST blast radius -> Competing Dual-Patchers -> Running `pytest`...")
            result = run_autonomous_swe_pipeline(
                repo_url=target_url,
                issue_description=issue_desc.strip(),
                auto_create_pr=auto_pr,
                max_iterations=max_iters,
            )
            elapsed = round(time.perf_counter() - start_time, 1)

            if result.get("test_passed"):
                status.update(label=f"✅ Verified Fix Ready ({elapsed}s)", state="complete", expanded=False)
            else:
                status.update(label=f"⚠️ Verification Incomplete ({elapsed}s)", state="error", expanded=False)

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
                st.markdown(f"**Strategy:** `{best.strategy_name}` — {best.explanation}")
                st.code(result.get("best_diff", ""), language="diff")
                st.download_button(
                    "⬇️ Download .patch",
                    data=result.get("best_diff", ""),
                    file_name="verified_fix.patch",
                    mime="text/plain",
                )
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
            st.caption("Directed function call graph extracted via Python AST before patching:")
            edges = st.session_state.get("ast_edges", [])
            if edges:
                dot_lines = ['digraph AST { rankdir=LR; node [shape=box, style=rounded, fontname="Arial"];']
                for src, dst in edges:
                    dot_lines.append(f'  "{src}" -> "{dst}";')
                dot_lines.append("}")
                st.graphviz_chart("\n".join(dot_lines))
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
