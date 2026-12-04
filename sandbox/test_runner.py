import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class TestRunResult:
    # Prevent pytest from treating this result dataclass as a test class.
    __test__ = False

    passed: bool
    exit_code: int
    passed_count: int
    failed_count: int
    error_count: int
    stdout: str
    stderr: str
    summary: str
    elapsed_seconds: float = 0.0


class SandboxTestRunner:
    """Executes pytest inside the isolated sandbox with strict timeouts and output parsing."""

    def __init__(self, workspace_dir: Path, timeout_seconds: int = 30):
        self.workspace_dir = workspace_dir
        self.timeout_seconds = timeout_seconds

    def run_tests(self, target_path: Optional[str] = None) -> TestRunResult:
        """Runs pytest in the workspace and parses pass/fail metrics."""
        cmd = [sys.executable, "-m", "pytest", "-v", "--tb=short"]
        if target_path:
            cmd.append(target_path)

        started = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(self.workspace_dir),
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            exit_code = proc.returncode

        except subprocess.TimeoutExpired as exc:
            elapsed = time.perf_counter() - started
            return TestRunResult(
                passed=False,
                exit_code=-1,
                passed_count=0,
                failed_count=1,
                error_count=1,
                stdout=(exc.stdout.decode() if isinstance(exc.stdout, bytes) else exc.stdout) or "",
                stderr=f"TIMEOUT: Test execution exceeded {self.timeout_seconds} seconds (possible infinite loop).",
                summary=f"Timed out after {self.timeout_seconds}s",
                elapsed_seconds=elapsed,
            )

        passed_count = self._extract_metric(stdout, r"(\d+)\s+passed")
        failed_count = self._extract_metric(stdout, r"(\d+)\s+failed")
        error_count = self._extract_metric(stdout, r"(\d+)\s+error")

        # Exit code 0 = all tests passed; Exit code 5 = no tests collected
        all_passed = exit_code == 0 and failed_count == 0 and error_count == 0
        elapsed = time.perf_counter() - started
        summary = f"Exit {exit_code}: {passed_count} passed, {failed_count} failed, {error_count} errors ({elapsed:.1f}s)"

        return TestRunResult(
            passed=all_passed,
            exit_code=exit_code,
            passed_count=passed_count,
            failed_count=failed_count,
            error_count=error_count,
            stdout=stdout[-4000:],  # Keep tail to avoid token bloat
            stderr=stderr[-2000:],
            summary=summary,
            elapsed_seconds=elapsed,
        )

    @staticmethod
    def _extract_metric(output: str, pattern: str) -> int:
        match = re.search(pattern, output)
        return int(match.group(1)) if match else 0
