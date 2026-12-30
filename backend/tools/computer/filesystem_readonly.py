"""M05-D Phase D2 — Strictly scoped, read-only filesystem inspection tool (Ashwin).

Security guarantees:
- Confines all access to the explicitly granted root_dir.
- Rejects absolute paths, drive-qualified paths, UNC paths, and '..' traversal.
- Resolves symlinks and Windows reparse points/junctions before access.
- Verifies regular-file descriptor via os.fstat before reading (reduces TOCTOU window).
- Enforces max_bytes read limit and never writes, deletes, renames, or modifies files.
"""

from __future__ import annotations

import os
from pathlib import Path
import stat

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


DEFAULT_MAX_BYTES = 32768
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


def _is_reparse_point(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junc = getattr(os.path, "isjunction", None)
        if callable(is_junc) and is_junc(path):
            return True
        st = path.lstat()
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def _resolve_scoped_path(
    root_dir: str | Path,
    relative_path: str | Path,
    tool_name: str,
) -> tuple[Path, Path] | ToolAdapterResult:
    try:
        root = Path(root_dir).resolve(strict=True)
    except OSError as exc:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_root",
            error_message=f"Project root does not exist or is inaccessible: {exc}",
        )

    if not root.is_dir():
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_root",
            error_message="Granted root_dir must be a directory.",
        )

    raw_str = str(relative_path)
    if not raw_str or "\x00" in raw_str:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_path",
            error_message="Path must be a non-empty string without null bytes.",
        )

    rel = Path(relative_path)
    if rel.is_absolute() or rel.drive or raw_str.startswith(("\\\\", "//")):
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="path_escape_rejected",
            error_message="Absolute, drive-qualified, or UNC paths are not permitted.",
        )

    if ".." in rel.parts:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="path_escape_rejected",
            error_message="Parent-directory ('..') traversal is not permitted.",
        )

    # Walk each segment to catch intermediate symlinks / Windows junctions escaping root
    cursor = root
    for part in rel.parts:
        if part in ("", "."):
            continue
        cursor = cursor / part
        if _is_reparse_point(cursor):
            try:
                target_resolved = cursor.resolve(strict=True)
            except OSError as exc:
                return ToolAdapterResult(
                    tool_name=tool_name,
                    status=ToolExecutionStatus.ERROR,
                    error_code="path_escape_rejected",
                    error_message=f"Unresolvable symlink/reparse point rejected: {exc}",
                )
            if not target_resolved.is_relative_to(root):
                return ToolAdapterResult(
                    tool_name=tool_name,
                    status=ToolExecutionStatus.ERROR,
                    error_code="path_escape_rejected",
                    error_message="Symlink or Windows junction escapes the granted project root.",
                )

    candidate = root / rel
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="path_not_found",
            error_message=f"Target path does not exist: {exc}",
        )

    if not resolved.is_relative_to(root):
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="path_escape_rejected",
            error_message="Resolved path escapes the granted project root.",
        )

    return root, resolved


def list_project_files(
    root_dir: str | Path,
    relative_path: str = ".",
) -> ToolAdapterResult:
    """List entries inside a directory confined to root_dir."""
    resolved = _resolve_scoped_path(root_dir, relative_path, "list_project_files")
    if isinstance(resolved, ToolAdapterResult):
        return resolved
    root, target = resolved

    if not target.is_dir():
        return ToolAdapterResult(
            tool_name="list_project_files",
            status=ToolExecutionStatus.ERROR,
            error_code="not_a_directory",
            error_message="Target path is not a directory.",
        )

    entries: list[dict[str, object]] = []
    try:
        children = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError as exc:
        return ToolAdapterResult(
            tool_name="list_project_files",
            status=ToolExecutionStatus.ERROR,
            error_code="filesystem_error",
            error_message=f"Failed to list directory: {exc}",
        )

    for item in children:
        try:
            item_resolved = item.resolve(strict=True)
            if not item_resolved.is_relative_to(root):
                continue
            entries.append(
                {
                    "name": item.name,
                    "relative_path": item.relative_to(root).as_posix(),
                    "is_dir": item.is_dir(),
                    "size": item.stat().st_size if item.is_file() else None,
                }
            )
        except OSError:
            continue

    return ToolAdapterResult(
        tool_name="list_project_files",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "root_dir": str(root),
            "directory": target.relative_to(root).as_posix(),
            "entries": entries,
            "count": len(entries),
        },
        evidence=ToolEvidence(
            method="filesystem_readonly",
            details=f"Listed {len(entries)} entries within {root}.",
        ),
    )


def read_project_file(
    root_dir: str | Path,
    relative_path: str,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> ToolAdapterResult:
    """Read up to max_bytes from a regular file confined to root_dir."""
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        return ToolAdapterResult(
            tool_name="read_project_file",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_max_bytes",
            error_message="max_bytes must be a positive integer.",
        )

    resolved = _resolve_scoped_path(root_dir, relative_path, "read_project_file")
    if isinstance(resolved, ToolAdapterResult):
        return resolved
    root, target = resolved

    if not target.is_file():
        return ToolAdapterResult(
            tool_name="read_project_file",
            status=ToolExecutionStatus.ERROR,
            error_code="not_a_file",
            error_message="Target path is not a regular file.",
        )

    try:
        with target.open("rb") as fh:
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode):
                return ToolAdapterResult(
                    tool_name="read_project_file",
                    status=ToolExecutionStatus.ERROR,
                    error_code="not_a_file",
                    error_message="Opened descriptor is not a regular file.",
                )
            total_size = st.st_size
            raw = fh.read(max_bytes)
    except OSError as exc:
        return ToolAdapterResult(
            tool_name="read_project_file",
            status=ToolExecutionStatus.ERROR,
            error_code="filesystem_error",
            error_message=f"Failed to read file: {exc}",
        )

    truncated = total_size > len(raw)
    content = raw.decode("utf-8", errors="replace")
    rel_display = target.relative_to(root).as_posix()

    return ToolAdapterResult(
        tool_name="read_project_file",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "relative_path": rel_display,
            "bytes_read": len(raw),
            "total_bytes": total_size,
            "truncated": truncated,
            "content": content,
        },
        evidence=ToolEvidence(
            method="filesystem_readonly",
            observed_text=content[:500],
            details=f"Read {len(raw)}/{total_size} bytes from {rel_display}.",
        ),
    )
