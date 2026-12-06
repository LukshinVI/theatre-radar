import copy
import json
import unittest

from deploy.release_gate import Denied, REPO_ID, WORKFLOWS, authorize, parse_request


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.ref = "b" * 40
        self.raw = json.dumps({"schema": 1, "scope": "demo", "sequence": 2,
                               "sha": self.sha}).encode()
        self.main = {"name": "main", "protected": True, "commit": {"sha": self.sha}}
        self.branch = {"name": "deploy-demo", "protected": True, "commit": {"sha": self.ref}}
        self.runs = [{"workflow_id": wid, "path": path, "event": "push",
                      "head_branch": "main", "head_sha": self.sha, "status": "completed",
                      "conclusion": "success", "repository": {"id": REPO_ID},
                      "head_repository": {"id": REPO_ID}} for wid, path in WORKFLOWS.items()]

    def check(self):
        return authorize(self.raw, 1, self.main, self.branch, self.ref, self.runs)

    def test_accept_only_exact_green_target(self):
        result = self.check()
        self.assertEqual((result.sequence, result.sha), (2, self.sha))
        self.runs.append({"workflow_id": 999})
        self.assertEqual(self.check(), result)

    def test_invalid_requests(self):
        for raw in (b"", b"x" * 1025, b"\xff", b"[]", b"{}", b'{"schema":1,"schema":1}'):
            with self.subTest(raw=raw), self.assertRaises(Denied):
                parse_request(raw, 1)
        for key, value in (("schema", True), ("scope", "prod"), ("sequence", True),
                           ("sequence", 1), ("sequence", 2**63), ("sha", "ABC")):
            request = json.loads(self.raw)
            request[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(Denied):
                parse_request(json.dumps(request).encode(), 1)
        for value in (True, -1, 2**63):
            with self.assertRaises(Denied):
                parse_request(self.raw, value)

    def test_unprotected_or_changed_branch(self):
        for branch in (self.main, self.branch):
            original = copy.deepcopy(branch)
            for key, value in (("protected", False), ("name", "other"),
                               ("commit", None), ("commit", {"sha": "c" * 40})):
                branch[key] = value
                with self.subTest(key=key), self.assertRaises(Denied):
                    self.check()
                branch.update(original)

    def test_bad_workflow_evidence(self):
        original = copy.deepcopy(self.runs)
        for runs in (None, [], original[:1], original + [original[0]], [None],
                     [{"workflow_id": []}], original * 51):
            self.runs = runs
            with self.assertRaises(Denied):
                self.check()
        for field, value in (("path", "other"), ("event", "pull_request"),
                             ("head_branch", "feature"), ("head_sha", self.ref),
                             ("status", "in_progress"), ("conclusion", "failure"),
                             ("repository", {"id": 0}), ("head_repository", None)):
            self.runs = copy.deepcopy(original)
            self.runs[0][field] = value
            with self.subTest(field=field), self.assertRaises(Denied):
                self.check()
