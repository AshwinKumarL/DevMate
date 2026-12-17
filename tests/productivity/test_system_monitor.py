"""Tests for M06 psutil system resource monitoring."""

from backend.tools.productivity.system_monitor import get_system_metrics
from shared.contracts.tool_contract import ToolExecutionStatus


def test_get_system_metrics_returns_cpu_ram_disk_and_processes() -> None:
    res = get_system_metrics(sample_interval=0.05, top_processes=3)
    assert res.status == ToolExecutionStatus.SUCCESS
    assert isinstance(res.output["cpu_percent"], float)
    assert res.output["cpu_logical_cores"] >= 1
    assert res.output["memory_total_gb"] > 0
    assert res.output["disk_total_gb"] > 0
    assert len(res.output["top_processes"]) <= 3
    assert res.evidence is not None
    assert res.evidence.method == "psutil"
