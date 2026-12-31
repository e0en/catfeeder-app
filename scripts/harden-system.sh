#!/usr/bin/env bash
# One-time upgrade of the installed services. Never replace the app or its data.
set -euo pipefail
cd "$(dirname "$0")/.."
units=/etc/systemd/system
access=catfeeder-access.service
binary=/usr/local/libexec/catfeeder-access
rules=/etc/catfeeder-egress.nft
dropin=$units/catfeeder.service.d/60-hardening.conf
backup=/var/backups/catfeeder-before-hardening
socket=/run/catfeeder-access/auth.sock
[[ $EUID != 0 ]] || { echo 'Run as the checkout owner, without sudo.' >&2; exit 1; }

restore() {
    trap - ERR INT TERM HUP
    echo 'Restoring the previous verifier and network settings.'
    sudo install -m755 "$backup/verifier" "$binary"
    sudo install -m644 "$backup/$access" "$units/$access"
    if sudo test -f "$dropin"; then sudo unlink "$dropin"; fi
    sudo systemctl daemon-reload
    sudo nft destroy table inet catfeeder_egress
    if sudo test -f "$rules"; then sudo unlink "$rules"; fi
    sudo systemctl restart "$access"
    sudo systemctl start catfeeder.service
    sudo mv "$backup" "$backup.restored-$(date +%s)"
}
case ${1:---check} in
    --rollback) sudo -v; restore; exit ;;
    --check|--apply) ;;
    *) echo 'Expected --check, --apply or --rollback' >&2; exit 1 ;;
esac

stage=$(mktemp -d)
trap 'rm -r -- "$stage"' EXIT
systemctl is-active --quiet catfeeder
systemctl is-active --quiet "$access"
getent group http >/dev/null
device=$(sed -nE 's/^IPAddressAllow=([0-9.]+)$/\1/p' "$units/catfeeder.service")
[[ $device =~ ^[0-9]+(\.[0-9]+){3}$ ]]
sed "s/@FEEDER_IPV4@/$device/" systemd/hardening/catfeeder.nft > "$stage/egress.nft"
cat "$units/catfeeder.service" systemd/hardening/limits.conf > "$stage/web.service"
sed "s@/opt/catfeeder/python/bin/python3@$PWD/.venv/bin/python@" "$stage/web.service" > "$stage/check.service"
systemd-analyze verify "$stage/check.service" nginx/access/"$access"
bash scripts/check-egress.sh
(cd nginx/access && go test ./... && CGO_ENABLED=0 go build -mod=readonly -trimpath -o "$stage/verifier" .)
if [[ ${1:---check} == --check ]]; then echo 'Preflight passed.'; exit; fi

sudo -v
sudo systemd-analyze verify "$stage/web.service"
sudo nft --check -f "$stage/egress.nft"
tables=$(sudo nft list tables)
if grep -Fxq 'table inet catfeeder_egress' <<<"$tables" || sudo test -e "$dropin" || sudo test -e "$rules"; then
    echo 'Existing hardening configuration found. Refusing to overwrite.' >&2
    exit 1
fi
sudo mkdir -p /var/backups
sudo mkdir -m700 "$backup"
sudo cp -p "$binary" "$backup/verifier"
sudo cp -p "$units/$access" "$backup/"
echo "Backup: $backup"
trap 'echo "Hardening failed at line $LINENO." >&2; restore; exit 1' ERR INT TERM HUP
sudo install -m644 "$stage/egress.nft" "$rules"
sudo install -Dm644 systemd/hardening/limits.conf "$dropin"
sudo install -m755 "$stage/verifier" "$binary"
sudo install -m644 nginx/access/"$access" "$units/$access"
sudo nft -f "$rules"
sudo systemctl daemon-reload
sudo systemctl restart "$access"

for _ in {1..20}; do
    code=$(sudo -u http curl -qs --noproxy '*' --max-time 2 --unix-socket "$socket" -o /dev/null -w '%{http_code}' http://localhost/ || true)
    [[ $code == 403 ]] && break
    sleep 1
done
[[ $code == 403 ]]
[[ $(sudo stat -c '%G:%a' "$socket") == http:660 ]]
curl -qfsS --noproxy '*' --max-time 5 -o /dev/null http://127.0.0.1:8000/times
[[ $(curl -qsS --noproxy '*' --max-time 5 --resolve puppet.2501.dev:443:127.0.0.1 -o /dev/null -w '%{http_code}' https://puppet.2501.dev/cat-feeder/times) == 403 ]]
# A normal local client can read history. The daemon UID cannot initiate
# that same loopback connection, even though it can respond to it.
if sudo -u catfeeder curl -qs --noproxy '*' --max-time 3 -o /dev/null http://127.0.0.1:8000/times; then
    echo 'Unexpected outbound loopback access.' >&2
    false
fi
sudo nft list chain inet catfeeder_egress daemon | grep -E 'counter packets [1-9][0-9]* '
check_limits() {
    local dir=/sys/fs/cgroup/system.slice/$1.service
    local quota period
    read -r quota period < "$dir/cpu.max" || return 1
    [[ $(<"$dir/memory.max") == "$2" && $(<"$dir/pids.max") == "$3" && $quota != max ]] || return 1
    ((quota * 100 == period * $4))
}
if ! check_limits catfeeder 268435456 64 50; then
    echo 'The running service did not pick up the new cgroup limits.' >&2
    false
fi
check_limits catfeeder-access 134217728 32 25
trap - ERR INT TERM HUP
echo 'Limits, restricted socket, outbound filter, history and origin authentication passed.'
