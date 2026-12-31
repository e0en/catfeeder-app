"""Check the installed-package audit without contacting vulnerability services."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "audit-system.sh"
CLEAN = '{"dependencies":[{"name":"pkg","version":"1","vulns":[]}]}'
ARCH = '[{"packages":["example"],"severity":"High","issues":["CVE-2025-1234"]}]'
FINDING = '{"dependencies":[{"name":"pkg","version":"1","vulns":[{"id":"CVE-test","fix_versions":["2"]}]}]}'


@pytest.mark.parametrize(
    "report,pip_status,go_status,arch_report,arch_status,expected",
    [
        (CLEAN, 0, 0, "[]", 0, 0),
        (FINDING, 1, 0, "[]", 0, 1),
        (CLEAN, 0, 3, "[]", 0, 1),
        (CLEAN, 0, 0, ARCH, 0, 1),
        ("", 1, 3, ARCH, 0, 2),
        ('{"dependencies":[]}', 0, 0, "[]", 0, 2),
        (FINDING, 1, 1, "[]", 0, 2),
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
        ("pacman", "example 1.2-3", 0),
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


@pytest.mark.parametrize(
    "changes,expected,marker",
    [
        ({}, 0, "1 reviewed fixes"),
        ({"version": "1.2-2"}, 1, "version changed"),
        ({"status": "uncertain"}, 1, "uncertain"),
        ({"status": "open"}, 1, "open"),
        ({"status": "unaffected"}, 1, "unaffected"),
        ({"review_by": "2000-01-01"}, 1, "review due"),
        ({"cves": ["CVE-2025-9999"]}, 1, "unreviewed"),
        ({"sources": []}, 2, "Invalid review"),
        ({"reason": ""}, 2, "Invalid review"),
        ({"cves": ["CVE-2025-1234"] * 2}, 2, "Duplicate"),
    ],
)
def test_arch_exceptions(tmp_path: Path, changes: dict, expected: int, marker: str):
    script = tmp_path / "scripts/review_arch.py"
    script.parent.mkdir()
    shutil.copyfile(SCRIPT.with_name(script.name), script)
    reviews = tmp_path / "systemd/audit/reviews"
    reviews.mkdir(parents=True)
    entry = {
        "package": "example",
        "version": "1.2-3",
        "status": "fixed",
        "sources": ["https://example.org/advisory"],
        "reason": "Fixed in 1.2",
        "review_by": "2099-01-01",
        "cves": ["CVE-2025-1234"],
        **changes,
    }
    (reviews / "test.json").write_text(json.dumps([entry]))
    pacman = tmp_path / "pacman"
    pacman.write_text("#!/bin/sh\necho example 1.2-3\n")
    pacman.chmod(0o700)
    result = subprocess.run(
        [sys.executable, "-I", script],
        env={**os.environ, "PATH": str(tmp_path)},
        input=ARCH,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == expected, result.stderr
    assert marker in result.stdout + result.stderr


def test_mixed_arch_advisories_and_due_date(capsys, monkeypatch):
    import runpy
    from datetime import date

    review = runpy.run_path(str(SCRIPT.with_name("review_arch.py")))
    audit = review["audit"]
    monkeypatch.setattr("platform.release", lambda: "6.18.1-arch1-1")
    versions = {"linux": "6.18.1.arch1-1"}
    deadline = date(2027, 3, 31)
    entry = {"version": versions["linux"], "status": "fixed", "review_by": deadline}
    reviews = {("linux", "CVE-2025-1234"): entry}
    report = [
        {
            "packages": ["linux"],
            "issues": ["CVE-2025-1234", "CVE-2025-5678"],
            "severity": "High",
        }
    ]
    assert audit(report, reviews, versions, date(2027, 3, 30)) == 1
    output = capsys.readouterr().out
    assert "CVE-2025-1234" not in output and "CVE-2025-5678" in output
    assert audit(report, reviews, versions, deadline) == 1
    assert "review due" in capsys.readouterr().out
    monkeypatch.setattr("platform.release", lambda: "6.18.0-arch1-1")
    assert audit(report, reviews, versions, date(2027, 3, 30)) == 1
    assert "runtime changed" in capsys.readouterr().out


def test_coredump_exception_requires_kernel_and_active_pattern(monkeypatch):
    import runpy

    matches = runpy.run_path(str(SCRIPT.with_name("review_arch.py")))["runtime_matches"]
    pattern = "|/usr/lib/systemd/systemd-coredump %P %F"
    monkeypatch.setattr(Path, "read_text", lambda self: pattern)
    monkeypatch.setattr("platform.release", lambda: "6.15.0")
    assert not matches("systemd", "263-1")
    monkeypatch.setattr("platform.release", lambda: "6.16.0")
    assert matches("systemd", "263-1")
    pattern = "|/usr/lib/systemd/systemd-coredump %P"
    assert not matches("systemd", "263-1")
