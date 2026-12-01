import subprocess
import tempfile
from pathlib import Path
from typing import Dict


PRESET_SCENARIOS: Dict[str, dict] = {
    "🛒 Cross-File Business Logic Bug": {
        "tag": "Blast-Radius & Validation",
        "issue": (
            "In our order system, `reserve_stock` allows ordering more items than available in stock "
            "(causing negative inventory) and allows zero or negative quantities. "
            "Raise a `ValueError` in both cases without breaking `process_order`."
        ),
        "files": {
            "inventory.py": '''def reserve_stock(stock: dict[str, int], item: str, qty: int) -> int:
    """Deducts qty from item stock and returns remaining count."""
    if item not in stock:
        raise KeyError(f"Unknown item: {item}")
    stock[item] -= qty
    return stock[item]
''',
            "checkout.py": '''from inventory import reserve_stock


def process_order(stock: dict[str, int], item: str, qty: int) -> dict:
    remaining = reserve_stock(stock, item, qty)
    return {"status": "confirmed", "item": item, "remaining": remaining}
''',
            "test_checkout.py": '''import pytest
from checkout import process_order


def test_valid_order():
    stock = {"laptop": 5}
    assert process_order(stock, "laptop", 2)["remaining"] == 3


def test_insufficient_stock():
    with pytest.raises(ValueError):
        process_order({"laptop": 2}, "laptop", 5)


def test_non_positive_qty():
    with pytest.raises(ValueError):
        process_order({"laptop": 5}, "laptop", 0)
''',
        },
    },
    "🔐 Critical SQL Injection & Auth Flaw": {
        "tag": "DevSecOps & Parameterized Queries",
        "issue": (
            "Security audit found two critical bugs in `auth_service.py`: "
            "1) `authenticate_user` builds a SQL query via unsafe string formatting (vulnerable to `' OR '1'='1` SQL injection). "
            "2) Empty or whitespace-only passwords bypass validation if a matching hash exists. "
            "Fix both using parameterized SQLite queries (`?`) and strict input checks while keeping `login_endpoint` compatible."
        ),
        "files": {
            "auth_service.py": '''import sqlite3


def authenticate_user(conn: sqlite3.Connection, username: str, password: str) -> bool:
    cursor = conn.cursor()
    # VULNERABLE: Direct string interpolation allows SQL injection
    query = f"SELECT id FROM users WHERE username = '{username}' AND password = '{password}'"
    cursor.execute(query)
    return cursor.fetchone() is not None
''',
            "api_routes.py": '''import sqlite3
from auth_service import authenticate_user


def login_endpoint(conn: sqlite3.Connection, payload: dict) -> dict:
    user = payload.get("username", "")
    pwd = payload.get("password", "")
    if authenticate_user(conn, user, pwd):
        return {"authenticated": True, "user": user}
    return {"authenticated": False, "user": None}
''',
            "test_auth.py": '''import sqlite3
from api_routes import login_endpoint


def _setup_db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, password TEXT)")
    conn.execute("INSERT INTO users (username, password) VALUES ('alice', 's3cr3t')")
    conn.commit()
    return conn


def test_valid_login():
    conn = _setup_db()
    assert login_endpoint(conn, {"username": "alice", "password": "s3cr3t"})["authenticated"] is True


def test_sql_injection_blocked():
    conn = _setup_db()
    res = login_endpoint(conn, {"username": "alice' OR '1'='1", "password": "wrong"})
    assert res["authenticated"] is False


def test_empty_password_rejected():
    conn = _setup_db()
    assert login_endpoint(conn, {"username": "alice", "password": ""})["authenticated"] is False
''',
        },
    },
    "💳 Financial Ledger Precision Bug": {
        "tag": "Decimal Arithmetic & Overdraft Guard",
        "issue": (
            "In `ledger.py`, `transfer_funds` uses binary float math causing rounding drift (e.g., 0.1 + 0.2 != 0.3), "
            "allows transferring negative/zero amounts, and permits overdrafts when `balance < amount`. "
            "Fix `transfer_funds` using `Decimal` rounding to 2 decimal places and raise `ValueError` on invalid or overdraft transfers."
        ),
        "files": {
            "ledger.py": '''def transfer_funds(accounts: dict[str, float], sender: str, receiver: str, amount: float) -> tuple[float, float]:
    if sender not in accounts or receiver not in accounts:
        raise KeyError("Account not found")
    accounts[sender] = accounts[sender] - amount
    accounts[receiver] = accounts[receiver] + amount
    return accounts[sender], accounts[receiver]
''',
            "payments.py": '''from ledger import transfer_funds


def execute_payout(accounts: dict[str, float], from_acct: str, to_acct: str, amount: float) -> dict:
    new_sender_bal, new_receiver_bal = transfer_funds(accounts, from_acct, to_acct, amount)
    return {"sender_balance": new_sender_bal, "receiver_balance": new_receiver_bal}
''',
            "test_payments.py": '''import pytest
from payments import execute_payout


def test_exact_decimal_precision():
    accts = {"alice": 0.30, "bob": 0.00}
    res = execute_payout(accts, "alice", "bob", 0.10)
    assert res["sender_balance"] == 0.20
    assert res["receiver_balance"] == 0.10


def test_overdraft_blocked():
    accts = {"alice": 50.00, "bob": 10.00}
    with pytest.raises(ValueError):
        execute_payout(accts, "alice", "bob", 75.00)


def test_negative_transfer_blocked():
    accts = {"alice": 50.00, "bob": 10.00}
    with pytest.raises(ValueError):
        execute_payout(accts, "alice", "bob", -20.00)
''',
        },
    },
}


def build_preset_repo(preset_name: str) -> Path:
    """Materializes a selected preset scenario into a clean temporary Git repository."""
    scenario = PRESET_SCENARIOS[preset_name]
    repo_dir = Path(tempfile.mkdtemp(prefix="swe_preset_"))

    subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "BenchmarkOwner"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "bench@example.com"], cwd=repo_dir, check=True)

    for rel_path, content in scenario["files"].items():
        file_path = repo_dir / rel_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

    subprocess.run(["git", "add", "-A"], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "initial benchmark state"], cwd=repo_dir, capture_output=True, check=True)
    return repo_dir
