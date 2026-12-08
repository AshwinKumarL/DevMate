"""M05 Windows UI Automation proof-of-concept.

Inspects running top-level windows and probes accessible UIA controls on target
developer applications (starting with Antigravity) without modifying app state.
"""

from dataclasses import asdict, dataclass
import json
from typing import Any

from pywinauto import Desktop


TARGET_PATTERNS = ("antigravity", "visual studio code", "opencode", "codex", "chrome", "edge")


@dataclass
class WindowInspection:
    title: str
    class_name: str
    process_id: int
    control_count_sampled: int
    sample_controls: list[dict[str, str]]
    uia_accessible: bool
    notes: str = ""


def inspect_target_windows(max_controls: int = 40, desktop: Any = None) -> dict[str, Any]:
    """Discover top-level UIA windows matching target apps and sample their accessible controls."""
    uia_desktop = desktop or Desktop(backend="uia")
    all_windows = list(uia_desktop.windows())

    if not all_windows:
        return {
            "status": "unsupported_session",
            "reason": "UIA returned 0 top-level windows (desktop may be locked or running in a non-interactive session).",
            "windows": [],
        }

    results: list[dict[str, Any]] = []
    for win in all_windows:
        try:
            title = (win.window_text() or "").strip()
            if not title:
                continue
            lowered = title.lower()
            if not any(pat in lowered for pat in TARGET_PATTERNS):
                continue

            class_name = win.class_name() or ""
            pid = win.process_id()
            sampled: list[dict[str, str]] = []
            notes = ""

            try:
                descendants = win.descendants()
                for ctrl in descendants[:max_controls]:
                    info = ctrl.element_info
                    ctrl_type = getattr(info, "control_type", "") or ""
                    ctrl_name = (getattr(info, "name", "") or "").strip()
                    auto_id = getattr(info, "automation_id", "") or ""
                    if ctrl_name or auto_id:
                        sampled.append(
                            {
                                "control_type": str(ctrl_type),
                                "name": ctrl_name[:80],
                                "automation_id": str(auto_id)[:60],
                            }
                        )
                uia_ok = len(sampled) > 0
                if not uia_ok:
                    notes = "Window found, but descendants yielded no named/automation_id controls in sample."
            except Exception as exc:
                uia_ok = False
                notes = f"UIA descendant inspection error: {exc}"

            results.append(
                asdict(
                    WindowInspection(
                        title=title,
                        class_name=class_name,
                        process_id=pid,
                        control_count_sampled=len(sampled),
                        sample_controls=sampled[:15],
                        uia_accessible=uia_ok,
                        notes=notes,
                    )
                )
            )
        except Exception:
            continue

    return {
        "status": "ok",
        "total_top_level_windows": len(all_windows),
        "windows": results,
    }


if __name__ == "__main__":
    print(json.dumps(inspect_target_windows(), indent=2))
