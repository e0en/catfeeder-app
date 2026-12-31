#!/usr/bin/env bash
# Exit 0 for a complete clean audit, 1 for findings, 2 for any incomplete scan.
set -uo pipefail
umask 077
if (( $# > 1 )); then
    echo "Usage: $0 [site-packages]" >&2
    exit 2
fi
packages=(/opt/catfeeder/python/lib/python*/site-packages)
if (( $# )); then packages=("$1"); fi
report=$(mktemp) || exit 2
trap 'rm -- "$report"' EXIT

audit_python() {
    [[ ${#packages[@]} == 1 && -d ${packages[0]} ]] || return 2
    # pip-audit uses status 1 for both findings and operational failures.
    # Require a complete, nonempty report consistent with its exit status.
    local rc=0
    timeout -k 5s 4m pip-audit --path "${packages[0]}" --strict --format json --progress-spinner off >"$report" || rc=$?
    jq -e --argjson rc "$rc" '
        (.dependencies | type == "array" and length > 0) and
        all(.dependencies[]; .vulns | type == "array") and
        (if any(.dependencies[]; .vulns | length > 0) then $rc == 1 else $rc == 0 end)
    ' "$report" >/dev/null || return 2
    jq -r '.dependencies[] | .name as $n | .version as $v | .vulns[] |
        [$n, $v, .id, (.fix_versions | join(","))] | @tsv' "$report" || return 2
    return "$rc"
}

audit_go() {
    timeout -k 5s 4m govulncheck -mode binary /usr/local/libexec/catfeeder-access
    case $? in
        0) return 0 ;;
        3) return 1 ;;
        *) return 2 ;;
    esac
}

audit_arch() {
    # arch-audit succeeds even when it lists vulnerable packages.
    timeout -k 5s 4m arch-audit --color never --show-cve >"$report" || return 2
    if [[ -s $report ]]; then
        cat "$report" || return 2
        return 1
    fi
}

result=0
record() {
    case $2 in
        0) echo "$1: clean" ;;
        1) echo "$1: findings"; if (( result == 0 )); then result=1; fi ;;
        *) echo "$1: scan failed" >&2; result=2 ;;
    esac
}
audit_python
record python "$?"
audit_go
record go "$?"
audit_arch
record arch "$?"
exit "$result"
