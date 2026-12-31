#!/usr/bin/env bash
# Run as the checkout owner. Only root-owned copies run under systemd.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/bin
name=catfeeder-audit
dest=/opt/$name
units=/etc/systemd/system
tools=$HOME/.local/share/catfeeder-audit-tools
action=${1:---check}
if [[ $EUID == 0 || $# -gt 1 || ! $action =~ ^--(check|apply|remove)$ ]]; then
    echo "Usage: bash $0 [--check|--apply|--remove] as the checkout owner" >&2
    exit 1
fi

if [[ -e $dest || -L $dest ]]; then
    [[ ! -L $dest && $(stat -c '%u:%a' "$dest") == 0:755 && -f $dest/.managed ]] || {
        echo "Refusing to replace unmanaged $dest" >&2
        exit 1
    }
elif [[ -e $units/$name.timer || -e $units/$name.service || $action == --remove ]]; then
    echo 'No managed audit installation found.' >&2
    exit 1
fi

if [[ $action == --remove ]]; then
    sudo systemctl disable --now "$name.timer"
    sudo systemctl stop "$name.service"
    sudo unlink "$units/$name.timer"
    sudo unlink "$units/$name.service"
    sudo systemctl daemon-reload
    sudo rm -r -- "$dest"
    exit
fi

# Copy only the two executables, pip-audit's relocatable environment and the scanner.
reviews=systemd/audit/reviews
shopt -s nullglob
files=("$reviews"/*.json)
sources=("${files[@]}" scripts/review_arch.py "$tools"/bin/{arch-audit,govulncheck} "$tools"/venv/{lib,bin/pip-audit,pyvenv.cfg}
    scripts/audit-system.sh systemd/audit/"$name".{service,timer})
unsafe=$(find "${sources[@]}" \( ! -uid "$UID" -o -perm /7022 -o ! \( -type d -o -type f \) \) -print -quit)
[[ -z $unsafe ]] || { echo "Unsafe tool or source file: $unsafe" >&2; exit 1; }
[[ $(readlink -f "$tools/venv/bin/python") == "$(readlink -f /usr/bin/python)" ]]
grep -Fxq 'relocatable = true' "$tools/venv/pyvenv.cfg"
getent group catfeeder >/dev/null
command -v jq >/dev/null
[[ -r /usr/local/libexec/catfeeder-access ]]
systemd-analyze verify systemd/audit/"$name".{service,timer}
bash -n scripts/audit-system.sh

stage=$(mktemp -d)
trap 'rm -r -- "$stage"' EXIT
mkdir -p "$stage/bin" "$stage/venv/bin"
install -m755 "$tools"/bin/{arch-audit,govulncheck} "$stage/bin/"
install -m755 "$tools/venv/bin/pip-audit" "$stage/venv/bin/"
ln -s /usr/bin/python "$stage/venv/bin/python"
cp -R "$tools"/venv/{lib,pyvenv.cfg} "$stage/venv/"
mkdir -p "$stage/scripts" "$stage/$reviews"
install -m644 scripts/{audit-system.sh,review_arch.py} "$stage/scripts/"
if (( ${#files[@]} )); then
    install -m644 "${files[@]}" "$stage/$reviews/"
fi
python3 -IB "$stage/scripts/review_arch.py" --check
touch "$stage/.managed"
export PYTHONDONTWRITEBYTECODE=1
"$stage/bin/arch-audit" --version
"$stage/bin/govulncheck" -help >/dev/null 2>&1
"$stage/venv/bin/pip-audit" --version
if [[ $action == --check ]]; then echo 'Audit installer checks passed.'; exit; fi

sudo -v
# Finish the new root-owned copy before touching a running installation.
incoming=$(sudo mktemp -d /opt/.catfeeder-audit.XXXXXXXX)
sudo cp -R --no-preserve=ownership -- "$stage/." "$incoming/"
sudo chmod -R u=rwX,go=rX "$incoming"
if [[ -d $dest ]]; then
    sudo systemctl stop "$name.timer" "$name.service"
    sudo mv -T --exchange "$incoming" "$dest"
    sudo rm -r -- "$incoming"
else
    sudo mv -T "$incoming" "$dest"
fi
sudo install -m644 systemd/audit/"$name".{service,timer} "$units/"
sudo systemctl daemon-reload
sudo systemctl enable --now "$name.timer"
systemctl list-timers "$name.timer" --no-pager
echo "See sudo journalctl -u $name.service -n 80 --no-pager"
if ! sudo systemctl start "$name.service"; then
    echo 'Initial audit incomplete. Inspect the journal.' >&2
    exit 2
fi
case $(systemctl show "$name.service" -p ExecMainStatus --value) in
    0) echo 'Initial audit clean.' ;;
    1) echo 'Initial audit reported findings.' ;;
    *) echo 'Initial audit incomplete. Inspect the journal.' >&2; exit 2 ;;
esac
