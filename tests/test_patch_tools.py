from pathlib import Path

import pytest

from agents.state import CandidatePatch, FileSearchReplace
from agents.tools import apply_candidate_patch, load_target_files


def candidate(*edits: FileSearchReplace) -> CandidatePatch:
    return CandidatePatch(
        strategy_name="test",
        explanation="test patch",
        edits=list(edits),
    )


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "../workspace-escape/secret.txt",
        "..\\workspace-escape\\secret.txt",
        ".git/config",
        "nested/.GIT/config",
        "C:\\outside\\secret.txt",
    ],
)
def test_patch_rejects_paths_outside_workspace_or_in_git_metadata(tmp_path, unsafe_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    applied, modified, message = apply_candidate_patch(
        workspace,
        candidate(FileSearchReplace(file_path=unsafe_path, search_block="", replace_block="bad")),
    )

    assert not applied
    assert not modified
    assert "Security error" in message
    assert list(workspace.rglob("*")) == []


def test_loader_rejects_sibling_path_sharing_workspace_prefix(tmp_path):
    workspace = tmp_path / "repo"
    sibling = tmp_path / "repo-secret"
    workspace.mkdir()
    sibling.mkdir()
    (sibling / "secret.py").write_text("secret = True\n", encoding="utf-8")

    result = load_target_files(workspace, ["../repo-secret/secret.py"])

    assert result == "No existing target files loaded."


def test_invalid_later_edit_does_not_write_earlier_edit(tmp_path):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    existing = workspace / "module.py"
    existing.write_text("value = 1\n", encoding="utf-8")

    applied, modified, message = apply_candidate_patch(
        workspace,
        candidate(
            FileSearchReplace(file_path="module.py", search_block="value = 1", replace_block="value = 2"),
            FileSearchReplace(file_path="missing.py", search_block="old", replace_block="new"),
        ),
    )

    assert not applied
    assert not modified
    assert "Target file not found" in message
    assert existing.read_text(encoding="utf-8") == "value = 1\n"


def test_patch_edits_and_appends_verification_test(tmp_path):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "module.py").write_text("value = 1\n", encoding="utf-8")
    test_file = workspace / "tests" / "test_existing.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_existing():\n    assert True\n", encoding="utf-8")

    applied, modified, _ = apply_candidate_patch(
        workspace,
        CandidatePatch(
            strategy_name="test",
            explanation="test patch",
            edits=[FileSearchReplace(file_path="module.py", search_block="value = 1", replace_block="value = 2")],
            new_test_code="\ndef test_generated():\n    assert True\n",
            test_file_path="tests/test_existing.py",
        ),
    )

    assert applied
    assert modified == ["module.py", "tests/test_existing.py"]
    assert (workspace / "module.py").read_text(encoding="utf-8") == "value = 2\n"
    assert "def test_existing" in test_file.read_text(encoding="utf-8")
    assert "def test_generated" in test_file.read_text(encoding="utf-8")
