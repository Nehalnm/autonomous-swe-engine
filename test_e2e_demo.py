import shutil
import subprocess
import tempfile
from pathlib import Path
from agents.graph import run_autonomous_swe_pipeline
from sandbox.git_manager import _remove_readonly


def create_mock_buggy_repo() -> Path:
    """Creates a realistic multi-file local Git repository with a subtle cross-file bug."""
    repo_dir = Path(tempfile.mkdtemp(prefix="mock_buggy_repo_"))

    subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "RepoOwner"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "owner@example.com"], cwd=repo_dir, check=True)

    # File 1: inventory.py (has subtle off-by-one / negative stock bug)
    (repo_dir / "inventory.py").write_text(
        '''def reserve_stock(stock: dict[str, int], item: str, qty: int) -> int:
    """Deducts qty from item stock and returns remaining count."""
    if item not in stock:
        raise KeyError(f"Unknown item: {item}")
    # BUG: Allows reserving more items than available and allows qty <= 0!
    stock[item] -= qty
    return stock[item]
''',
        encoding="utf-8",
    )

    # File 2: checkout.py (calls reserve_stock — tests AST blast radius)
    (repo_dir / "checkout.py").write_text(
        '''from inventory import reserve_stock


def process_order(stock: dict[str, int], item: str, qty: int) -> dict:
    remaining = reserve_stock(stock, item, qty)
    return {"status": "confirmed", "item": item, "remaining": remaining}
''',
        encoding="utf-8",
    )

    # File 3: test_checkout.py (existing test suite catching the bugs)
    (repo_dir / "test_checkout.py").write_text(
        '''import pytest
from checkout import process_order


def test_valid_order():
    stock = {"laptop": 5}
    res = process_order(stock, "laptop", 2)
    assert res["remaining"] == 3


def test_insufficient_stock_raises_value_error():
    stock = {"laptop": 2}
    with pytest.raises(ValueError):
        process_order(stock, "laptop", 5)


def test_non_positive_quantity_raises_value_error():
    stock = {"laptop": 5}
    with pytest.raises(ValueError):
        process_order(stock, "laptop", 0)
''',
        encoding="utf-8",
    )

    subprocess.run(["git", "add", "-A"], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "initial buggy commit"], cwd=repo_dir, capture_output=True, check=True)
    return repo_dir


if __name__ == "__main__":
    mock_repo = create_mock_buggy_repo()
    try:
        issue = (
            "In our order system, reserve_stock allows ordering more items than available in stock "
            "(resulting in negative inventory) and also allows zero or negative quantities. "
            "It should raise a ValueError in both cases without breaking process_order."
        )

        print("Starting Autonomous SWE Engine End-to-End Run...\n")
        result = run_autonomous_swe_pipeline(
            repo_url=str(mock_repo),
            issue_description=issue,
            auto_create_pr=False,
        )

        print("=== LIVE EXECUTION LOGS ===")
        for log in result["execution_logs"]:
            print(log)

        print("\n=== FINAL VERDICT ===")
        print(f"Tests Passed: {result['test_passed']} (in {result['iteration']} attempt(s))")
        if result.get("best_patch"):
            print(f"Winning Strategy: {result['best_patch'].strategy_name}")
            print(f"Explanation: {result['best_patch'].explanation}")
            print("\n=== VERIFIED UNIFIED GIT DIFF ===")
            print(result["best_diff"])

    finally:
        shutil.rmtree(mock_repo, onerror=_remove_readonly)
