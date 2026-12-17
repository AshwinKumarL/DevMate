"""Deterministic security and functional tests for M05-D filesystem_readonly.py."""

import os
from pathlib import Path

from backend.tools.computer import filesystem_readonly
from backend.tools.computer.filesystem_readonly import (
    list_project_files,
    read_project_file,
)
from shared.contracts.tool_contract import ToolExecutionStatus


def test_list_and_read_within_granted_root(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / "src").mkdir()
    target = project / "src" / "app.py"
    target.write_text("print('hello devmate')\n", encoding="utf-8")

    listed = list_project_files(project, "src")
    assert listed.status == ToolExecutionStatus.SUCCESS
    assert listed.output["count"] == 1
    assert listed.output["entries"][0]["name"] == "app.py"

    read = read_project_file(project, "src/app.py")
    assert read.status == ToolExecutionStatus.SUCCESS
    assert "hello devmate" in read.output["content"]
    assert read.output["truncated"] is False


def test_rejects_traversal_absolute_unc_and_directory_as_file(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / "sub").mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP_SECRET", encoding="utf-8")

    traversal = read_project_file(project, "../secret.txt")
    assert traversal.status == ToolExecutionStatus.ERROR
    assert traversal.error_code == "path_escape_rejected"

    abs_attempt = read_project_file(project, str(secret))
    assert abs_attempt.status == ToolExecutionStatus.ERROR
    assert abs_attempt.error_code == "path_escape_rejected"

    unc_attempt = read_project_file(project, "\\\\server\\share\\file.txt")
    assert unc_attempt.status == ToolExecutionStatus.ERROR
    assert unc_attempt.error_code == "path_escape_rejected"

    dir_as_file = read_project_file(project, "sub")
    assert dir_as_file.status == ToolExecutionStatus.ERROR
    assert dir_as_file.error_code == "not_a_file"


def test_rejects_reparse_point_and_symlink_escape_without_elevation(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("OUTSIDE_DATA", encoding="utf-8")
    escape_link = project / "escape.txt"
    escape_link.write_text("placeholder", encoding="utf-8")

    # Simulate a symlink/junction inside project resolving outside granted root
    orig_resolve = Path.resolve

    def _fake_resolve(self: Path, strict: bool = False) -> Path:
        if self.name == "escape.txt":
            return orig_resolve(outside, strict=strict)
        return orig_resolve(self, strict=strict)

    monkeypatch.setattr(filesystem_readonly, "_is_reparse_point", lambda p: p.name == "escape.txt")
    monkeypatch.setattr(Path, "resolve", _fake_resolve)

    escaped = read_project_file(project, "escape.txt")
    assert escaped.status == ToolExecutionStatus.ERROR
    assert escaped.error_code == "path_escape_rejected"


def test_enforces_max_bytes_limit_and_read_only(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    big = project / "big.txt"
    big.write_text("A" * 200, encoding="utf-8")

    read = read_project_file(project, "big.txt", max_bytes=50)
    assert read.status == ToolExecutionStatus.SUCCESS
    assert read.output["bytes_read"] == 50
    assert read.output["total_bytes"] == 200
    assert read.output["truncated"] is True
    assert big.read_text(encoding="utf-8") == "A" * 200
    assert read_project_file(project, "big.txt", max_bytes=0).error_code == "invalid_max_bytes"
    assert read_project_file(tmp_path / "missing_root", "big.txt").error_code == "invalid_root"
