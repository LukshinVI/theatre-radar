#!/bin/bash
# Run only from an explicitly reviewed, pinned checkout. Root-owned updater.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
[[ "$(id -u)" == 0 && -t 0 ]]
cd -- "$(dirname -- "$0")"
base=/usr/local/lib/theatre-radar-cd
state=/var/lib/theatre-radar-deploy
releases=/opt/theatre-radar-releases
legacy=/opt/theatre-radar
dropin=/etc/systemd/system/theatre-radar-demo.service.d
[[ "$(git -C "$legacy" rev-parse HEAD)" == 92290ccd78b32ff8d7be77480d3f11cfb836f301 ]]
[[ -z "$(git -C "$legacy" status --porcelain --untracked-files=no)" ]]
[[ "$(stat -c '%u:%a' "$legacy")" == 0:755 && ! -L "$legacy" ]]
systemctl is-active --quiet theatre-radar-demo.service
systemctl is-enabled --quiet theatre-radar-demo.service
for path in "$base" "$state" "$releases" "$dropin/50-cd.conf" \
    /etc/systemd/system/theatre-radar-deploy.service /etc/systemd/system/theatre-radar-deploy.timer; do
    [[ ! -e "$path" && ! -L "$path" ]] || { echo "Existing CD path; inspect before retrying."; exit 2; }
done
armed=0
cleanup() {
    rc=$?
    if [[ "$rc" != 0 && "$armed" == 0 ]]; then
        set +e
        rm -f -- "$dropin/50-cd.conf" /etc/systemd/system/theatre-radar-deploy.service /etc/systemd/system/theatre-radar-deploy.timer
        rm -rf -- "$base" "$state" "$releases"
        rmdir -- "$dropin" 2>/dev/null || true
        systemctl daemon-reload
        echo "CD bootstrap failed before timer activation; original application unchanged."
    fi
    return "$rc"
}
trap cleanup EXIT
install -d -m 0755 "$base/deploy" "$releases"
install -d -m 0700 "$state"
install -m 0644 release_gate.py host_update.py state_snapshot.py "$base/deploy/"
ln -s "$legacy" "$releases/current"
python3 - <<'PY'
import getpass
import json
from pathlib import Path
import re
root = Path("/var/lib/theatre-radar-deploy")
token = getpass.getpass("Fine-grained GitHub token (Commit statuses: read/write; not printed): ")
if not re.fullmatch(r"github_pat_[A-Za-z0-9_]{20,250}", token):
    raise SystemExit("Invalid fine-grained token format.")
with (root / "status-token").open("x", encoding="ascii") as out:
    out.write(token + "\n")
with (root / "state.json").open("x", encoding="utf-8") as out:
    json.dump({"sequence": 1, "sha": "92290ccd78b32ff8d7be77480d3f11cfb836f301",
               "status": "installed"}, out)
PY
# Validate protection, baseline state and status credential before changing units.
(cd "$base"; /usr/bin/python3 -B -E -s -m deploy.host_update --verify)
install -d -m 0755 "$dropin"
install -m 0644 cd-guard.conf "$dropin/50-cd.conf"
install -m 0644 theatre-radar-deploy.service theatre-radar-deploy.timer /etc/systemd/system/
systemctl daemon-reload
systemd-analyze verify theatre-radar-demo.service theatre-radar-deploy.service theatre-radar-deploy.timer
armed=1
systemctl enable --now theatre-radar-deploy.timer
systemctl is-active theatre-radar-demo.service
systemctl is-active theatre-radar-deploy.timer
echo "CD installed; running baseline was not restarted."
