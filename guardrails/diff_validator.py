import ast
from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass
class GuardrailVerdict:
    approved: bool
    reasons: List[str]


class DiffGuardrailValidator:
    """Enforces syntax validity, diff size caps, and anti-cheating rules on agent patches."""

    def __init__(self, max_deleted_lines: int = 120, allow_test_deletions: bool = False):
        self.max_deleted_lines = max_deleted_lines
        self.allow_test_deletions = allow_test_deletions

    def validate(self, workspace_dir: Path, unified_diff: str, modified_files: List[str]) -> GuardrailVerdict:
        reasons: List[str] = []

        if not unified_diff.strip():
            return GuardrailVerdict(approved=False, reasons=["Empty patch: no changes were made."])

        # 1. AST Syntax Check on every modified Python file
        for rel_path in modified_files:
            if not rel_path.endswith(".py"):
                continue
            full_path = workspace_dir / rel_path
            if full_path.exists():
                try:
                    source = full_path.read_text(encoding="utf-8")
                    ast.parse(source, filename=rel_path)
                except SyntaxError as exc:
                    reasons.append(f"SyntaxError in {rel_path} at line {exc.lineno}: {exc.msg}")

        # 2. Parse unified diff lines for anti-cheating & size limits
        deleted_lines = 0
        current_file = ""

        for line in unified_diff.splitlines():
            if line.startswith("--- a/"):
                current_file = line[6:].strip()
            elif line.startswith("-") and not line.startswith("---"):
                deleted_lines += 1
                stripped = line[1:].strip()

                # Block deleting existing test functions or assertions
                if not self.allow_test_deletions:
                    is_test_file = "test_" in current_file or current_file.startswith("tests/")
                    if is_test_file and (stripped.startswith("def test_") or stripped.startswith("assert ")):
                        reasons.append(
                            f"Anti-cheating violation in {current_file}: attempted to delete '{stripped[:60]}'"
                        )

        if deleted_lines > self.max_deleted_lines:
            reasons.append(
                f"Diff size limit exceeded: deleted {deleted_lines} lines (max allowed: {self.max_deleted_lines})."
            )

        return GuardrailVerdict(approved=len(reasons) == 0, reasons=reasons)
