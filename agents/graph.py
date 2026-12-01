from datetime import datetime
from typing import Dict, Optional
from langgraph.graph import END, StateGraph

from agents.nodes import evaluate_candidates_node, generate_candidates_node, localize_node
from agents.state import AgentGraphState
from config import GITHUB_TOKEN, MAX_HEAL_ITERATIONS
from sandbox.git_manager import GitSandboxManager
from sandbox.pr_publisher import publish_draft_pr


def _should_continue_healing(state: AgentGraphState) -> str:
    """Conditional edge: stops if tests pass or max self-heal iterations reached."""
    if state.get("test_passed"):
        return "done"
    if state.get("iteration", 0) >= state.get("max_iterations", MAX_HEAL_ITERATIONS):
        return "done"
    return "retry"


def build_swe_graph(git_mgr: GitSandboxManager):
    """Builds and compiles the cyclic LangGraph autonomous engineering state machine."""
    workflow = StateGraph(AgentGraphState)

    workflow.add_node("localize", localize_node)
    workflow.add_node("generate_candidates", generate_candidates_node)
    workflow.add_node("evaluate_candidates", lambda state: evaluate_candidates_node(state, git_mgr))

    workflow.set_entry_point("localize")
    workflow.add_edge("localize", "generate_candidates")
    workflow.add_edge("generate_candidates", "evaluate_candidates")

    workflow.add_conditional_edges(
        "evaluate_candidates",
        _should_continue_healing,
        {
            "retry": "generate_candidates",
            "done": END,
        },
    )

    return workflow.compile()


def run_autonomous_swe_pipeline(
    repo_url: str,
    issue_description: str,
    auto_create_pr: bool = False,
    max_iterations: int = MAX_HEAL_ITERATIONS,
) -> Dict:
    """
    End-to-end entry point: sets up Git sandbox, executes cyclic LangGraph agents,
    optionally opens a GitHub Draft PR, and cleans up safely.
    """
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    branch_name = f"agent-fix/issue-{timestamp}"
    git_mgr = GitSandboxManager(repo_url=repo_url, github_token=GITHUB_TOKEN)

    try:
        workspace_dir = git_mgr.setup_workspace(branch_name=branch_name)
        app = build_swe_graph(git_mgr)

        initial_state: AgentGraphState = {
            "repo_url": repo_url,
            "issue_description": issue_description,
            "workspace_dir": str(workspace_dir),
            "repo_map": "",
            "blast_radius_context": "",
            "file_contents_context": "",
            "localization": None,
            "candidate_a": None,
            "candidate_b": None,
            "iteration": 0,
            "max_iterations": max_iterations,
            "best_patch": None,
            "best_diff": "",
            "test_passed": False,
            "last_error_trace": "",
            "tried_patch_hashes": [],
            "execution_logs": [f"🚀 [Sandbox] Cloned {repo_url} onto isolated branch `{branch_name}`"],
        }

        final_state = app.invoke(initial_state)

        pr_status = "Draft PR creation disabled."
        if final_state.get("test_passed") and auto_create_pr and final_state.get("best_patch"):
            best = final_state["best_patch"]
            pr_ok, pr_msg = publish_draft_pr(
                git_mgr=git_mgr,
                github_token=GITHUB_TOKEN,
                branch_name=branch_name,
                issue_description=issue_description,
                strategy_name=best.strategy_name,
                explanation=best.explanation,
            )
            pr_status = f"Draft PR Created: {pr_msg}" if pr_ok else pr_msg
            final_state["execution_logs"].append(f"🔗 [GitHub Publisher] {pr_status}")

        final_state["pr_status"] = pr_status
        final_state["branch_name"] = branch_name
        return final_state

    finally:
        git_mgr.cleanup()
