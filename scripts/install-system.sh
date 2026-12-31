#!/usr/bin/env bash
# Build as the checkout owner. Only the final installation needs administrator access.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $EUID == 0 || $# -gt 1 || ( $# == 1 && $1 != --check ) ]]; then
    echo "Run $0 [--check] as the current service owner." >&2
    exit 1
fi
umask 077
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
app=$stage/app
mkdir -p "$app/catfeeder"
py=$(readlink -f .venv/bin/python)
prefix=$("$py" -I -c 'import sys; print(sys.prefix)')
[[ $prefix == "$(uv python dir)"/* ]] || { echo "Use uv-managed Python." >&2; exit 1; }
cp -a "$prefix" "$app/python"
runtime=$app/python/bin/python3
packages=$("$runtime" -I -c 'import site; print(site.getsitepackages()[0])')
[[ $packages == "$app/python/"* ]]
uv export --quiet --locked --no-dev --no-emit-project --format requirements.txt -o "$stage/requirements.txt"
uv pip install --quiet --python "$runtime" --target "$packages" --link-mode copy --require-hashes \
    --no-deps --only-binary :all: -r "$stage/requirements.txt"
cp catfeeder/{app,database,http_client}.py "$app/catfeeder/"
cp -R static "$app/"
.venv/bin/python -B - "$stage" <<'PY'
import ipaddress
from pathlib import Path
import sys
from urllib.parse import urlsplit
from catfeeder import secret

stage = Path(sys.argv[1])
device = ipaddress.IPv4Address(urlsplit(secret.ENDPOINT).hostname)
if Path(secret.DB_FILE).resolve() != Path("feed_times.db").resolve():
    raise SystemExit("Check the source database location before migrating")
(stage / "app/catfeeder/secret.py").write_text(
    f"import os\nENDPOINT = {secret.ENDPOINT!r}\n"
    'DB_FILE = os.path.join(os.environ["STATE_DIRECTORY"], "feed_times.db")\n'
)
unit = Path("systemd/system/catfeeder.service").read_text()
(stage / "catfeeder.service").write_text(unit.replace("@FEEDER_IPV4@", str(device)))
PY
sed "s|/opt/catfeeder|$app|g" "$stage/catfeeder.service" > "$stage/check.service"
systemd-analyze verify "$stage/check.service"

(cd "$app" && "$runtime" -IB "$OLDPWD/scripts/check-system.py")
if [[ ${1:-} != --check ]]; then
    sudo "$PWD/scripts/migrate-system.sh" "$(id -un)" "$stage"
    systemctl is-active catfeeder.service
fi
