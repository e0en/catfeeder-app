"""Filter arch-audit JSON against local, version-specific remediation evidence."""

import json
import platform
import re
import subprocess
import sys
from datetime import date
from pathlib import Path


def load_reviews(directory: Path) -> dict[tuple[str, str], dict]:
    reviews = {}
    for path in sorted(directory.glob("*.json")):
        entries = json.loads(path.read_text())
        if not isinstance(entries, list):
            raise TypeError(f"Expected a list in {path.name}")
        for entry in entries:
            if not (
                entry["status"] in {"fixed", "open", "uncertain", "unaffected"}
                and entry["package"].strip()
                and entry["version"].strip()
                and entry["reason"].strip()
                and isinstance(entry["sources"], list)
                and entry["sources"]
                and all(url.startswith("https://") for url in entry["sources"])
                and isinstance(entry["cves"], list)
                and entry["cves"]
            ):
                raise ValueError(f"Invalid review in {path.name}")
            entry["review_by"] = date.fromisoformat(entry["review_by"])
            for cve in entry["cves"]:
                key = entry["package"], cve
                if key in reviews or not re.fullmatch(r"CVE-\d{4}-\d{4,}", cve):
                    raise ValueError(f"Duplicate or invalid review: {key}")
                reviews[key] = entry
    return reviews


def runtime_matches(package: str, version: str) -> bool:
    release = platform.release()
    if package == "linux":
        return release == version.replace(".arch", "-arch")
    if package == "systemd":
        # The coredump fix requires pidfd support and an active %F argument.
        pattern = Path("/proc/sys/kernel/core_pattern").read_text().split()
        return (
            tuple(map(int, release.split(".")[:2])) >= (6, 16)
            and pattern[:1] == ["|/usr/lib/systemd/systemd-coredump"]
            and "%F" in pattern
        )
    return True


def decision(package: str, version: str, review: dict | None, today: date) -> str:
    if not review:
        return "unreviewed"
    if review["version"] != version:
        return "version changed"
    if today >= review["review_by"]:
        return "review due"
    if review["status"] == "fixed" and not runtime_matches(package, version):
        return "runtime changed"
    return review["status"]


def audit(report: list, reviews: dict, versions: dict, today: date) -> int:
    if not isinstance(report, list):
        raise TypeError("Expected an arch-audit array")
    findings = suppressed = 0
    for group in report:
        packages, issues = group["packages"], group["issues"]
        if not (isinstance(packages, list) and packages and isinstance(issues, list)):
            raise ValueError("Malformed Arch advisory")
        for package in packages:
            version = versions[package]
            for issue in issues or [group["name"]]:
                status = decision(
                    package, version, reviews.get((package, issue)), today
                )
                if status == "fixed":
                    suppressed += 1
                else:
                    findings += 1
                    print(package, version, issue, group["severity"], status)
    print(f"arch: {findings} outstanding, {suppressed} reviewed fixes")
    return int(findings > 0)


def main() -> int:
    directory = Path(__file__).resolve().parents[1] / "systemd/audit/reviews"
    reviews = load_reviews(directory)
    if sys.argv[1:] == ["--check"]:
        print(f"Validated {len(reviews)} local Arch reviews.")
        return 0
    installed = subprocess.check_output(["pacman", "-Q"], text=True)
    versions = dict(line.split() for line in installed.splitlines())
    return audit(json.load(sys.stdin), reviews, versions, date.today())


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
    ) as error:
        print(f"Arch review failed: {error}", file=sys.stderr)
        sys.exit(2)
