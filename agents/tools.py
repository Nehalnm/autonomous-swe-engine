from pathlib import Path, PureWindowsPath
from typing import List, Tuple
from agents.state import CandidatePatch


def _resolve_workspace_path(workspace_dir: Path, rel_path: str) -> tuple[Path, str] | None:
    """Resolve a patch path while keeping it inside the workspace and out of Git metadata."""
    windows_path = PureWindowsPath(rel_path)
    if (
        not rel_path
        or Path(rel_path).is_absolute()
        or windows_path.is_absolute()
        or bool(windows_path.drive)
    ):
        return None

    candidate = Path(rel_path)
    path_parts = set(candidate.parts) | set(windows_path.parts)
    if ".." in path_parts or any(part.casefold() == ".git" for part in path_parts):
        return None

    root = workspace_dir.resolve()
    target = (root / candidate).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    if any(part.casefold() == ".git" for part in target.relative_to(root).parts):
        return None
    return target, candidate.as_posix()


def load_target_files(workspace_dir: Path, rel_paths: List[str], max_chars_per_file: int = 12000) -> str:
    """Reads target files with line numbers so agents can construct exact search/replace edits."""
    sections: List[str] = []

    for rel_path in rel_paths:
        resolved = _resolve_workspace_path(workspace_dir, rel_path)
        if resolved is None:
            continue
        full_path, clean_rel = resolved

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
    staged: dict[Path, tuple[str, bool]] = {}
    relative_paths: dict[Path, str] = {}
    for edit in patch.edits:
        resolved = _resolve_workspace_path(workspace_dir, edit.file_path)
        if resolved is None:
            return False, [], f"Security error: invalid workspace path {edit.file_path}"
        target_path, clean_rel = resolved
        relative_paths[target_path] = clean_rel
        current_exists = target_path.exists() or target_path in staged
        if target_path.exists() and not target_path.is_file():
            return False, [], f"Target is not a regular file: {clean_rel}"

        # Case 1: Creating a new file
        if not edit.search_block.strip():
            if current_exists:
                return False, [], f"Target already exists: {clean_rel}"
            staged[target_path] = (edit.replace_block, False)
            continue

        # Case 2: Editing an existing file
        if not current_exists:
            return False, [], f"Target file not found: {clean_rel}"

        original_text = (
            staged[target_path][0]
            if target_path in staged
            else target_path.read_text(encoding="utf-8")
        )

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
                    [],
                    f"Search block not found in {clean_rel}. Ensure exact character match.",
                )

        staged[target_path] = (updated_text, target_path.exists())

    # Write optional verification test file if provided
    if patch.new_test_code and patch.new_test_code.strip():
        test_rel = patch.test_file_path or "tests/test_agent_verification.py"
        resolved = _resolve_workspace_path(workspace_dir, test_rel)
        if resolved is None:
            return False, [], f"Security error: invalid test path {test_rel}"
        test_path, clean_test_rel = resolved
        if test_path.exists() and not test_path.is_file():
            return False, [], f"Test target is not a regular file: {clean_test_rel}"
        relative_paths[test_path] = clean_test_rel
        old_test = staged.get(test_path, ("", test_path.exists()))[0]
        if test_path.exists() and test_path not in staged:
            old_test = test_path.read_text(encoding="utf-8")
        separator = "\n" if old_test and not old_test.endswith("\n") else ""
        staged[test_path] = (old_test + separator + patch.new_test_code, test_path.exists())

    # All paths and search blocks are checked before touching the filesystem.
    originals = {path: path.read_bytes() if exists else None for path, (_, exists) in staged.items()}
    written: List[Path] = []
    try:
        for path, (content, _) in staged.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            written.append(path)
            path.write_text(content, encoding="utf-8")
    except OSError as exc:
        for path in reversed(written):
            original = originals[path]
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(original)
        return False, [], f"Patch write failed and was rolled back: {exc}"

    modified_files = list(dict.fromkeys(relative_paths[path] for path in staged))
    return True, modified_files, f"Successfully applied {len(staged)} file change(s)."
