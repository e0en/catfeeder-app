#!/usr/bin/env bash
# One-time migration from the active per-user unit. Run as administrator.
set -euo pipefail
export PATH=/usr/bin:/bin
[[ $EUID == 0 && $# == 2 ]] || { echo "Usage: sudo $0 OWNER STAGE" >&2; exit 1; }
owner=$1
stage=$(realpath -e "$2")
repo=$(dirname "$(dirname "$(realpath -e "$0")")")
uid=$(id -u "$owner")
[[ $uid != 0 && $(stat -c %u "$stage") == "$uid" ]]
app=/opt/catfeeder
state=/var/lib/catfeeder
unit=/etc/systemd/system/catfeeder.service
check=/run/systemd/system/catfeeder-check.service
as_owner() {
    runuser -u "$owner" -- env XDG_RUNTIME_DIR="/run/user/$uid" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@"
}
legacy() { as_owner systemctl --user "$@" catfeeder.service; }
[[ $(legacy show -p WorkingDirectory --value) == "$repo" ]]
legacy is-active --quiet
legacy is-enabled --quiet
[[ -f $repo/feed_times.db && -f $stage/app/catfeeder/secret.py ]]
for path in "$app" "$state" "$unit" "$check"; do
    if [[ -e $path || -L $path ]]; then
        echo "Refusing to overwrite $path" >&2
        exit 1
    fi
done
if getent passwd catfeeder || getent group catfeeder; then
    echo "Review the existing account before migrating" >&2
    exit 1
fi

# Stop the old server only after a sandboxed end-to-end rehearsal succeeds.
switching=false
cleanup() {
    rc=$?
    trap - EXIT
    set +e
    if [[ $switching == true ]]; then
        systemctl disable --now catfeeder.service
        legacy enable --now
    fi
    rm -f "$check" "$app/check-system.py"
    systemctl daemon-reload
    exit "$rc"
}
trap cleanup EXIT
useradd --system --user-group --home-dir "$state" --no-create-home --shell /usr/bin/nologin catfeeder
install -d -o root -g catfeeder -m 0750 "$app"
cp -R --no-preserve=ownership -- "$stage/app/." "$app/"
chown -Rh root:catfeeder "$app"
chmod -R u=rwX,g=rX,o= "$app"
install -m 0644 "$stage/catfeeder.service" "$unit"
install -m 0644 "$repo/scripts/check-system.py" "$app/check-system.py"
sed -e 's/^Type=exec/Type=oneshot/' -e '/^Restart/d' -e '/^StateDirectory/d' \
    -e 's|^ExecStart=.*|ExecStart=/opt/catfeeder/python/bin/python3 -I -B /opt/catfeeder/check-system.py|' \
     "$unit" > "$check"
systemd-analyze verify "$unit" "$check"
systemctl daemon-reload
systemctl start catfeeder-check.service
echo 'Sandbox rehearsal passed'

install -d -o catfeeder -g catfeeder -m 0700 "$state"
switching=true
legacy stop
# The original is retained for rollback. Copy only after all writers have stopped.
as_owner sqlite3 -readonly "$repo/feed_times.db" ".backup '$stage/snapshot.db'"
install -m 0600 -o catfeeder -g catfeeder "$stage/snapshot.db" "$state/feed_times.db"
[[ $(runuser -u catfeeder -- sqlite3 -readonly "$state/feed_times.db" 'PRAGMA integrity_check;') == ok ]]
before=$(as_owner sqlite3 -readonly "$repo/feed_times.db" 'SELECT count(*) FROM feeds;')
after=$(runuser -u catfeeder -- sqlite3 -readonly "$state/feed_times.db" 'SELECT count(*) FROM feeds;')
[[ $before == "$after" ]]
systemctl enable --now catfeeder.service
curl --noproxy '*' -fsS --retry 5 --retry-connrefused --retry-delay 1 --max-time 3 \
    http://127.0.0.1:8000/times -o /dev/null
systemctl is-active --quiet catfeeder.service
legacy disable
switching=false
echo "Migrated $after rows. Original database retained in $repo."
