"""M06 System Resource Monitoring via psutil (Ashwin)."""

from __future__ import annotations

import os
import psutil

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def get_system_metrics(
    sample_interval: float = 0.1,
    top_processes: int = 5,
) -> ToolAdapterResult:
    """Collect CPU, memory, disk, battery, and top process metrics via psutil."""
    interval = max(0.0, min(float(sample_interval), 2.0))
    limit = max(1, min(int(top_processes), 20))

    cpu_pct = psutil.cpu_percent(interval=interval)
    cpu_cores = psutil.cpu_count(logical=True)
    mem = psutil.virtual_memory()
    drive_root = os.path.splitdrive(os.getcwd())[0] + os.sep
    disk = psutil.disk_usage(drive_root or "/")
    battery = psutil.sensors_battery()

    processes: list[dict[str, object]] = []
    for proc in psutil.process_iter(["pid", "name", "memory_percent"]):
        try:
            info = proc.info
            processes.append(
                {
                    "pid": info["pid"],
                    "name": info.get("name") or "",
                    "memory_percent": round(float(info.get("memory_percent") or 0.0), 2),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    processes.sort(key=lambda item: float(item["memory_percent"]), reverse=True)
    top = processes[:limit]

    output = {
        "sample_interval_seconds": interval,
        "cpu_percent": cpu_pct,
        "cpu_logical_cores": cpu_cores,
        "memory_total_gb": round(mem.total / (1024**3), 2),
        "memory_used_gb": round(mem.used / (1024**3), 2),
        "memory_percent": mem.percent,
        "disk_root": drive_root or "/",
        "disk_total_gb": round(disk.total / (1024**3), 2),
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "disk_percent": disk.percent,
        "battery_percent": round(battery.percent, 1) if battery is not None else None,
        "battery_plugged": bool(battery.power_plugged) if battery is not None else None,
        "top_processes": top,
    }

    return ToolAdapterResult(
        tool_name="get_system_metrics",
        status=ToolExecutionStatus.SUCCESS,
        output=output,
        evidence=ToolEvidence(
            method="psutil",
            details=f"CPU {cpu_pct}%, RAM {mem.percent}%, Disk {disk.percent}%.",
        ),
    )
