"""Tests for M06 safe notes, files, and python-docx Word documents."""

from docx import Document

from backend.tools.productivity.notes_files import create_note_or_file, create_word_document
from shared.contracts.tool_contract import ToolExecutionStatus


def test_create_note_or_file_and_reject_traversal(tmp_path) -> None:
    bad = create_note_or_file("../escape.md", "nope", base_dir=tmp_path)
    assert bad.status == ToolExecutionStatus.ERROR
    assert bad.error_code == "path_traversal_rejected"

    abs_outside = create_note_or_file(str(tmp_path.parent / "outside.md"), "nope", base_dir=tmp_path)
    assert abs_outside.status == ToolExecutionStatus.ERROR
    assert abs_outside.error_code == "path_outside_root"

    ok = create_note_or_file("standup/notes", "Built M06", base_dir=tmp_path)
    assert ok.status == ToolExecutionStatus.SUCCESS
    created = tmp_path / "standup" / "notes.md"
    assert created.is_file()
    assert created.read_text(encoding="utf-8") == "Built M06"

    dup = create_note_or_file("standup/notes", "Overwrite?", base_dir=tmp_path, overwrite=False)
    assert dup.status == ToolExecutionStatus.ERROR
    assert dup.error_code == "file_already_exists"


def test_create_word_document_with_python_docx(tmp_path) -> None:
    res = create_word_document(
        "reports/weekly",
        title="Weekly DevMate Report",
        paragraphs=["Completed M06 productivity tools.", "Verified local persistence."],
        base_dir=tmp_path,
    )
    assert res.status == ToolExecutionStatus.SUCCESS
    doc_path = tmp_path / "reports" / "weekly.docx"
    assert doc_path.is_file()

    doc = Document(str(doc_path))
    texts = [p.text for p in doc.paragraphs]
    assert texts[0] == "Weekly DevMate Report"
    assert "Completed M06 productivity tools." in texts
