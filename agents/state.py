from typing import List, Optional, TypedDict
from pydantic import BaseModel, Field


# --- Pydantic Schemas for Strict Structured LLM Outputs ---

class LocalizationPlan(BaseModel):
    target_files: List[str] = Field(
        description="Relative paths of files that need inspection or modification."
    )
    target_symbols: List[str] = Field(
        description="Key function or class names related to the bug/issue."
    )
    root_cause_hypothesis: str = Field(
        description="Concise technical hypothesis of what is causing the issue."
    )


class FileSearchReplace(BaseModel):
    file_path: str = Field(description="Relative path to the file to edit (e.g., 'src/auth.py').")
    search_block: str = Field(
        description="Exact existing code snippet from the file to replace. Leave empty ONLY if creating a brand new file."
    )
    replace_block: str = Field(
        description="New replacement code block (or full file content if creating a new file)."
    )


class CandidatePatch(BaseModel):
    strategy_name: str = Field(description="Name of the strategy (e.g., 'Surgical Fix' or 'Architectural Refactor').")
    explanation: str = Field(description="Technical explanation of how this patch fixes the root cause.")
    edits: List[FileSearchReplace] = Field(description="Ordered list of exact search/replace edits to apply.")
    new_test_code: Optional[str] = Field(
        default=None,
        description="Optional pytest test function(s) to verify the fix if existing tests don't cover it."
    )
    test_file_path: Optional[str] = Field(
        default="tests/test_agent_verification.py",
        description="Relative path where new_test_code should be written."
    )


# --- LangGraph Shared State ---

class AgentGraphState(TypedDict):
    repo_url: str
    issue_description: str
    workspace_dir: str
    repo_map: str
    ast_edges: List[tuple[str, str]]
    blast_radius_context: str
    file_contents_context: str
    relevant_test_files: List[str]

    # Planning & Localization
    localization: Optional[LocalizationPlan]

    # Competitive Candidates
    candidate_a: Optional[CandidatePatch]
    candidate_b: Optional[CandidatePatch]

    # Evaluation & Self-Healing Loop
    iteration: int
    max_iterations: int
    best_patch: Optional[CandidatePatch]
    best_diff: str
    test_passed: bool
    last_error_trace: str
    tried_patch_hashes: List[str]
    execution_logs: List[str]
