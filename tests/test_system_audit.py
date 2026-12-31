"""Check the installed-package audit without contacting vulnerability services."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "audit-system.sh"
CLEAN = '{"dependencies":[{"name":"pkg","version":"1","vulns":[]}]}'
FINDING = '{"dependencies":[{"name":"pkg","version":"1","vulns":[{"id":"CVE-test","fix_versions":["2"]}]}]}'


@pytest.mark.parametrize(
    "report,pip_status,go_status,arch_report,arch_status,expected",
    [
        (CLEAN, 0, 0, "", 0, 0),
        (FINDING, 1, 0, "", 0, 1),
        (CLEAN, 0, 3, "", 0, 1),
        (CLEAN, 0, 0, "nginx CVE-test", 0, 1),
        ("", 1, 3, "nginx CVE-test", 0, 2),
        ('{"dependencies":[]}', 0, 0, "", 0, 2),
        (FINDING, 1, 1, "", 0, 2),
        (CLEAN, 0, 0, "", 1, 2),
    ],
)
def test_audit_exit_status(
    tmp_path: Path,
    report: str,
    pip_status: int,
    go_status: int,
    arch_report: str,
    arch_status: int,
    expected: int,
) -> None:
    packages = tmp_path / "site-packages"
    packages.mkdir()
    for name, output, status in [
        ("pip-audit", report, pip_status),
        ("govulncheck", "", go_status),
        ("arch-audit", arch_report, arch_status),
    ]:
        tool = tmp_path / name
        tool.write_text(f"#!/bin/sh\nprintf '%s' '{output}'\nexit {status}\n")
        tool.chmod(0o700)

    result = subprocess.run(
        ["bash", SCRIPT, packages],
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == expected, result.stderr
    for target in ("python", "go", "arch"):
        assert f"{target}:" in result.stdout + result.stderr
    if report == FINDING:
        assert "pkg\t1\tCVE-test\t2" in result.stdout
