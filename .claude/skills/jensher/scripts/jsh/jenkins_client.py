# Vendored copy of jensher/jenkins_client.py for the Claude Code skill (stdlib only). Keep in sync.
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass

from .config import JenkinsConfig, ensure_cf_session


@dataclass
class BuildInfo:
    number: int
    url: str
    result: str | None
    building: bool
    duration: int
    timestamp: int
    parameters: dict[str, str]
    triggered_by: str = ""


class JenkinsClient:
    def __init__(self, config: JenkinsConfig):
        self.config = config
        self._crumb: str | None = None
        self._crumb_field: str | None = None

    def _curl(self, path: str, method: str = "GET", data: dict | None = None) -> tuple[int, str]:
        url = f"{self.config.url.rstrip('/')}/{path.lstrip('/')}"
        if self.config.cloudflared_path:
            cmd = [self.config.cloudflared_path, "access", "curl", url]
        else:
            cmd = ["curl", url]
        cmd.extend([
            "-u", f"{self.config.username}:{self.config.api_token}",
            "-s",
        ])
        if method == "POST":
            cmd.extend(["-X", "POST"])
        if data:
            form_data = "&".join(f"{k}={v}" for k, v in data.items())
            cmd.extend(["-d", form_data])
            cmd.extend(["-H", "Content-Type: application/x-www-form-urlencoded"])
        if self._crumb and self._crumb_field:
            cmd.extend(["-H", f"{self._crumb_field}: {self._crumb}"])

        result = subprocess.run(cmd, capture_output=True, timeout=120)
        try:
            stdout = result.stdout.decode("utf-8", errors="replace")
        except AttributeError:
            stdout = result.stdout or ""
        try:
            stderr = result.stderr.decode("utf-8", errors="replace")
        except AttributeError:
            stderr = result.stderr or ""
        if result.returncode != 0:
            return -1, stderr

        if self.config.cloudflared_path and "<html" in stdout[:200].lower() and ("cloudflare" in stdout[:500].lower() or "commenceLogin" in stdout[:500]):
            ensure_cf_session(self.config)
            result = subprocess.run(cmd, capture_output=True, timeout=120)
            try:
                stdout = result.stdout.decode("utf-8", errors="replace")
            except AttributeError:
                stdout = result.stdout or ""
            if result.returncode != 0:
                return -1, result.stderr.decode("utf-8", errors="replace") if isinstance(result.stderr, bytes) else ""

        return 200, stdout

    def fetch_crumb(self) -> None:
        status, body = self._curl("/crumbIssuer/api/json")
        if status == -1:
            raise ConnectionError(f"Failed to fetch crumb: {body}")
        data = json.loads(body)
        self._crumb = data["crumb"]
        self._crumb_field = data["crumbRequestField"]

    def list_jobs(self) -> list[dict]:
        _, body = self._curl("/api/json?tree=jobs%5Bname,url,color%5D")
        data = json.loads(body)
        return data.get("jobs", [])

    def get_job_params(self, job_name: str) -> list[dict]:
        encoded = job_name.replace(" ", "%20")
        path = f"/job/{encoded}/api/json?tree=property%5BparameterDefinitions%5Bname,type,defaultParameterValue%5Bvalue%5D,choices%5D%5D"
        _, body = self._curl(path)
        data = json.loads(body)
        for prop in data.get("property", []):
            if "parameterDefinitions" in prop:
                return prop["parameterDefinitions"]
        return []

    def trigger_build(self, job_name: str, params: dict[str, str]) -> int | None:
        self.fetch_crumb()
        encoded = job_name.replace(" ", "%20")
        json_params = json.dumps({"parameter": [{"name": k, "value": v} for k, v in params.items()]})
        path = f"/job/{encoded}/build"
        data = {"json": json_params}
        status, body = self._curl(path, method="POST", data=data)
        if status == -1:
            raise ConnectionError(f"Failed to trigger build: {body}")
        # Jenkins returns 201 on success with a queue URL
        # Try to get the queue item number
        queue_url = self._get_queue_number(job_name)
        return queue_url

    def _get_queue_number(self, job_name: str) -> int | None:
        encoded = job_name.replace(" ", "%20")
        _, body = self._curl(f"/job/{encoded}/api/json?tree=nextBuildNumber")
        try:
            data = json.loads(body)
            return data.get("nextBuildNumber")
        except (json.JSONDecodeError, KeyError):
            return None

    def get_build_info(self, job_name: str, build_number: int) -> BuildInfo:
        encoded = job_name.replace(" ", "%20")
        path = f"/job/{encoded}/{build_number}/api/json"
        _, body = self._curl(path)
        data = json.loads(body)
        params = {}
        for action in data.get("actions", []):
            if action and "parameters" in action:
                for p in action["parameters"]:
                    params[p["name"]] = str(p.get("value", ""))
        return BuildInfo(
            number=data["number"],
            url=data["url"],
            result=data.get("result"),
            building=data.get("building", False),
            duration=data.get("duration", 0),
            timestamp=data.get("timestamp", 0),
            parameters=params,
            triggered_by=self._extract_user_from_actions(data.get("actions", [])),
        )

    def get_build_log(self, job_name: str, build_number: int) -> str:
        encoded = job_name.replace(" ", "%20")
        path = f"/job/{encoded}/{build_number}/consoleText"
        _, body = self._curl(path)
        return body

    def get_last_build_number(self, job_name: str) -> int | None:
        encoded = job_name.replace(" ", "%20")
        _, body = self._curl(f"/job/{encoded}/api/json?tree=lastBuild%5Bnumber%5D")
        try:
            data = json.loads(body)
            return data.get("lastBuild", {}).get("number")
        except (json.JSONDecodeError, KeyError):
            return None

    def get_recent_builds(self, job_name: str, count: int = 10) -> list[dict]:
        encoded = job_name.replace(" ", "%20")
        path = f"/job/{encoded}/api/json?tree=builds%5Bnumber,result,timestamp,building,duration,actions%5Bcauses%5BuserId,userName,shortDescription%5D%5D%5D%7B0,{count}%7D"
        _, body = self._curl(path)
        try:
            data = json.loads(body)
            builds = data.get("builds", [])
            for build in builds:
                build["triggered_by"] = self._extract_user_from_actions(build.get("actions", []))
            return builds
        except json.JSONDecodeError:
            return []

    def _extract_user_from_actions(self, actions: list) -> str:
        for action in actions:
            if not action or "causes" not in action:
                continue
            for cause in action["causes"]:
                user_id = cause.get("userId", "")
                if user_id:
                    return user_id
                desc = cause.get("shortDescription", "")
                if "Started by user" in desc:
                    return desc.replace("Started by user ", "").strip()
        return ""

    def stop_build(self, job_name: str, build_number: int) -> bool:
        self.fetch_crumb()
        encoded = job_name.replace(" ", "%20")
        path = f"/job/{encoded}/{build_number}/stop"
        status, _ = self._curl(path, method="POST")
        return status != -1
