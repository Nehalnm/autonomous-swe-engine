import re
from typing import Optional, Tuple
from github import Github, GithubException
from sandbox.git_manager import GitSandboxManager


def _parse_owner_repo(repo_url: str) -> Optional[str]:
    """Extracts 'owner/repo' from a GitHub HTTPS URL."""
    match = re.search(r"github\.com[:/]([^/]+/[^/.]+)(?:\.git)?$", repo_url.strip())
    return match.group(1) if match else None


def publish_draft_pr(
    git_mgr: GitSandboxManager,
    github_token: Optional[str],
    branch_name: str,
    issue_description: str,
    strategy_name: str,
    explanation: str,
) -> Tuple[bool, str]:
    """
    Pushes the verified fix branch to GitHub and opens a Draft Pull Request.
    Returns (success, pr_url_or_message).
    """
    if not github_token:
        return False, "No GITHUB_TOKEN configured; skipped remote PR creation (local patch ready)."

    owner_repo = _parse_owner_repo(git_mgr.repo_url)
    if not owner_repo:
        return False, f"Could not parse owner/repo from URL: {git_mgr.repo_url}"

    try:
        # Push the verified branch to origin
        git_mgr._run_git("push", "-u", "origin", branch_name)

        gh = Github(github_token)
        repo = gh.get_repo(owner_repo)
        default_branch = repo.default_branch

        pr_title = f"[Autonomous SWE] Fix: {issue_description[:65].strip()}"
        pr_body = (
            f"## Autonomous Verified Fix\n\n"
            f"**Winning Strategy:** `{strategy_name}`\n\n"
            f"### Issue Addressed\n{issue_description}\n\n"
            f"### Technical Root-Cause & Resolution\n{explanation}\n\n"
            f"### Verification Guardrails Passed\n"
            f"- AST Syntax & Dependency Blast-Radius Check\n"
            f"- Anti-Cheating Diff Integrity Audit\n"
            f"- Isolated `pytest` Sandbox Execution (All Tests Passing)\n"
        )

        pr = repo.create_pull(
            title=pr_title,
            body=pr_body,
            head=branch_name,
            base=default_branch,
            draft=True,
        )
        return True, pr.html_url

    except GithubException as exc:
        return False, f"GitHub API notice (e.g., read-only third-party repo): {exc.data.get('message', str(exc))}"
    except Exception as exc:
        return False, f"Push/PR skipped (read-only repo or network): {str(exc)}"
