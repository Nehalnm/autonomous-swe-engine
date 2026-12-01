import shutil
import streamlit as st
from agents.graph import run_autonomous_swe_pipeline
from sandbox.git_manager import _remove_readonly
from test_e2e_demo import create_mock_buggy_repo

st.set_page_config(
    page_title="Autonomous SWE Engine | Mission Control",
    page_icon="🛠️",
    layout="wide",
)

st.title("🛠️ Autonomous SWE & Self-Healing Sandbox Engine")
st.caption(
    "Cyclic LangGraph Multi-Agent System • AST Blast-Radius Analysis • Anti-Cheating Diff Guardrails • Isolated Pytest Tournament"
)

# --- Sidebar: Architecture & Controls ---
with st.sidebar:
    st.header("⚙️ Mission Control Settings")
    mode = st.radio(
        "Target Workspace Mode",
        ["Live GitHub Repository URL", "Built-in Multi-File Sandbox Demo"],
        help="Use a public/private GitHub URL or run the built-in multi-file buggy checkout demo.",
    )

    max_iters = st.slider("Max Self-Heal Iterations", min_value=1, max_value=5, value=3)
    auto_pr = st.checkbox(
        "Auto-Create GitHub Draft PR on Success",
        value=False,
        disabled=(mode != "Live GitHub Repository URL"),
        help="Requires push access to the target GitHub repository via GITHUB_TOKEN.",
    )

    st.divider()
    st.subheader("🛡️ Active Engineering Guardrails")
    st.markdown(
        """
        - **Git Worktree Isolation:** Zero host mutations
        - **Time-Travel Rollbacks:** `git reset --hard` on failed candidates
        - **AST Blast-Radius Check:** Maps cross-file callers before edits
        - **Anti-Cheating Gate:** Blocks test/assertion deletions & syntax errors
        - **Dual-Patcher Tournament:** Surgical vs. Defensive competition
        """
    )

# --- Main Input Area ---
if mode == "Live GitHub Repository URL":
    repo_url = st.text_input(
        "GitHub Repository URL",
        placeholder="https://github.com",
    )
    issue_desc = st.text_area(
        "Bug Report / Feature Specification",
        height=130,
        placeholder="Describe the bug, failing test, or feature requirement in detail...",
    )
else:
    st.info(
        "**Built-in Sandbox Scenario:** A multi-file e-commerce Python repo (`inventory.py`, `checkout.py`, `test_checkout.py`) "
        "where `reserve_stock` allows negative inventory and zero/negative order quantities."
    )
    repo_url = "LOCAL_MOCK_REPO"
    issue_desc = st.text_area(
        "Issue Description (Editable)",
        value=(
            "In our order system, reserve_stock allows ordering more items than available in stock "
            "(resulting in negative inventory) and also allows zero or negative quantities. "
            "It should raise a ValueError in both cases without breaking process_order."
        ),
        height=110,
    )

run_btn = st.button("🚀 Launch Autonomous Engineering Pipeline", type="primary", use_container_width=True)

# --- Execution & Telemetry Display ---
if run_btn:
    if not repo_url.strip() or not issue_desc.strip():
        st.error("Please provide both a Repository URL and an Issue Description.")
        st.stop()

    mock_dir = None
    target_url = repo_url.strip()

    try:
        with st.status("🤖 Autonomous Agents Running in Isolated Git Sandbox...", expanded=True) as status:
            if mode == "Built-in Multi-File Sandbox Demo":
                st.write("📦 Spinning up temporary multi-file buggy Git repository...")
                mock_dir = create_mock_buggy_repo()
                target_url = str(mock_dir)

            st.write("🧠 Executing AST Localization -> Dual-Patcher Tournament -> Pytest Verification...")
            result = run_autonomous_swe_pipeline(
                repo_url=target_url,
                issue_description=issue_desc.strip(),
                auto_create_pr=auto_pr,
                max_iterations=max_iters,
            )

            if result.get("test_passed"):
                status.update(label="✅ Autonomous Fix Verified & All Tests Passing!", state="complete")
            else:
                status.update(label="⚠️ Max Iterations Reached — Review Sandbox Trace", state="error")

        # --- Top Metrics Row ---
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Verification Status", "PASSED ✅" if result.get("test_passed") else "FAILED ❌")
        col2.metric("Self-Heal Loops", f"{result.get('iteration', 1)} / {max_iters}")
        winner_name = result["best_patch"].strategy_name if result.get("best_patch") else "None"
        col3.metric("Tournament Winner", winner_name.split("(")[0].strip())
        col4.metric("Sandbox Branch", result.get("branch_name", "N/A"))

        if mode == "Live GitHub Repository URL":
            st.info(f"**GitHub Publisher Status:** {result.get('pr_status', 'N/A')}")

        # --- Detailed Tabs ---
        tab_diff, tab_logs, tab_ast, tab_candidates = st.tabs(
            ["📄 Verified Git Patch", "📡 Live Agent Trace & Rollbacks", "🕸️ AST Map & Blast Radius", "⚔️ Tournament Candidates"]
        )

        with tab_diff:
            if result.get("best_patch"):
                best = result["best_patch"]
                st.subheader(f"🏆 {best.strategy_name}")
                st.write(f"**Technical Resolution:** {best.explanation}")
                st.code(result.get("best_diff", ""), language="diff")

                st.download_button(
                    label="⬇️ Download Verified .patch File",
                    data=result.get("best_diff", ""),
                    file_name=f"{result.get('branch_name', 'fix').replace('/', '_')}.patch",
                    mime="text/plain",
                )
            else:
                st.warning("No candidate passed all verification guardrails within the iteration limit.")
                if result.get("last_error_trace"):
                    st.code(result["last_error_trace"], language="text")

        with tab_logs:
            st.subheader("Step-by-Step Execution & Guardrail Audit Log")
            for entry in result.get("execution_logs", []):
                if "Blocked by Guardrails" in entry or "FAILED" in entry:
                    st.error(entry)
                elif "PASSED" in entry or "🏆" in entry:
                    st.success(entry)
                else:
                    st.write(entry)

        with tab_ast:
            st.subheader("Localized Symbols & Cross-File Blast Radius")
            st.code(result.get("blast_radius_context", "No blast radius data."), language="text")
            st.subheader("Indexed Repository Symbol Map")
            st.code(result.get("repo_map", "No repo map."), language="text")

        with tab_candidates:
            c_left, c_right = st.columns(2)
            with c_left:
                st.markdown("### 🩺 Candidate A (Surgical Minimalist)")
                cand_a = result.get("candidate_a")
                if cand_a:
                    st.write(cand_a.explanation)
                    for e in cand_a.edits:
                        st.caption(f"File: `{e.file_path}`")
                        st.code(e.replace_block, language="python")
            with c_right:
                st.markdown("### 🛡️ Candidate B (Defensive Root-Cause)")
                cand_b = result.get("candidate_b")
                if cand_b:
                    st.write(cand_b.explanation)
                    for e in cand_b.edits:
                        st.caption(f"File: `{e.file_path}`")
                        st.code(e.replace_block, language="python")

    finally:
        if mock_dir and mock_dir.exists():
            shutil.rmtree(mock_dir, onerror=_remove_readonly)
