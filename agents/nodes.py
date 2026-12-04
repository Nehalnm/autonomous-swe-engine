import hashlib
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from langchain_core.messages import HumanMessage, SystemMessage

from agents.state import AgentGraphState, CandidatePatch, LocalizationPlan
from agents.tools import apply_candidate_patch, load_target_files
from analysis.ast_graph import RepoASTGraph
from config import MAX_DELETED_LINES, PYTEST_TIMEOUT_SECONDS, get_structured_llm
from guardrails.diff_validator import DiffGuardrailValidator
from sandbox.git_manager import GitSandboxManager
from sandbox.test_runner import SandboxTestRunner


def _hash_patch(patch: CandidatePatch) -> str:
    raw = "".join(f"{e.file_path}:{e.search_block}->{e.replace_block}" for e in patch.edits)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def localize_node(state: AgentGraphState) -> Dict:
    """Node 1: Maps repository AST dependencies and localizes target files/symbols."""
    workspace = Path(state["workspace_dir"])
    logs = list(state.get("execution_logs", []))
    logs.append("🔍 [Explorer] Scanning repository AST structure and localizing issue...")

    ast_graph = RepoASTGraph(workspace)
    ast_started = time.perf_counter()
    ast_graph.build()
    ast_elapsed = time.perf_counter() - ast_started
    repo_map = ast_graph.get_repo_map()

    planner_llm = get_structured_llm(LocalizationPlan, temperature=0.1)
    prompt = [
        SystemMessage(
            content=(
                "You are a Staff Software Engineer localizing a bug or feature request in a Python repository. "
                "Given the repository symbol map and issue description, identify the exact target files and function/class symbols."
            )
        ),
        HumanMessage(
            content=f"ISSUE DESCRIPTION:\n{state['issue_description']}\n\nREPOSITORY MAP:\n{repo_map}"
        ),
    ]
    localization_started = time.perf_counter()
    plan: LocalizationPlan = planner_llm.invoke(prompt)
    localization_elapsed = time.perf_counter() - localization_started

    # Compute direct and transitive impact for every localized symbol.
    blast_sections = []
    for sym in plan.target_symbols:
        info = ast_graph.get_blast_radius(sym)
        if info["definitions"] or info["callers"]:
            ambiguity = " (AMBIGUOUS SIMPLE NAME; inspect qualified IDs)" if info["ambiguous"] else ""
            blast_sections.append(
                f"Symbol `{sym}`{ambiguity}:\n"
                f"  Definitions: {info['definitions']}\n"
                f"  Qualified IDs: {info['symbol_ids']}\n"
                f"  Direct callers: {info['callers']}\n"
                f"  Transitive impacted callers: {info['impacted_callers']}\n"
                f"  Direct callees: {info['callees']}"
            )
    blast_context = "\n".join(blast_sections) if blast_sections else "No statically resolved cross-file callers detected."

    # Discover related tests and include them as explicit patcher context.
    relevant_test_files = ast_graph.get_relevant_test_files(plan.target_files)
    files_context = load_target_files(workspace, plan.target_files)
    if relevant_test_files:
        files_context += "\n\n=== RELATED TEST FILES ===\n" + load_target_files(workspace, relevant_test_files)
    logs.append(f"📍 [Explorer] Localized files: {plan.target_files} | Symbols: {plan.target_symbols}")
    logs.append(
        f"⏱️ [Timing] AST indexing: {ast_elapsed:.1f}s | Localization model: {localization_elapsed:.1f}s"
    )

    return {
        "repo_map": repo_map,
        "ast_edges": list(ast_graph.graph.edges()),
        "localization": plan,
        "blast_radius_context": blast_context,
        "file_contents_context": files_context,
        "relevant_test_files": relevant_test_files,
        "execution_logs": logs,
    }


def generate_candidates_node(state: AgentGraphState) -> Dict:
    """Node 2: Generates two competing candidate patches (Minimalist vs. Defensive Refactor)."""
    iteration = state.get("iteration", 0) + 1
    logs = list(state.get("execution_logs", []))
    logs.append(f"🧠 [Dual-Patcher | Attempt {iteration}] Synthesizing Candidate A (Surgical) & Candidate B (Defensive)...")

    plan = state["localization"]
    error_context = ""
    if state.get("last_error_trace"):
        error_context = (
            f"\n\nPREVIOUS ATTEMPT FAILED! Analyze this exact failure traceback and fix your approach:\n"
            f"{state['last_error_trace']}"
        )

    base_context = (
        f"ISSUE:\n{state['issue_description']}\n\n"
        f"ROOT CAUSE HYPOTHESIS:\n{plan.root_cause_hypothesis if plan else 'N/A'}\n\n"
        f"AST BLAST RADIUS (DO NOT BREAK CALLERS):\n{state['blast_radius_context']}\n\n"
        f"TARGET FILE CONTENTS (Line numbers shown as '  12 | code' — DO NOT include line numbers in search_block):\n"
        f"{state['file_contents_context']}"
        f"{error_context}"
    )

    coder_llm = get_structured_llm(CandidatePatch, temperature=0.2)

    # The strategies use the same baseline context, so request them concurrently.
    candidate_prompts = [
        [
            SystemMessage(
                content=(
                    "You are Coder Agent A (Surgical Minimalist). Produce the smallest, safest, lowest-risk "
                    "search/replace edit that resolves the issue without altering public function signatures. "
                    "Ensure search_block matches the exact original file text verbatim (without line numbers). "
                    "Also provide a focused pytest verification test in new_test_code."
                )
            ),
            HumanMessage(content=base_context),
        ],
        [
            SystemMessage(
                content=(
                    "You are Coder Agent B (Defensive Root-Cause Engineer). Fix the root cause thoroughly, "
                    "adding proper edge-case validation, type safety, and clear error handling while keeping callers compatible. "
                    "Ensure search_block matches the exact original file text verbatim (without line numbers). "
                    "Also provide a comprehensive pytest verification test in new_test_code."
                )
            ),
            HumanMessage(content=base_context),
        ],
    ]
    generation_started = time.perf_counter()
    cand_a, cand_b = coder_llm.batch(candidate_prompts, config={"max_concurrency": 2})
    generation_elapsed = time.perf_counter() - generation_started
    cand_a.strategy_name = "Candidate A (Surgical Minimalist)"
    cand_b.strategy_name = "Candidate B (Defensive Root-Cause)"
    logs.append(
        f"⏱️ [Timing] Candidate A and B model calls (parallel): {generation_elapsed:.1f}s"
    )

    return {
        "iteration": iteration,
        "candidate_a": cand_a,
        "candidate_b": cand_b,
        "execution_logs": logs,
    }


def _evaluate_single_candidate(
    git_mgr: GitSandboxManager,
    runner: SandboxTestRunner,
    validator: DiffGuardrailValidator,
    candidate: CandidatePatch,
    tried_hashes: List[str],
) -> Tuple[bool, int, str, str]:
    """
    Applies a single candidate in an isolated checkpoint, runs guardrails + pytest,
    and rolls back cleanly. Returns (passed, deleted_lines, diff_text, feedback_trace).
    """
    patch_hash = _hash_patch(candidate)
    if patch_hash in tried_hashes:
        return False, 9999, "", f"[{candidate.strategy_name}] Rejected: duplicate patch already tried."

    tried_hashes.append(patch_hash)
    workspace = git_mgr.workspace_dir

    # Apply edits
    applied, mod_files, apply_msg = apply_candidate_patch(workspace, candidate)
    if not applied:
        git_mgr.rollback_to_last_checkpoint()
        return False, 9999, "", f"[{candidate.strategy_name}] Patch apply failed: {apply_msg}"

    diff_text = git_mgr.get_diff()

    # Anti-cheating & AST syntax guardrail check
    verdict = validator.validate(workspace, diff_text, mod_files)
    if not verdict.approved:
        git_mgr.rollback_to_last_checkpoint()
        return (
            False,
            9999,
            diff_text,
            f"[{candidate.strategy_name}] Blocked by Guardrails: {'; '.join(verdict.reasons)}",
        )

    # Execute real pytest suite inside sandbox
    test_res = runner.run_tests()
    deleted_lines = sum(
        1 for line in diff_text.splitlines() if line.startswith("-") and not line.startswith("---")
    )

    # Always roll back so the next candidate starts from clean baseline
    git_mgr.rollback_to_last_checkpoint()

    if test_res.passed:
        return True, deleted_lines, diff_text, f"[{candidate.strategy_name}] PASSED ({test_res.summary})"

    trace = (
        f"[{candidate.strategy_name}] FAILED ({test_res.summary})\n"
        f"STDOUT:\n{test_res.stdout}\nSTDERR:\n{test_res.stderr}"
    )
    return False, deleted_lines, diff_text, trace


def evaluate_candidates_node(state: AgentGraphState, git_mgr: GitSandboxManager) -> Dict:
    """Node 3: Runs tournament evaluation on Candidate A & B with Git time-travel rollbacks."""
    logs = list(state.get("execution_logs", []))
    tried_hashes = list(state.get("tried_patch_hashes", []))
    runner = SandboxTestRunner(git_mgr.workspace_dir, timeout_seconds=PYTEST_TIMEOUT_SECONDS)
    validator = DiffGuardrailValidator(max_deleted_lines=MAX_DELETED_LINES)

    candidates = [c for c in (state.get("candidate_a"), state.get("candidate_b")) if c is not None]
    results = []

    for cand in candidates:
        logs.append(f"🧪 [Sandbox Judge] Testing {cand.strategy_name}...")
        passed, del_lines, diff_text, trace = _evaluate_single_candidate(
            git_mgr, runner, validator, cand, tried_hashes
        )
        results.append((passed, del_lines, cand, diff_text, trace))
        logs.append(f"   ↳ {trace.splitlines()[0]}")

    # Filter passing candidates; pick the cleanest (fewest deleted lines)
    winners = [r for r in results if r[0]]
    if winners:
        winners.sort(key=lambda x: x[1])
        restore_errors = []
        for _, _, best_cand, best_diff, win_msg in winners:
            # Re-apply the passing patch and verify application before committing it.
            applied, _, apply_msg = apply_candidate_patch(git_mgr.workspace_dir, best_cand)
            if not applied:
                git_mgr.rollback_to_last_checkpoint()
                restore_errors.append(apply_msg)
                logs.append(f"⚠️ [Sandbox Judge] Could not restore passing patch: {apply_msg}")
                continue

            git_mgr.create_checkpoint(f"fix: verified patch via {best_cand.strategy_name}")
            logs.append(f"🏆 [Tournament Winner] {win_msg}")
            return {
                "best_patch": best_cand,
                "best_diff": best_diff,
                "test_passed": True,
                "last_error_trace": "",
                "tried_patch_hashes": tried_hashes,
                "execution_logs": logs,
            }

        combined_traces = "\n".join(restore_errors)
        logs.append("⚠️ [Sandbox Judge] Passing patch could not be restored; continuing self-healing.")
        return {
            "test_passed": False,
            "last_error_trace": combined_traces,
            "tried_patch_hashes": tried_hashes,
            "execution_logs": logs,
        }

    # Neither passed: collect combined error tracebacks for self-healing loop
    combined_traces = "\n\n".join(r[4] for r in results)
    logs.append("⚠️ [Sandbox Judge] Neither candidate passed all checks. Triggering Self-Heal loop...")

    return {
        "test_passed": False,
        "last_error_trace": combined_traces,
        "tried_patch_hashes": tried_hashes,
        "execution_logs": logs,
    }
