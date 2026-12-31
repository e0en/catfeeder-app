#!/usr/bin/env bash
# Isolate every network request, including the mock feed and log writes.
set -euo pipefail
cd "$(dirname "$0")/.."
exec unshare --user --map-root-user --net bash -s <<'ISOLATED'
set -euo pipefail
ip link set lo up
stage=$(mktemp -d)
trap 'rm -r -- "$stage"' EXIT
python=$PWD/.venv/bin/python
sed 's/@FEEDER_IPV4@/127.0.0.2/; s/skuid "catfeeder"/skuid 0/' \
    systemd/hardening/catfeeder.nft > "$stage/test.nft"
nft -f "$stage/test.nft"
nft -f "$stage/test.nft"
# All the test processes share one mapped UID. Exempt the mock clients and
# the device server's response packets from the daemon-only output filter.
nft insert rule inet catfeeder_egress output tcp dport 8000 accept
nft insert rule inet catfeeder_egress output ip saddr 127.0.0.2 tcp sport 80 accept
cp -R static "$stage/"
mkdir "$stage/catfeeder"
cp catfeeder/{app,database,http_client}.py "$stage/catfeeder/"
cd "$stage"
cat >catfeeder/secret.py <<'PY'
ENDPOINT = "http://127.0.0.2/"
DB_FILE = "mock.db"
PY
"$python" - >device.log 2>&1 <<'PY' &
from http.server import BaseHTTPRequestHandler, HTTPServer


class Device(BaseHTTPRequestHandler):
    def do_POST(self):
        assert self.path == "/feed" and self.headers["Idempotency-Key"]
        self.send_response(200)
        self.end_headers()


HTTPServer(("127.0.0.2", 80), Device).serve_forever()
PY
device=$!
"$python" -m uvicorn catfeeder.app:app --no-proxy-headers --port 8000 >app.log 2>&1 &
app=$!
trap 'kill "$device" "$app" 2>/dev/null || true; rm -r -- "$stage"' EXIT
request() { curl -qfsS --noproxy '*' --max-time 3 "$@"; }
base=http://127.0.0.1:8000
for _ in {1..50}; do
    if request "$base/times" &>/dev/null; then break; fi
    sleep .1
done
request "$base/times" | grep '"feed_times":\[\]'
request -X POST -H "Origin: $base" -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid)" "$base/feed" >/dev/null
request --interface 127.0.0.2 -X POST "$base/log" >/dev/null
request "$base/times" | grep -E '"feed_times":\["[^"]+","[^"]+"\]'
for dest in 127.0.0.1:80 127.0.0.2:8080; do
    if request "http://$dest/" &>/dev/null; then exit 1; fi
done
nft list chain inet catfeeder_egress daemon | grep -E 'counter packets [2-9][0-9]* '
echo 'Isolated web command, button report, history and outbound denials passed.'
ISOLATED
