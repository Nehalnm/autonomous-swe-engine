import re
from typing import Optional, Tuple
from github import Github, GithubException


def fetch_github_issue(issue_url: str, github_token: Optional[str] = None) -> Tuple[bool, str, str, str]:
    """
    Parses a GitHub Issue URL (e.g., https://github.com)
    and fetches (success, repo_url, formatted_issue_text, status_message).
    """
    match = re.search(r"github\.com/([^/]+/[^/]+)/issues/(\d+)", issue_url.strip())
    if not match:
        return False, "", "", "Invalid GitHub Issue URL format. Expected: https://github.com"

    owner_repo = match.group(1)
    issue_num = int(match.group(2))
    repo_url = f"https://github.com{owner_repo}"

    try:
        gh = Github(github_token) if github_token else Github()
        repo = gh.get_repo(owner_repo)
        issue = repo.get_issue(number=issue_num)

        labels = ", ".join(lbl.name for lbl in issue.labels) if issue.labels else "none"
        formatted_issue = (
            f"GitHub Issue #{issue.number}: {issue.title}\n"
            f"Labels: {labels}\n\n"
            f"{issue.body or 'No additional body provided.'}"
        )
        return True, repo_url, formatted_issue, f"Fetched Issue #{issue.number}: {issue.title}"

    except GithubException as exc:
        msg = exc.data.get("message", str(exc)) if hasattr(exc, "data") else str(exc)
        return False, repo_url, "", f"GitHub API error: {msg}"
    except Exception as exc:
        return False, repo_url, "", f"Failed to fetch issue: {str(exc)}"
