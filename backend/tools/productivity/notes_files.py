"""M06 Safe Note, File, and Word Document Creation (Ashwin)."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def _default_notes_root() -> Path:
    docs = Path.home() / "Documents" / "DevMateNotes"
    docs.mkdir(parents=True, exist_ok=True)
    return docs.resolve()


def _resolve_safe_destination(
    destination: str,
    base_dir: str | Path | None = None,
    default_suffix: str | None = None,
) -> tuple[Path | None, ToolAdapterResult | None]:
    raw = (destination or "").strip()
    if not raw:
        return None, ToolAdapterResult(
            tool_name="notes_files",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_destination",
            error_message="Destination path must be non-empty.",
        )

    if ".." in Path(raw).parts:
        return None, ToolAdapterResult(
            tool_name="notes_files",
            status=ToolExecutionStatus.ERROR,
            error_code="path_traversal_rejected",
            error_message="Path traversal ('..') is not permitted.",
        )

    root = Path(base_dir).resolve() if base_dir is not None else _default_notes_root()
    root.mkdir(parents=True, exist_ok=True)

    candidate = Path(raw)
    if candidate.is_absolute():
        if base_dir is not None:
            resolved = candidate.resolve()
            try:
                resolved.relative_to(root)
            except ValueError:
                return None, ToolAdapterResult(
                    tool_name="notes_files",
                    status=ToolExecutionStatus.ERROR,
                    error_code="path_outside_root",
                    error_message=f"Absolute path '{raw}' is outside authorized root '{root}'.",
                )
        else:
            return None, ToolAdapterResult(
                tool_name="notes_files",
                status=ToolExecutionStatus.ERROR,
                error_code="path_outside_root",
                error_message="Use a relative filename/path or provide an explicit base_dir.",
            )
    else:
        resolved = (root / candidate).resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            return None, ToolAdapterResult(
                tool_name="notes_files",
                status=ToolExecutionStatus.ERROR,
                error_code="path_traversal_rejected",
                error_message="Resolved path escaped base directory.",
            )

    if default_suffix and resolved.suffix == "":
        resolved = resolved.with_suffix(default_suffix)

    return resolved, None


def create_note_or_file(
    destination: str,
    content: str,
    base_dir: str | Path | None = None,
    overwrite: bool = False,
) -> ToolAdapterResult:
    """Create a text/markdown note or file at a validated path and verify readback."""
    dest, err = _resolve_safe_destination(destination, base_dir=base_dir, default_suffix=".md")
    if err is not None or dest is None:
        assert err is not None
        return err.model_copy(update={"tool_name": "create_note_or_file"})

    if dest.exists() and not overwrite:
        return ToolAdapterResult(
            tool_name="create_note_or_file",
            status=ToolExecutionStatus.ERROR,
            error_code="file_already_exists",
            error_message=f"File '{dest}' already exists and overwrite=False.",
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")

    if not dest.is_file():
        return ToolAdapterResult(
            tool_name="create_note_or_file",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message=f"Created file '{dest}' could not be verified on disk.",
        )

    readback = dest.read_text(encoding="utf-8")
    if readback != content:
        return ToolAdapterResult(
            tool_name="create_note_or_file",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="File content readback did not match written content.",
        )

    size_bytes = dest.stat().st_size
    return ToolAdapterResult(
        tool_name="create_note_or_file",
        status=ToolExecutionStatus.SUCCESS,
        output={"path": str(dest), "bytes": size_bytes},
        evidence=ToolEvidence(
            method="filesystem",
            observed_text=readback[:200],
            details=f"Verified created file {dest} ({size_bytes} bytes).",
        ),
    )


def create_word_document(
    destination: str,
    title: str,
    paragraphs: list[str] | None = None,
    base_dir: str | Path | None = None,
    overwrite: bool = False,
) -> ToolAdapterResult:
    """Create a .docx Word document using python-docx and verify by re-opening."""
    dest, err = _resolve_safe_destination(destination, base_dir=base_dir, default_suffix=".docx")
    if err is not None or dest is None:
        assert err is not None
        return err.model_copy(update={"tool_name": "create_word_document"})

    if dest.exists() and not overwrite:
        return ToolAdapterResult(
            tool_name="create_word_document",
            status=ToolExecutionStatus.ERROR,
            error_code="file_already_exists",
            error_message=f"Document '{dest}' already exists and overwrite=False.",
        )

    clean_title = (title or "").strip()
    if not clean_title:
        return ToolAdapterResult(
            tool_name="create_word_document",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_title",
            error_message="Document title must be non-empty.",
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(clean_title, level=1)
    body_paragraphs = [p for p in (paragraphs or []) if isinstance(p, str) and p.strip()]
    for para in body_paragraphs:
        doc.add_paragraph(para)
    doc.save(str(dest))

    # Post-action verification: re-open via python-docx and check heading/paragraphs
    try:
        reopened = Document(str(dest))
        texts = [p.text for p in reopened.paragraphs]
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="create_word_document",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message=f"Saved .docx failed verification: {exc}",
        )

    if clean_title not in texts:
        return ToolAdapterResult(
            tool_name="create_word_document",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Saved .docx did not contain expected heading text.",
        )

    size_bytes = dest.stat().st_size
    return ToolAdapterResult(
        tool_name="create_word_document",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "path": str(dest),
            "bytes": size_bytes,
            "paragraph_count": len(texts),
        },
        evidence=ToolEvidence(
            method="python_docx",
            observed_text=clean_title,
            details=f"Verified .docx at {dest} ({len(texts)} paragraphs, {size_bytes} bytes).",
        ),
    )
