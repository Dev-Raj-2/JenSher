#!/usr/bin/env python3
"""A tiny fake Jenkins server with fictional builds, for demos and trying JenSher out.

    python3 demo/fake_jenkins.py            # serves http://127.0.0.1:8765

It answers only the read-only endpoints JenSher uses. All jobs, branches, people and
log lines are made up. See demo/README.md for how to point JenSher at it.
"""

from __future__ import annotations

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
BASE = f"http://127.0.0.1:{PORT}"
NOW_MS = int(time.time() * 1000)
HOUR_MS = 3_600_000

PIPELINE_LOG = """\
Started by user Alex Rivera
Running as SYSTEM
Building in workspace /var/jenkins_home/workspace/my-pipeline
[my-pipeline] $ /bin/sh -xe /tmp/jenkins-build.sh
+ echo 'WebBranch=feature/new-checkout ApiBranch=main'
WebBranch=feature/new-checkout ApiBranch=main
Starting build job api-service.
Finished Build : #2210 of Job : api-service with status : SUCCESS
Starting build job deploy-web-app.
Finished Build : #567 of Job : deploy-web-app with status : FAILURE
Build step 'Trigger/call builds on other projects' changed build result to FAILURE
Finished: FAILURE
"""

WEB_APP_LOG = """\
Started by upstream project "my-pipeline" build number 1234
Building in workspace /var/jenkins_home/workspace/deploy-web-app
+ git checkout feature/new-checkout
Switched to a new branch 'feature/new-checkout'
+ git log -1 --format=%h %s
4f2c9e1 Add billing-dashboard to checkout nav
+ npm ci
added 1843 packages in 41s
+ npx nx run-many --target=build --projects=storefront,checkout,billing-dashboard --configuration=production

 >  NX   Cannot find project 'billing-dashboard'

   Projects found in this workspace: storefront, checkout, admin-console, shared-ui

   Pass --verbose to see the stacktrace.

Build step 'Execute shell' marked build as failure
Finished: FAILURE
"""

JOBS = {
    "my-pipeline": {"color": "red"},
    "deploy-web-app": {"color": "red"},
    "api-service": {"color": "blue"},
    "nightly-integration-tests": {"color": "blue"},
}

BUILDS = {
    ("my-pipeline", 1234): {
        "result": "FAILURE", "duration": 14 * 60_000, "ago_h": 1,
        "params": {"WebBranch": "feature/new-checkout", "ApiBranch": "main"},
        "user": ("arivera", "Alex Rivera"), "log": PIPELINE_LOG,
    },
    ("deploy-web-app", 567): {
        "result": "FAILURE", "duration": 9 * 60_000, "ago_h": 1,
        "params": {"WebBranch": "feature/new-checkout"},
        "user": None, "log": WEB_APP_LOG,
    },
}

# Recent history for `jcli summary`: (build number, result, hours ago, minutes)
HISTORY = [
    (1234, "FAILURE", 1, 14), (1233, "SUCCESS", 5, 22), (1232, "SUCCESS", 9, 21),
    (1231, "FAILURE", 26, 13), (1230, "SUCCESS", 30, 23), (1229, "SUCCESS", 49, 22),
    (1228, "FAILURE", 52, 12), (1227, "SUCCESS", 73, 24), (1226, "SUCCESS", 77, 21),
    (1225, "SUCCESS", 96, 22),
]


def _actions(params: dict, user: tuple | None) -> list:
    actions = [{"parameters": [{"name": k, "value": v} for k, v in params.items()]}]
    if user:
        actions.append({"causes": [{"userId": user[0], "userName": user[1],
                                    "shortDescription": f"Started by user {user[1]}"}]})
    return actions


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the demo terminal quiet
        pass

    def _send(self, code: int, body: str, ctype: str = "application/json") -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 (http.server API)
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        if parts == ["api", "json"]:
            jobs = [{"name": n, "url": f"{BASE}/job/{n}/", "color": j["color"]} for n, j in JOBS.items()]
            return self._send(200, json.dumps({"jobs": jobs}))
        if len(parts) >= 3 and parts[0] == "job" and parts[1] in JOBS:
            job = parts[1]
            if parts[2:] == ["api", "json"]:
                builds = [{
                    "number": n, "result": r, "building": False,
                    "timestamp": NOW_MS - h * HOUR_MS, "duration": m * 60_000,
                    "actions": _actions({}, ("arivera", "Alex Rivera")),
                } for n, r, h, m in HISTORY] if job == "my-pipeline" else []
                last = {"number": builds[0]["number"]} if builds else None
                return self._send(200, json.dumps({"builds": builds, "lastBuild": last,
                                                   "nextBuildNumber": 1235, "property": []}))
            if parts[2].isdigit() and (job, int(parts[2])) in BUILDS:
                num = int(parts[2])
                b = BUILDS[(job, num)]
                if parts[3:] == ["consoleText"]:
                    return self._send(200, b["log"], "text/plain; charset=utf-8")
                if parts[3:] == ["api", "json"]:
                    return self._send(200, json.dumps({
                        "number": num, "url": f"{BASE}/job/{job}/{num}/", "result": b["result"],
                        "building": False, "duration": b["duration"],
                        "timestamp": NOW_MS - b["ago_h"] * HOUR_MS,
                        "actions": _actions(b["params"], b["user"]),
                    }))
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):  # noqa: N802 (http.server API)
        self._send(403, json.dumps({"error": "this demo server is read-only"}))


if __name__ == "__main__":
    print(f"Fake Jenkins (fictional data) on {BASE}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
