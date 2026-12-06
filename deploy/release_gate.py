"""Pure, offline eligibility checks for a future trusted host updater.

The caller must fetch complete GitHub API evidence over verified HTTPS and
read the request at the exact protected deployment branch SHA. Protection
flags alone do not prove that the branch has the required access policy.
"""
import json
import re
from dataclasses import dataclass

REPO_ID = 1484455737
REQUEST_BRANCH = "deploy-demo"
WORKFLOWS = {
    441817786: ".github/workflows/ci.yml",
    441827035: ".github/workflows/capacity.yml",
}


class Denied(ValueError):
    """The request must not be activated."""


@dataclass(frozen=True)
class Request:
    sequence: int
    sha: str


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Denied("duplicate JSON key")
        result[key] = value
    return result


def parse_request(raw, last_sequence):
    if type(last_sequence) is not int or not 0 <= last_sequence < 2**63:
        raise Denied("invalid local sequence")
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1024:
        raise Denied("invalid request size")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Denied("invalid request JSON") from exc
    if not isinstance(value, dict) or set(value) != {"schema", "scope", "sequence", "sha"}:
        raise Denied("invalid request fields")
    if type(value["schema"]) is not int or value["schema"] != 1 or value["scope"] != "demo":
        raise Denied("invalid request scope or schema")
    seq = value["sequence"]
    if type(seq) is not int or not last_sequence < seq < 2**63 or not _sha(value["sha"]):
        raise Denied("invalid or replayed request")
    return Request(seq, value["sha"])


def _protected_head(branch, name):
    if not isinstance(branch, dict) or branch.get("name") != name or branch.get("protected") is not True:
        raise Denied("unprotected or unexpected branch")
    commit = branch.get("commit")
    if not isinstance(commit, dict) or not _sha(commit.get("sha")):
        raise Denied("invalid branch head")
    return commit["sha"]


def authorize(raw, last_sequence, main, request_branch, manifest_ref, runs):
    """Require current main, a pinned request revision and both green push runs.

    Pass the complete filtered run collection; any missing, duplicate or
    non-successful required run is a rejection, not permission to deploy.
    """
    request = parse_request(raw, last_sequence)
    if _protected_head(main, "main") != request.sha:
        raise Denied("target is not current main")
    if _protected_head(request_branch, REQUEST_BRANCH) != manifest_ref:
        raise Denied("request revision changed")
    if not isinstance(runs, list) or len(runs) > 100:
        raise Denied("invalid or incomplete run evidence")
    seen = set()
    for run in runs:
        if not isinstance(run, dict):
            raise Denied("invalid run evidence")
        workflow = run.get("workflow_id")
        if type(workflow) is not int:
            raise Denied("invalid workflow identity")
        if workflow not in WORKFLOWS:
            continue
        if workflow in seen:
            raise Denied("ambiguous workflow evidence")
        for field in ("repository", "head_repository"):
            repository = run.get(field)
            if not isinstance(repository, dict) or repository.get("id") != REPO_ID:
                raise Denied("unexpected repository")
        if (run.get("path") != WORKFLOWS[workflow] or run.get("event") != "push"
                or run.get("head_branch") != "main" or run.get("head_sha") != request.sha
                or run.get("status") != "completed" or run.get("conclusion") != "success"):
            raise Denied("required workflow not successful for target")
        seen.add(workflow)
    if seen != set(WORKFLOWS):
        raise Denied("required workflow evidence missing")
    return request
