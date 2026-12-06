"""Pinned, root-owned controller for the single private demo. Linux only.

The application archive is data to this controller, never root-executed code.
The controller is installed separately and does not update itself.
"""
import base64
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

from deploy.release_gate import Denied, authorize, parse_request

REPO = "LukshinVI/theatre-radar"
API = "https://api.github.com/repos/" + REPO
ARCHIVE = "https://codeload.github.com/" + REPO + "/tar.gz/"
ROOT = Path("/var/lib/theatre-radar-deploy")
RELEASES = Path("/opt/theatre-radar-releases")
LEGACY = Path("/opt/theatre-radar")
LIVE = Path("/var/lib/theatre-radar-demo")
RUN = Path("/run/theatre-radar-deploy")
UNIT = "theatre-radar-demo.service"
CURRENT = RELEASES / "current"
PENDING = ROOT / "pending.json"
STATE = ROOT / "state.json"
ALLOW = RUN / "allow-start"
REPORT = ROOT / "report.json"
STATUS_TOKEN = ROOT / "status-token"
CONTEXT = "theatre-radar/demo-cd"
SCHEMA = 13  # No automatic schema migrations or database rewinds.
MAX_ARCHIVE = 16 * 1024**2
MAX_TREE = 64 * 1024**2
MAX_DB = 64 * 1024**2
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}
HEX = re.compile(r"[0-9a-f]{40}\Z")
RELEASE_NAME = re.compile(r"release-[0-9a-f]{40}\Z")


class Failure(RuntimeError):
    """Sanitized deployment failure."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Failure("redirect denied")


def fetch(url, limit):
    if not (url.startswith(API + "/") or url.startswith(ARCHIVE)):
        raise Failure("unexpected origin")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                 "User-Agent": "theatre-radar-demo-updater/1"})
    with opener.open(req, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise Failure("response too large")
    return data


def api(path):
    return json.loads(fetch(API + path, 4 * 1024**2))


def private_dir(path, mode):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != mode:
        raise Failure("invalid trusted directory")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_json(path, value):
    fd, name = tempfile.mkstemp(prefix=".state-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(value, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_state():
    info = STATE.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise Failure("invalid controller state")
    with STATE.open("rb") as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise Failure("invalid controller state size")
    value = json.loads(raw)
    if (not isinstance(value, dict) or set(value) != {"sequence", "sha", "status"}
            or type(value["sequence"]) is not int or not 1 <= value["sequence"] < 2**63
            or not isinstance(value["sha"], str) or not HEX.fullmatch(value["sha"])
            or value["status"] not in ("installed", "success", "rejected", "rolled-back")):
        raise Failure("invalid controller state")
    return value


def flush_report():
    if not REPORT.exists():
        return
    value = json.loads(REPORT.read_text(encoding="utf-8"))
    if (set(value) != {"sha", "state", "description"} or not HEX.fullmatch(value["sha"])
            or value["state"] not in ("pending", "success", "error", "failure")
            or value["description"] not in (
                "Approved demo update in progress", "Demo update active; local health passed",
                "Demo update rolled back; previous code healthy", "Demo update rejected or failed",
                "Interrupted activation; manual recovery required", "Controller installed; baseline unchanged")):
        raise Failure("invalid status record")
    info = STATUS_TOKEN.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise Failure("invalid status credential file")
    with STATUS_TOKEN.open("rb") as stream:
        token = stream.read(513).decode("ascii").strip()
    if not re.fullmatch(r"github_pat_[A-Za-z0-9_]{20,250}", token):
        raise Failure("invalid status credential format")
    data = json.dumps({"state": value["state"], "context": CONTEXT,
                       "description": value["description"]}).encode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(API + "/statuses/" + value["sha"], data=data,
                                 headers={"Authorization": "Bearer " + token,
                                          "Accept": "application/vnd.github+json",
                                          "Content-Type": "application/json",
                                          "User-Agent": "theatre-radar-demo-updater/1"},
                                 method="POST")
    with opener.open(req, timeout=15) as response:
        if response.status != 201:
            raise Failure("status not accepted")
    REPORT.unlink()
    sync_dir(ROOT)


def report(sha, state, description):
    atomic_json(REPORT, {"sha": sha, "state": state, "description": description})
    flush_report()


def protected_policy(rules, main):
    """Require effective rules; operator separately verifies absence of bypass actors."""
    if not isinstance(rules, list):
        raise Denied("invalid branch rules")
    types = {x.get("type") for x in rules if isinstance(x, dict)}
    if not {"deletion", "non_fast_forward", "pull_request"} <= types:
        raise Denied("branch policy incomplete")
    if main:
        expected = {"quality", "unit-tests (3.10)", "unit-tests (3.12)",
                    "unit-tests (3.14)", "capacity"}
        valid = False
        for rule in rules:
            if not isinstance(rule, dict) or rule.get("type") != "required_status_checks":
                continue
            params = rule.get("parameters", {})
            checks = params.get("required_status_checks", [])
            actual = {x.get("context") for x in checks if x.get("integration_id") == 15368}
            if params.get("strict_required_status_checks_policy") is True and expected <= actual:
                valid = True
        if not valid:
            raise Denied("required main checks missing")


def request(last):
    branch = api("/branches/deploy-demo")
    ref = branch.get("commit", {}).get("sha")
    if not isinstance(ref, str) or not HEX.fullmatch(ref):
        raise Denied("invalid request head")
    item = api("/contents/deploy/demo-request.json?ref=" + ref)
    if item.get("type") != "file" or item.get("encoding") != "base64" or item.get("size", 1025) > 1024:
        raise Denied("invalid request file")
    raw = base64.b64decode(item["content"].replace("\n", ""), validate=True)
    # A previously consumed sequence is a no-op, not another activation.
    candidate = parse_request(raw, 0)
    if candidate.sequence <= last:
        return None
    protected_policy(api("/rules/branches/main"), True)
    protected_policy(api("/rules/branches/deploy-demo"), False)
    main = api("/branches/main")
    runs = api("/actions/runs?event=push&branch=main&head_sha=" + candidate.sha + "&per_page=100")
    values = runs.get("workflow_runs")
    if not isinstance(values, list) or type(runs.get("total_count")) is not int or runs["total_count"] != len(values):
        raise Denied("incomplete workflow evidence")
    latest = api("/branches/deploy-demo")
    return authorize(raw, last, main, latest, ref, values)


def unpack(blob, destination, sha):
    """Extract only bounded regular files/dirs, never links, devices or traversal."""
    import io
    expected = "theatre-radar-" + sha
    seen = set()
    total = 0
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r|gz") as archive:
        for index, member in enumerate(archive):
            if index >= 10000 or member.size < 0:
                raise Failure("archive member limit")
            raw = member.name.rstrip("/")
            parts = raw.split("/")
            if (not parts or parts[0] != expected or len(parts) > 20
                    or any(p in ("", ".", "..", ".git") or len(p) > 200
                           or any(ord(c) < 32 or ord(c) == 127 for c in p) for p in parts)
                    or raw in seen):
                raise Failure("unsafe archive path")
            seen.add(raw)
            if not (member.isdir() or member.isfile()):
                raise Failure("unsupported archive member")
            relative = PurePosixPath(*parts[1:])
            if not relative.parts:
                if not member.isdir():
                    raise Failure("invalid archive root")
                continue
            target = destination.joinpath(*relative.parts)
            if member.isdir():
                if member.size:
                    raise Failure("invalid directory")
                target.mkdir(parents=True, exist_ok=True, mode=0o755)
                continue
            total += member.size
            if total > MAX_TREE:
                raise Failure("archive size limit")
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            stream = archive.extractfile(member)
            if stream is None:
                raise Failure("missing archive member")
            with stream, target.open("xb") as out:
                shutil.copyfileobj(stream, out, 65536)
            target.chmod(0o644)
    if not (destination / "theatre_radar" / "role_service.py").is_file():
        raise Failure("application missing")
    # Explicit directory modes, independent of the controller's umask.
    for directory, _, _ in os.walk(destination):
        os.chmod(directory, 0o755)


def command(args, timeout=120, output=False):
    return subprocess.run(args, check=True, timeout=timeout, env=ENV,
                          stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if output else subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).stdout


def ctl(*args, output=False):
    return command(["/usr/bin/systemctl", *args], timeout=135, output=output)


def properties():
    raw = ctl("show", UNIT, "-p", "ActiveState", "-p", "SubState", "-p", "Result",
              "-p", "ExecMainStatus", output=True)
    return dict(line.split("=", 1) for line in raw.decode().splitlines())


def running():
    p = properties()
    return p.get("ActiveState") == "active" and p.get("SubState") == "running"


def stopped():
    return properties().get("ActiveState") in ("inactive", "failed")


def isolated(args, *, working=None, live=False, output=False):
    properties = ["PrivateNetwork=yes", "PrivateTmp=yes", "PrivateDevices=yes",
                  "ProtectSystem=strict", "ProtectHome=yes", "NoNewPrivileges=yes",
                  "CapabilityBoundingSet=", "AmbientCapabilities=", "RestrictSUIDSGID=yes",
                  "CPUQuota=50%", "MemoryMax=256M", "TasksMax=16", "LimitCORE=0",
                  "RuntimeMaxSec=120s", "UMask=0077"]
    if live:
        properties += ["User=theatre-radar", "Group=theatre-radar",
                       "ReadWritePaths=" + str(LIVE), "InaccessiblePaths=/etc/theatre-radar-demo " + str(ROOT)]
    else:
        properties += ["DynamicUser=yes", "InaccessiblePaths=/etc/theatre-radar-demo "
                       + str(LIVE) + " " + str(ROOT), "WorkingDirectory=" + str(working)]
    cmd = ["/usr/bin/systemd-run", "--quiet", "--wait", "--pipe", "--collect"]
    cmd += ["--property=" + item for item in properties]
    return command(cmd + args, timeout=135, output=output)


def candidate_test(path):
    isolated(["/usr/bin/python3", "-B", "-E", "-s", "-m", "unittest", "discover"], working=path)
    isolated(["/usr/bin/python3", "-B", "-E", "-s", "-c",
              "from theatre_radar.storage import SCHEMA_VERSION; "
              "raise SystemExit(0 if SCHEMA_VERSION == 13 else 1)"], working=path)


def inspect_db(mode):
    # This helper is part of the installed controller, not the candidate.
    helper = Path(__file__).with_name("state_snapshot.py")
    return isolated(["/usr/bin/python3", "-I", "-B", str(helper), mode],
                    live=True, output=True)


def ready():
    return inspect_db("probe") == b"ready\n"


def backup(sequence):
    if not stopped():
        raise Failure("service not stopped")
    data = inspect_db("backup")
    if not data.startswith(b"SQLite format 3\x00") or not 0 < len(data) <= MAX_DB:
        raise Failure("invalid SQLite snapshot")
    path = ROOT / ("backup-" + str(sequence) + ".sqlite")
    with path.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    sync_dir(ROOT)


def switch(target):
    if target != LEGACY and (target.parent != RELEASES or not RELEASE_NAME.fullmatch(target.name)):
        raise Failure("invalid release target")
    private_dir(target, 0o755)
    temp = RELEASES / ".next"
    temp.unlink(missing_ok=True)
    temp.symlink_to(target)
    os.replace(temp, CURRENT)
    sync_dir(RELEASES)


def active_target():
    if not CURRENT.is_symlink():
        raise Failure("current release is not a symlink")
    target = Path(os.readlink(CURRENT))
    if target != LEGACY and (target.parent != RELEASES or not RELEASE_NAME.fullmatch(target.name)):
        raise Failure("invalid active target")
    private_dir(target, 0o755)
    return target


def start_checked():
    ALLOW.touch(mode=0o600, exist_ok=False)
    try:
        ctl("start", UNIT)
        # Observe more than one normal poll interval/long-poll timeout.
        for _ in range(9):
            if not running():
                raise Failure("service did not stay running")
            time.sleep(5)
        if not running() or not ready():
            raise Failure("service not healthy")
    finally:
        ALLOW.unlink(missing_ok=True)


def clear_pending():
    PENDING.unlink()
    (ROOT / "interruption-reported").unlink(missing_ok=True)
    sync_dir(ROOT)


def activate(req, previous, old_sha, new):
    """On failure keep the current database, never replay a private delivery."""
    atomic_json(PENDING, {"sequence": req.sequence, "sha": req.sha, "old": str(previous), "new": str(new)})
    try:
        ctl("stop", UNIT)
        if not stopped() or not ready():
            raise Failure("service not safely stopped or state held")
        backup(req.sequence)
        switch(new)
        start_checked()
    except Exception:
        # A failed rollback leaves the durable boot guard in place.
        ctl("stop", UNIT)
        if not stopped():
            raise Failure("failed to stop candidate")
        switch(previous)
        if not ready():
            raise Failure("database incompatible or runtime held; service stopped")
        start_checked()
        atomic_json(STATE, {"sequence": req.sequence, "sha": old_sha, "status": "rolled-back"})
        clear_pending()
        return False
    atomic_json(STATE, {"sequence": req.sequence, "sha": req.sha, "status": "success"})
    clear_pending()
    return True


def prune(keep):
    # Never remove the legacy checkout, active release or pending recovery data.
    for path in RELEASES.iterdir():
        if RELEASE_NAME.fullmatch(path.name) and path not in keep:
            private_dir(path, 0o755)
            shutil.rmtree(path)
    backups = sorted((p for p in ROOT.iterdir() if re.fullmatch(r"backup-[0-9]+\.sqlite", p.name)),
                     key=lambda p: int(p.stem.split("-")[1]), reverse=True)
    for path in backups[3:]:
        path.unlink()


def cycle():
    private_dir(ROOT, 0o700)
    private_dir(RELEASES, 0o755)
    private_dir(RUN, 0o700)
    flush_report()
    if PENDING.exists():
        ctl("stop", UNIT)
        if not stopped():
            raise Failure("interrupted service did not stop")
        if not (ROOT / "interruption-reported").exists():
            pending = json.loads(PENDING.read_text(encoding="utf-8"))
            if not HEX.fullmatch(pending["sha"]):
                raise Failure("invalid interruption record")
            report(pending["sha"], "error", "Interrupted activation; manual recovery required")
            atomic_json(ROOT / "interruption-reported", {"reported": True})
        raise Failure("interrupted activation; operator recovery required")
    if ALLOW.exists():
        raise Failure("unexpected start allowance")
    state = read_state()
    req = request(state["sequence"])
    if req is None:
        return "no new approved request"
    previous = active_target()
    if not running() or not ready():
        raise Failure("existing service not ready; deployment denied")
    if shutil.disk_usage(RELEASES).free < 256 * 1024**2 or shutil.disk_usage(ROOT).free < 128 * 1024**2:
        raise Failure("insufficient free disk")
    if req.sha == state["sha"]:
        atomic_json(STATE, {"sequence": req.sequence, "sha": state["sha"], "status": "success"})
        report(req.sha, "success", "Demo update active; local health passed")
        return "already active"
    report(req.sha, "pending", "Approved demo update in progress")
    new = RELEASES / ("release-" + req.sha)
    with tempfile.TemporaryDirectory(prefix="stage-", dir=RELEASES) as tmp:
        stage = Path(tmp)
        try:
            unpack(fetch(ARCHIVE + req.sha, MAX_ARCHIVE), stage, req.sha)
            candidate_test(stage)
        except Exception:
            atomic_json(STATE, {"sequence": req.sequence, "sha": state["sha"], "status": "rejected"})
            report(req.sha, "error", "Demo update rejected or failed")
            raise
        # Revalidate the exact approval after the potentially lengthy preflight.
        if request(state["sequence"]) != req:
            report(req.sha, "error", "Demo update rejected or failed")
            raise Failure("approval changed during preflight")
        if new.exists():
            private_dir(new, 0o755)
            if new == active_target():
                raise Failure("candidate unexpectedly active")
            shutil.rmtree(new)
        # Move only the reviewed candidate directory, not the controller.
        os.rename(stage, new)
        sync_dir(RELEASES)
    try:
        result = activate(req, previous, state["sha"], new)
    except Exception:
        report(req.sha, "error", "Demo update rejected or failed")
        raise
    if result:
        report(req.sha, "success", "Demo update active; local health passed")
        prune({active_target(), previous})
        return "activated " + req.sha
    report(req.sha, "failure", "Demo update rolled back; previous code healthy")
    prune({active_target(), previous})
    return "rolled back " + req.sha


def main():
    if os.geteuid() != 0:
        return 2
    os.umask(0o077)
    try:
        private_dir(ROOT, 0o700)
        with (ROOT / "controller.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if sys.argv[1:] == ["--verify"]:
                private_dir(RELEASES, 0o755)
                state = read_state()
                for name in ("main", "deploy-demo"):
                    if api("/branches/" + name).get("protected") is not True:
                        raise Denied("branch is not protected")
                    protected_policy(api("/rules/branches/" + name), name == "main")
                if request(state["sequence"]) is not None or not running() or not ready():
                    raise Failure("bootstrap baseline not ready")
                report(state["sha"], "success", "Controller installed; baseline unchanged")
                print("Demo CD baseline verified", flush=True)
            elif not sys.argv[1:]:
                print("Demo CD:", cycle(), flush=True)
            else:
                raise Failure("invalid controller arguments")
        return 0
    except Exception as exc:
        # Never log exception bodies, command output, config, SQLite or HTTP content.
        print("Demo CD denied or failed:", type(exc).__name__, flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
