# Installed dependency audit

The [timer](catfeeder-audit.timer) runs once a day between 04:30 and
05:00 local time and catches up after downtime. The [service](catfeeder-audit.service)
uses a temporary system account. It can read the installed Python runtime
through the feeder group. Its mount namespace hides the app configuration,
database, home directories and Access settings. It runs independently of
the web daemon and needs network access to query vulnerability databases.

The [scanner](../../scripts/audit-system.sh) runs all three checks even if one
fails. Each has a four-minute timeout. Reports stay in the system journal.
The audit does not patch packages, deploy builds or restart feeder services.

| Check | Input |
| --- | --- |
| pip-audit | Installed Python packages under the daemon's private runtime |
| govulncheck | Installed verifier binary, including its Go build version |
| arch-audit | System packages tracked by Arch Linux, including nginx |

## Read the results

```sh
systemctl list-timers catfeeder-audit.timer --no-pager
systemctl show catfeeder-audit.service -p Result -p ExecMainStatus
sudo journalctl -u catfeeder-audit.service -n 80 --no-pager
```

Check the latest run in the journal. Exit code 0 means all checks completed
without findings. Code 1 means at least one scanner reported an advisory.
Both are successful runs for systemd. Code 2 means at least one check was
incomplete, even if another check found issues. Investigate other service
errors separately. Treat scanner matches as leads for review. Confirm
affected versions, platform and available fixes before changing production.

## Review Arch findings

The local `systemd/audit/reviews/*.json` files contain this host's package
inventory and evidence. They are excluded from Git. Back them up privately.
With no reviews, every Arch finding is reported. The installer validates and
copies the files into the root-owned audit installation. After editing them,
run `bash scripts/install-audit.sh --check` and then
`bash scripts/install-audit.sh --apply` to refresh the timer and run a scan.

Each file contains an array of reviews. Group CVEs only when the evidence
covers every listed issue. Record the exact version from `pacman -Q`, the
upstream release or patch, evidence links and a local review date. Use
`fixed` only for verified fixes. The other statuses (`open`, `uncertain`
and `unaffected`) remain visible. This illustrative entry suppresses nothing.

```json
[
  {
    "package": "example",
    "version": "1.2-3",
    "cves": ["CVE-2025-1234"],
    "status": "uncertain",
    "reason": "No upstream fix confirmed for this build.",
    "sources": ["https://example.org/advisory"],
    "review_by": "2027-01-14"
  }
]
```

A fix stops suppressing a finding on the review date or when the installed
version changes. Linux reviews also require the matching running kernel.
The systemd coredump review requires a kernel with pidfd support and the
active `%F` core pattern. Duplicate or malformed reviews fail the scan.
Inspect the original findings with
`/opt/catfeeder-audit/bin/arch-audit --show-cve`. The exception list has
no effect on Python, Go or GitHub checks.

## Install or refresh

Run from the repository root as the checkout owner on the Arch Linux host.
The installer expects the existing daemon and verifier, system Python,
GNU coreutils, jq, uv, Go and a trusted arch-audit executable. Prepare a
fresh tool directory or refresh the tools before reinstalling. Rebuild the
virtual environment after a system Python minor version change.

```sh
tools="$HOME/.local/share/catfeeder-audit-tools"
mkdir -p "$tools/bin"
uv venv --relocatable --python /usr/bin/python "$tools/venv"
uv pip install --python "$tools/venv/bin/python" pip-audit==2.10.1
GOBIN="$tools/bin" go install golang.org/x/vuln/cmd/govulncheck@v1.11.0
install -m755 /usr/bin/arch-audit "$tools/bin/arch-audit"
```

The final command assumes the Arch package is installed. A verified copy
extracted from that package can also be placed in the same directory.
If the tools are already staged, start here.

```sh
bash scripts/install-audit.sh --check
bash scripts/install-audit.sh --apply
```

The [installer](../../scripts/install-audit.sh) copies the tools into a
root-owned directory, enables the timer and runs the first scan. If the
scan fails, check the journal and retry with
`sudo systemctl start catfeeder-audit.service`. The timer remains enabled.
To remove the audit units and installed tools, run
`bash scripts/install-audit.sh --remove`. The user-owned staging directory
and existing journal entries remain.
