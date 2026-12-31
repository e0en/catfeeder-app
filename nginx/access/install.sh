#!/usr/bin/env bash
# Run as the SSH user. Only installation and service control use sudo.
set -euo pipefail
cd "$(dirname "$0")"
if [[ -z ${1:-} ]]; then
    read -rp 'Cat Feeder Application Audience (AUD) Tag: ' aud
else
    aud=$1
fi
[[ $aud =~ ^[a-fA-F0-9]{64}$ ]] || { echo 'Expected a 64-digit hexadecimal AUD tag.' >&2; exit 1; }

work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
go test ./...
CGO_ENABLED=0 go build -mod=readonly -trimpath -o "$work/catfeeder-access" .
printf 'ACCESS_AUD=%s\n' "$aud" > "$work/env"
conf=/etc/nginx/nginx.conf
include='        include /etc/nginx/catfeeder-access.conf;'
cp "$conf" "$work/original"
if ! grep -Fxq "$include" "$work/original"; then
    sed -n '/^        location \/cat-feeder\/ {$/,/^        }$/p' "$work/original" > "$work/current"
    cat > "$work/expected" <<'BLOCK'
        location /cat-feeder/ {
            proxy_pass http://localhost:8000/;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
        }
BLOCK
    diff -u "$work/expected" "$work/current"
    sed '/^        location \/cat-feeder\/ {$/,/^        }$/c\        include /etc/nginx/catfeeder-access.conf;' "$work/original" > "$work/new"
else
    cp "$work/original" "$work/new"
fi

sudo -v
sudo install -D -m755 "$work/catfeeder-access" /usr/local/libexec/catfeeder-access
sudo install -m644 "$work/env" /etc/catfeeder-access.env
sudo install -m644 catfeeder-access.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable catfeeder-access.service
sudo systemctl restart catfeeder-access.service
for _ in {1..15}; do
    code=$(sudo -u http curl -qs --noproxy '*' --max-time 2 --unix-socket /run/catfeeder-access/auth.sock -o /dev/null -w '%{http_code}' http://localhost/ || true)
    [[ $code == 403 ]] && break
    sleep 1
done
[[ $code == 403 ]] || { echo 'Verifier unavailable. Check journalctl -u catfeeder-access.' >&2; exit 1; }

cmp "$work/original" "$conf"
backup=$conf.before-catfeeder-$(date +%s)
echo "nginx backup: $backup"
sudo cp -p "$conf" "$backup"
sudo install -m644 access.conf /etc/nginx/catfeeder-access.conf
sudo install -m644 "$work/new" "$conf"
if ! sudo nginx -t || ! sudo systemctl reload nginx; then
    sudo cp -p "$backup" "$conf"
    exit 1
fi
echo 'Check the origin and the authenticated page now.'
