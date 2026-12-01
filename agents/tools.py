from pathlib import Path
from typing import List, Tuple
from agents.state import CandidatePatch


def load_target_files(workspace_dir: Path, rel_paths: List[str], max_chars_per_file: int = 12000) -> str:
    """Reads target files with line numbers so agents can construct exact search/replace edits."""
    sections: List[str] = []

    for rel_path in rel_paths:
        clean_rel = rel_path.lstrip("/\\")
        full_path = (workspace_dir / clean_rel).resolve()

        # Security guard: prevent directory traversal outside workspace
        if not str(full_path).startswith(str(workspace_dir.resolve())):
            continue

        if not full_path.exists() or not full_path.is_file():
            sections.append(f"=== FILE: {clean_rel} (DOES NOT EXIST YET) ===")
            continue

        content = full_path.read_text(encoding="utf-8", errors="ignore")
        if len(content) > max_chars_per_file:
            content = content[:max_chars_per_file] + "\n... [TRUNCATED]"

        numbered_lines = [
            f"{idx + 1:4d} | {line}" for idx, line in enumerate(content.splitlines())
        ]
        sections.append(f"=== FILE: {clean_rel} ===\n" + "\n".join(numbered_lines))

    return "\n\n".join(sections) if sections else "No existing target files loaded."


def apply_candidate_patch(workspace_dir: Path, patch: CandidatePatch) -> Tuple[bool, List[str], str]:
    """
    Applies a CandidatePatch's search/replace edits and optional new test file to the workspace.
    Returns (success, modified_relative_paths, status_message).
    """
    modified_files: List[str] = []
    ws_resolved = workspace_dir.resolve()

    for edit in patch.edits:
        clean_rel = edit.file_path.lstrip("/\\")
        target_path = (workspace_dir / clean_rel).resolve()

        # Path traversal protection
        if not str(target_path).startswith(str(ws_resolved)):
            return False, modified_files, f"Security error: invalid path {clean_rel}"

        # Case 1: Creating a new file
        if not edit.search_block.strip():
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(edit.replace_block, encoding="utf-8")
            if clean_rel not in modified_files:
                modified_files.append(clean_rel)
            continue

        # Case 2: Editing an existing file
        if not target_path.exists():
            return False, modified_files, f"Target file not found: {clean_rel}"

        original_text = target_path.read_text(encoding="utf-8")

        if edit.search_block in original_text:
            updated_text = original_text.replace(edit.search_block, edit.replace_block, 1)
        else:
            # Fallback: try matching with normalized line endings (\r\n -> \n)
            norm_orig = original_text.replace("\r\n", "\n")
            norm_search = edit.search_block.replace("\r\n", "\n")
            norm_replace = edit.replace_block.replace("\r\n", "\n")
            if norm_search in norm_orig:
                updated_text = norm_orig.replace(norm_search, norm_replace, 1)
            else:
                return (
                    False,
                    modified_files,
                    f"Search block not found in {clean_rel}. Ensure exact character match.",
                )

        target_path.write_text(updated_text, encoding="utf-8")
        if clean_rel not in modified_files:
            modified_files.append(clean_rel)

    # Write optional verification test file if provided
    if patch.new_test_code and patch.new_test_code.strip():
        test_rel = (patch.test_file_path or "tests/test_agent_verification.py").lstrip("/\\")
        test_path = (workspace_dir / test_rel).resolve()
        if str(test_path).startswith(str(ws_resolved)):
            test_path.parent.mkdir(parents=True, exist_ok=True)
            test_path.write_text(patch.new_test_code, encoding="utf-8")
            if test_rel not in modified_files:
                modified_files.append(test_rel)

    return True, modified_files, f"Successfully applied {len(patch.edits)} edit(s)."
