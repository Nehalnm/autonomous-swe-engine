import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Optional


def _remove_readonly(func, path, _):
    """Windows helper to delete read-only .git files cleanly."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


class GitSandboxManager:
    """Manages isolated Git workspaces, checkpoints, and time-travel rollbacks."""

    def __init__(self, repo_url: str, github_token: Optional[str] = None):
        self.repo_url = repo_url
        self.github_token = github_token
        self.workspace_dir: Optional[Path] = None
        self.checkpoints: list[str] = []

    def _run_git(self, *args: str, cwd: Optional[Path] = None) -> str:
        """Executes a git command safely and returns stdout."""
        work_dir = cwd or self.workspace_dir
        result = subprocess.run(
            ["git", *args],
            cwd=str(work_dir) if work_dir else None,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    def setup_workspace(self, branch_name: str = "agent-fix/auto-patch") -> Path:
        """Clones the target repo into an isolated temp folder and checks out a new branch."""
        temp_root = Path(tempfile.mkdtemp(prefix="swe_sandbox_"))
        self.workspace_dir = temp_root / "repo"

        auth_url = self.repo_url
        if self.github_token and self.repo_url.startswith("https://github.com"):
            auth_url = self.repo_url.replace(
                "https://github.com", f"https://{self.github_token}@://github.com"
            )

        self._run_git("clone", "--depth", "1", auth_url, str(self.workspace_dir), cwd=temp_root)

        # Configure local git identity inside sandbox so commits never fail
        self._run_git("config", "user.name", "Autonomous-SWE-Agent")
        self._run_git("config", "user.email", "agent@autonomous-swe.local")

        # Create and switch to isolated fix branch
        self._run_git("checkout", "-b", branch_name)

        # Record initial baseline commit hash
        base_hash = self._run_git("rev-parse", "HEAD")
        self.checkpoints.append(base_hash)
        return self.workspace_dir

    def create_checkpoint(self, message: str = "agent checkpoint") -> str:
        """Stages and commits current workspace state as a rollback point."""
        self._run_git("add", "-A")
        status = self._run_git("status", "--porcelain")
        if not status:
            return self.checkpoints[-1]

        self._run_git("commit", "-m", message)
        commit_hash = self._run_git("rev-parse", "HEAD")
        self.checkpoints.append(commit_hash)
        return commit_hash

    def rollback_to_last_checkpoint(self) -> str:
        """Time-travels back to the previous checkpoint, discarding failed edits."""
        if len(self.checkpoints) > 1:
            self.checkpoints.pop()
        target_hash = self.checkpoints[-1]
        self._run_git("reset", "--hard", target_hash)
        self._run_git("clean", "-fd")
        return target_hash

    def get_diff(self) -> str:
        """Returns the full unified git diff from the initial baseline commit."""
        base_hash = self.checkpoints[0]
        self._run_git("add", "-A")
        return self._run_git("diff", base_hash)

    def cleanup(self):
        """Safely deletes the temporary workspace folder on Windows."""
        if self.workspace_dir and self.workspace_dir.parent.exists():
            shutil.rmtree(self.workspace_dir.parent, onerror=_remove_readonly)
