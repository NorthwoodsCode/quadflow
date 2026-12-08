"""The local UI: a thin controller over run directories. Server on port 0, scripted provider only."""
import http.client
import json
import os
import threading
import time
import unittest
from pathlib import Path

from four_roles.engine import ROOT, Engine, new_run
from four_roles.ui import UIApp, make_server, url_for
from tests.support import DirectVerifier, TempProject, sandbox_available


class UIServerCase(TempProject):
    read_only = False

    def setUp(self):
        super().setUp()
        self.app = UIApp(self.root, read_only=self.read_only, token="test-token")
        self.server = make_server(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, token="test-token", headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        hdrs = dict(headers or {})
        if token is not None:
            hdrs["X-Four-Roles-Token"] = token
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=hdrs)
        response = conn.getresponse()
        raw = response.read()
        conn.close()
        payload = json.loads(raw) if response.getheader("Content-Type", "").startswith("application/json") else raw
        return response.status, payload

    def offline_run(self, run_id="u"):
        """A finished run made in-process with the direct verifier, so the server has something to show."""
        new_run(self.root, self.profile(), run_id, "scripted")
        engine = Engine(self.root, None, DirectVerifier(self.root / "checks"))
        return engine.auto(run_id)


class ReadTests(UIServerCase):
    def test_static_page_needs_no_token_but_the_api_does(self):
        status, body = self.request("GET", "/", token=None)
        self.assertEqual(status, 200)
        self.assertIn(b"<title>Four roles</title>", body)
        self.assertEqual(self.request("GET", "/app.js", token=None)[0], 200)
        self.assertEqual(self.request("GET", "/api/overview", token=None)[0], 401)
        self.assertEqual(self.request("GET", "/api/overview", token="wrong")[0], 401)
        self.assertEqual(self.request("GET", "/nope", token=None)[0], 404)

    def test_overview_lists_profiles_tasks_and_scenarios(self):
        status, body = self.request("GET", "/api/overview")
        self.assertEqual(status, 200)
        self.assertIn("greeting.json", body["profiles"])
        self.assertEqual(body["profile_tasks"]["greeting.json"], "tasks/greeting")
        greeting = next(t for t in body["tasks"] if t["dir"] == "tasks/greeting")
        self.assertIn("weak-qa", greeting["scenarios"])
        self.assertFalse(body["read_only"])
        self.assertIn("subscription", body["live_cost_note"])

    def test_run_detail_history_evidence_and_files(self):
        state = self.offline_run()
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        status, runs = self.request("GET", "/api/runs")
        self.assertEqual([r["run_id"] for r in runs], ["u"])
        status, run = self.request("GET", "/api/runs/u")
        self.assertEqual(status, 200)
        self.assertEqual(run["state"]["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual([h["role"] for h in run["history"]], ["SCOUT", "BUILDER", "QA", "REVIEWER"])
        self.assertEqual(run["integrity"], "unchanged")
        self.assertTrue(run["verification"]["passed"])
        status, diff = self.request("GET", "/api/runs/u/diff")
        self.assertIn("+    cleaned", diff["diff"])
        status, qa = self.request("GET", "/api/runs/u/qa-tests")
        self.assertEqual([f["path"] for f in qa["files"]], ["tests_qa/test_greeting.py"])
        name = Path(run["history"][1]["handoff"]).parent.name
        status, attempt = self.request("GET", f"/api/runs/u/attempts/{name}")
        self.assertEqual(status, 200)
        self.assertEqual(attempt["report"]["outcome"], "PASSED")
        self.assertTrue(any(f["path"] == "prompt.txt" for f in attempt["files"]))
        status, text = self.request("GET", f"/api/runs/u/file?path=attempts/{name}/prompt.txt")
        self.assertIn("# Packet for BUILDER", text["text"])

    def test_file_reads_are_confined_to_the_run(self):
        self.offline_run()
        for raw in ("../../profiles/greeting.json", "/etc/passwd", "owner.json", ".lock", "attempts/../../x"):
            with self.subTest(path=raw):
                status, body = self.request("GET", f"/api/runs/u/file?path={raw}")
                self.assertIn(status, (400, 404), body)
        self.assertEqual(self.request("GET", "/api/runs/u/attempts/..%2F..%2Fstate")[0], 400)
        self.assertEqual(self.request("GET", "/api/runs/no-such-run")[0], 409)


class ActionTests(UIServerCase):
    def test_create_requires_a_typed_confirmation_for_live_runs_and_defaults_to_scripted(self):
        for confirm in (None, True, "yes", "SPEND"):
            status, body = self.request("POST", "/api/runs", {"profile": "greeting.json", "scripted": False, "run_id": "live", "confirm_live": confirm})
            self.assertEqual(status, 409, confirm)
            self.assertIn("subscription", body["error"])
        self.assertFalse((self.root / ".runs/live").exists())
        status, body = self.request("POST", "/api/runs", {"profile": "greeting.json", "scripted": False, "run_id": "live", "confirm_live": "spend"})
        self.assertEqual(status, 201, body)
        self.assertEqual(json.loads((self.root / ".runs/live/config.json").read_text())["provider"], "claude")
        status, body = self.request("POST", "/api/runs", {"profile": "greeting.json", "run_id": "s", "scenario": "weak-qa"})
        self.assertEqual(status, 201, body)
        config = json.loads((self.root / ".runs/s/config.json").read_text())
        self.assertEqual((config["provider"], config["scenario"]), ("scripted", "weak-qa"))
        self.assertEqual(self.request("POST", "/api/runs", {"profile": "../x.json"})[0], 400)

    def test_cross_origin_posts_wrong_hosts_and_non_json_bodies_are_refused(self):
        status, body = self.request("POST", "/api/runs", {"profile": "greeting.json"}, headers={"Origin": "http://evil.example"})
        self.assertEqual(status, 403)
        self.assertEqual(self.request("GET", "/api/overview", headers={"Host": "attacker.example:80"})[0], 421)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("POST", "/api/runs", body=b"profile=greeting.json", headers={"X-Four-Roles-Token": "test-token", "Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(conn.getresponse().status, 415)
        conn.close()
        status, body = self.request("POST", "/api/runs", {"profile": "greeting.json", "run_id": "o"}, headers={"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 201, body)

    def test_approve_patch_and_reset_through_the_api(self):
        state = self.offline_run()
        status, body = self.request("POST", "/api/runs/u/approve", {"snapshot": "deadbeef"})
        self.assertEqual(status, 409)
        self.assertEqual(self.request("GET", "/api/runs/u")[1]["state"]["status"], "AWAITING_HUMAN_APPROVAL")
        status, body = self.request("POST", "/api/runs/u/patch", {})
        self.assertEqual(status, 200)
        self.assertTrue(Path(body["path"]).name == "candidate.patch" and Path(body["path"]).exists())
        status, body = self.request("POST", "/api/runs/u/approve", {"snapshot": state["verified_snapshot"]})
        self.assertEqual((status, body["status"]), (200, "PASSED"))
        self.assertEqual(self.request("POST", "/api/runs/u/reset", {"confirm": "wrong"})[0], 409)
        self.assertEqual(self.request("POST", "/api/runs/u/reset", {"confirm": "u"})[0], 200)
        self.assertFalse((self.root / ".runs/u").exists())

    def test_retry_is_refused_when_not_retryable(self):
        self.offline_run()
        self.assertEqual(self.request("POST", "/api/runs/u/retry", {})[0], 409)
        self.assertEqual(self.request("POST", "/api/runs/u/cancel", {})[0], 409)

    def test_stranded_running_run_is_flagged_and_recoverable(self):
        from four_roles.engine import write_json
        from four_roles.workspace import copy_tree
        new_run(self.root, self.profile(), "x", "scripted")
        Engine(self.root, None, DirectVerifier(self.root / "checks")).stage("x")
        folder = self.root / ".runs/x"
        attempt = folder / "attempts/02-BUILDER-1"
        attempt.mkdir(parents=True)
        copy_tree(folder / "work", attempt / "before")
        state = json.loads((folder / "state.json").read_text())
        state.update(status="RUNNING", active_role="BUILDER", latest_attempt="attempts/02-BUILDER-1", invocations=2)
        state["attempts"]["BUILDER"] = 1
        write_json(folder / "state.json", state)
        status, run = self.request("GET", "/api/runs/x")
        self.assertTrue(run["stranded"])
        self.assertEqual(run["integrity"], "not checked while a stage is running")
        status, body = self.request("POST", "/api/runs/x/retry", {})
        self.assertEqual((status, body["status"]), (200, "IDLE"))

    @unittest.skipUnless(sandbox_available(), "bubblewrap sandbox unavailable")
    def test_auto_runs_as_a_subprocess_against_this_root(self):
        self.request("POST", "/api/runs", {"profile": "greeting.json", "run_id": "job"})
        status, body = self.request("POST", "/api/runs/job/auto", {})
        self.assertEqual(status, 202, body)
        self.assertTrue(body["running"])
        self.assertEqual(self.request("POST", "/api/runs/job/auto", {})[0], 409, "one job per run")
        deadline = time.time() + 240
        while time.time() < deadline:
            status, run = self.request("GET", "/api/runs/job")
            if run["job"] and not run["job"]["running"]:
                break
            time.sleep(1)
        self.assertFalse(run["job"]["running"], "job did not finish")
        self.assertEqual(run["job"]["exit_code"], 0, "\n".join(run["job"]["lines"]))
        self.assertEqual(run["state"]["status"], "AWAITING_HUMAN_APPROVAL", run["state"]["reason"])
        self.assertEqual(run["integrity"], "unchanged")
        self.assertTrue(any("REVIEWER -> PASSED" in line for line in run["job"]["lines"]))


class ReadOnlyTests(UIServerCase):
    read_only = True

    def test_read_only_mode_refuses_every_action(self):
        self.offline_run()
        self.assertTrue(self.request("GET", "/api/overview")[1]["read_only"])
        for path, body in (("/api/runs", {"profile": "greeting.json"}), ("/api/runs/u/approve", {"snapshot": "x"}),
                           ("/api/runs/u/auto", {}), ("/api/runs/u/reset", {"confirm": "u"}), ("/api/doctor", {})):
            with self.subTest(path=path):
                self.assertEqual(self.request("POST", path, body)[0], 403)
        self.assertEqual(self.request("GET", "/api/runs/u")[0], 200)


class ServeGuardTests(unittest.TestCase):
    def test_serve_refuses_to_bind_off_loopback(self):
        from four_roles.ui import serve
        self.assertEqual(serve(ROOT, host="0.0.0.0", port=0, open_browser=False), 2)

    def test_url_carries_the_token(self):
        app = UIApp(ROOT, token="abc")
        server = make_server(app, "127.0.0.1", 0)
        try:
            self.assertTrue(url_for(server, app.token).endswith("/?token=abc"))
        finally:
            server.server_close()


if __name__ == "__main__":
    unittest.main()
