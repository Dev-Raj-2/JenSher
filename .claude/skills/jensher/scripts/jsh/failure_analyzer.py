# Vendored copy of jensher/failure_analyzer.py for the Claude Code skill (stdlib only). Keep in sync.
"""Regex-based build failure analysis.

Built-in patterns live in KNOWN_PATTERNS. Users can add their own patterns in a JSON
file (a list of {"pattern", "summary", "root_cause", "fix", "category"} objects) at
~/.config/jenkins-cli/failure_patterns.json, or point "patterns_file" in config.json
at another file. User patterns are checked before the built-ins.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

PATTERNS_FILE = Path.home() / ".config" / "jenkins-cli" / "failure_patterns.json"


@dataclass
class FailureReport:
    summary: str
    root_cause: str
    failed_stage: str
    fix_suggestion: str
    relevant_lines: list[str] = field(default_factory=list)
    known_pattern: bool = False
    category: str = ""


KNOWN_PATTERNS = [
    {
        "pattern": r"docker.*error.*manifest.*not found",
        "category": "ECR_IMAGE_NOT_FOUND",
        "summary": "Docker image pull failed — image/tag doesn't exist in ECR",
        "root_cause": "The Docker image for this service/branch was never built, or the build failed in a prior step. The tag referenced in the task definition doesn't exist in ECR.",
        "fix": "1. Check if the image exists: aws ecr describe-images --repository-name <service-name> --image-ids imageTag=<branch-or-env-tag>\n2. If missing, re-run the Docker build step or trigger a fresh build for this service.\n3. If the tag is wrong, check the deploy script that generates the image tag — it may be using an old branch name.",
    },
    {
        "pattern": r"error.*connection refused.*5432|could not connect to server.*PostgreSQL",
        "category": "DATABASE_CONNECTION",
        "summary": "Database connection refused — PostgreSQL not reachable",
        "root_cause": "The RDS instance is either still starting, the security group blocks the ECS task's IP, or the DB endpoint in the environment config is wrong.",
        "fix": "1. Check RDS status in AWS Console — if it's 'starting' or 'modifying', wait 2-3 minutes.\n2. Verify security group allows inbound on port 5432 from the ECS task's security group.\n3. Check the DB_HOST environment variable in the task definition matches the RDS endpoint.\n4. If this is a freshly provisioned environment, the DB may not have been created yet — check your Terraform/CloudFormation.",
    },
    {
        "pattern": r"npm ERR!|yarn error|ERESOLVE|peer dep",
        "category": "NPM_DEPENDENCY_CONFLICT",
        "summary": "NPM/Yarn dependency resolution failed — conflicting package versions",
        "root_cause": "Two or more packages require incompatible versions of a shared dependency. Usually happens after a merge/rebase brings in a new package that conflicts with existing ones.",
        "fix": "1. Locally: rm -rf node_modules package-lock.json && npm install\n2. If ERESOLVE: npm install --legacy-peer-deps (temporary fix)\n3. Check which package conflicts: npm ls <conflicting-package>\n4. Long-term: pin the conflicting dependency version in package.json resolutions/overrides.\n5. If lockfile is corrupted from a bad merge: git checkout origin/main -- package-lock.json && npm install",
    },
    {
        "pattern": r"composer.*your requirements could not be resolved",
        "category": "COMPOSER_DEPENDENCY_CONFLICT",
        "summary": "PHP Composer dependency conflict — version constraints incompatible",
        "root_cause": "A package requires a version of another package that conflicts with what's already specified in composer.json.",
        "fix": "1. Run locally: composer update --dry-run to see what's conflicting.\n2. Check if a recently merged PR bumped a dependency version.\n3. If it's a minor version conflict: composer update <conflicting-package> --with-all-dependencies\n4. If a package was yanked/removed: check Packagist for the correct version range.",
    },
    {
        "pattern": r"fatal:.*not found|fatal:.*does not exist|Could not resolve host",
        "category": "GIT_BRANCH_NOT_FOUND",
        "summary": "Git clone/fetch failed — branch or repo not found",
        "root_cause": "The branch name specified in the build parameters doesn't exist in the remote repository. Either it was deleted, never pushed, or there's a typo in the branch name.",
        "fix": "1. Verify the branch exists: git ls-remote origin | grep <branch-name>\n2. If the branch was deleted, check if it was merged and the build parameter needs updating.\n3. If it's a typo, re-trigger the build with the correct branch name.\n4. If 'Could not resolve host': the Jenkins agent has DNS issues — check network connectivity.",
    },
    {
        "pattern": r"ResourceInitializationError|unable to pull secrets",
        "category": "ECS_SECRETS_ACCESS",
        "summary": "ECS task failed to start — cannot access secrets or resources",
        "root_cause": "The ECS task's IAM role doesn't have permission to access one or more secrets in AWS Secrets Manager, or a referenced secret doesn't exist in this environment.",
        "fix": "1. Check which secret failed: look for the secret ARN in the error message.\n2. Verify the secret exists: aws secretsmanager describe-secret --secret-id <secret-name>\n3. Check the task role has secretsmanager:GetSecretValue permission for that secret.\n4. If it's a newly created environment, the secret may need to be created: check the environment setup scripts/Terraform.",
    },
    {
        "pattern": r"CannotPullContainerError|image.*not found|pull access denied",
        "category": "DOCKER_PULL_FAILED",
        "summary": "ECS cannot pull container image from ECR",
        "root_cause": "The image tag doesn't exist in ECR. Either the Docker build step failed/was skipped, or the image was pushed to a different repo/tag than what the task definition references.",
        "fix": "1. Check ECR for the image: aws ecr describe-images --repository-name <repo> --image-ids imageTag=<tag>\n2. If missing: the Docker build step likely failed earlier in the pipeline — check previous build stages.\n3. If 'pull access denied': the ECS task execution role needs ecr:GetDownloadUrlForLayer and ecr:BatchGetImage permissions.\n4. Check if the ECR repo exists in the correct region.",
    },
    {
        "pattern": r"NX\s+Cannot find project",
        "category": "NX_PROJECT_NOT_FOUND",
        "summary": "NX workspace project not found — missing project registration",
        "root_cause": "The NX workspace configuration doesn't include the referenced project. This happens when a new library/app was added on the default branch but the feature branch hasn't picked it up yet (branch is behind).",
        "fix": "1. Rebase your branch on the default branch: git fetch origin && git rebase origin/main\n2. If you can't rebase, cherry-pick the commit that added the project to workspace.json/project.json.\n3. Verify the project exists after rebase: npx nx show project <project-name>\n4. If the project genuinely doesn't exist yet, add it: npx nx g @nx/workspace:library <project-name>",
    },
    {
        "pattern": r"Command did not exit successfully.*exit status \d+",
        "category": "SHELL_COMMAND_FAILED",
        "summary": "Shell command failed in CodeBuild — non-zero exit",
        "root_cause": "A build script exited with a non-zero status. The actual error is in the lines immediately BEFORE this message — this line is just the shell reporting the failure.",
        "fix": "1. Look at the 5-10 lines ABOVE this error in the log — that's where the real failure is.\n2. Common causes: a compile error, a failed test, a missing binary, or a permission issue.\n3. Run the failing command locally to reproduce: check the buildspec.yml for the exact command.\n4. If exit code is 137: OOM kill. If 143: SIGTERM (timeout).",
    },
    {
        "pattern": r"Build timed out|Deadline exceeded|Timeout.*waiting",
        "category": "BUILD_TIMEOUT",
        "summary": "Build timed out — step exceeded time limit",
        "root_cause": "A build step took longer than its configured timeout. Common causes: a service never became healthy (stuck in crash loop), a test has an infinite loop, or resource starvation is making everything slow.",
        "fix": "1. Check WHICH step timed out — look for the last stage/phase marker before the timeout.\n2. If it's 'waiting for backend to come up': check ECS service events for crash loops (aws ecs describe-services).\n3. If it's a test suite: check for infinite loops, missing mocks, or tests waiting for a service that isn't running.\n4. If the whole build is slow: check Jenkins agent resource usage — Docker image accumulation can cause this.",
    },
    {
        "pattern": r"OOMKilled|out of memory|Cannot allocate memory|exit code: 137",
        "category": "OOM_KILLED",
        "summary": "Out of memory — container killed (exit code 137)",
        "root_cause": "The container exceeded its memory limit and was killed by the kernel (OOM killer). Exit code 137 = SIGKILL from OOM. Often caused by memory leaks, large data loads, or too many Docker images on the host.",
        "fix": "1. If ECS task: increase memory in task definition (current limit visible in ECS console).\n2. If Jenkins host: check Docker image accumulation — run: docker system df\n3. Clean up: docker image prune -a --filter 'until=24h'\n4. If it's a specific service: check recent changes for large in-memory operations, unbounded queries, or missing pagination.\n5. Long-term: add a Docker cleanup step to the pipeline or a nightly prune cron.",
    },
    {
        "pattern": r"liquibase.*error|migration.*failed|changeset.*error|changesets check sum|ValidationFailedException.*Validation Failed",
        "category": "LIQUIBASE_CHECKSUM_MISMATCH",
        "summary": "Liquibase checksum mismatch — changeset was modified after being applied to the database",
        "root_cause": "A changeset file was modified after it was already executed against the database. The stored checksum no longer matches the file content. Usually caused by a rebase or merge pulling in a different version of the file.",
        "fix": "Clear the checksum so Liquibase recalculates it on next run:\n\nUPDATE DATABASECHANGELOG\n  SET MD5SUM = NULL\n  WHERE ID = '<changeset-id-from-error>'\n  AND FILENAME LIKE '%<filename-from-error>.xml';\n\nAlternatively, if the file change was accidental, revert the file to its original content via git.",
    },
    {
        "pattern": r"FE build failed \[\]|frontend.*build.*failed",
        "category": "FRONTEND_BUILD_FAILED",
        "summary": "Frontend build failed silently — no error detail captured in Jenkins",
        "root_cause": "The frontend CodeBuild pipeline failed but Jenkins only captured an empty error array. The real error is in AWS CodeBuild logs, not Jenkins.",
        "fix": "1. Open AWS Console → CodeBuild → find the build triggered by this Jenkins run.\n2. Check the build logs there for the actual compilation/build error.\n3. Common causes: TypeScript errors, missing imports, or dependency issues that only surface in the CI build (not locally).\n4. Run the build locally: npm run build (or the equivalent NX command for your project).",
    },
    {
        "pattern": r"ReservedConcurrentExecutions.*UnreservedConcurrentExecution below its minimum|UnreservedConcurrentExecution below its minimum value",
        "category": "LAMBDA_CONCURRENCY_EXHAUSTED",
        "summary": "Lambda reserved concurrency limit exhausted — account pool depleted",
        "root_cause": "The AWS account's Lambda concurrent execution pool is full. Each Lambda with ReservedConcurrentExecutions carves out from the account total (default: 1000). AWS requires at least 100 to remain unreserved. Many environments that each deploy Lambdas with reserved concurrency deplete the pool.",
        "fix": "1. Check what's consuming your concurrency pool:\n   aws lambda list-functions --region <your-region> --query \"Functions[?ReservedConcurrentExecutions!=null].[FunctionName,ReservedConcurrentExecutions]\" --output table\n2. Delete stale Lambda functions from old environments you no longer need.\n3. Or reduce reservedConcurrentExecutions in your IaC (CDK/Terraform/SAM) (or remove it — Lambdas still work, they just share the unreserved pool).\n4. Or request a limit increase:\n   aws service-quotas request-service-quota-increase --service-code lambda --quota-code L-B99A9384 --desired-value 2000 --region <your-region>\n5. Long-term: add a cleanup cron/pipeline that tears down ephemeral environments older than N days.",
    },
]


def find_failed_subjob(log_text: str) -> tuple[str, int] | None:
    """Extract the failed sub-job name and build number from a parent (e.g. MultiJob plugin) log."""
    pattern = r"Finished Build : #(\d+) of Job : (.+?) with status : FAILURE"
    matches = re.findall(pattern, log_text)
    if matches:
        build_num, job_name = matches[-1]
        return (job_name.strip(), int(build_num))
    return None


def _config_patterns_file() -> Path | None:
    try:
        from .config import get_config
        configured = get_config().patterns_file
    except (SystemExit, Exception):
        return None
    return Path(configured).expanduser() if configured else None


def load_custom_patterns(paths: list[Path] | None = None) -> list[dict]:
    """Load user-defined patterns. Invalid files/entries are skipped."""
    if paths is None:
        paths = [p for p in (_config_patterns_file(), PATTERNS_FILE) if p]
    patterns = []
    seen = set()
    for path in paths:
        path = Path(path)
        if path in seen or not path.exists():
            continue
        seen.add(path)
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        for entry in data if isinstance(data, list) else []:
            if not isinstance(entry, dict) or not entry.get("pattern"):
                continue
            try:
                re.compile(entry["pattern"])
            except re.error:
                continue
            patterns.append({
                "pattern": entry["pattern"],
                "summary": entry.get("summary", "Custom pattern matched"),
                "root_cause": entry.get("root_cause", ""),
                "fix": entry.get("fix", ""),
                "category": entry.get("category", ""),
            })
    return patterns


def get_patterns(extra_paths: list[Path] | None = None) -> list[dict]:
    """User patterns first (so they can override), then the built-ins."""
    return load_custom_patterns(extra_paths) + KNOWN_PATTERNS


def analyze_log(log_text: str, patterns: list[dict] | None = None) -> FailureReport:
    lines = log_text.split("\n")

    for pattern_def in (get_patterns() if patterns is None else patterns):
        if re.search(pattern_def["pattern"], log_text, re.IGNORECASE):
            relevant = _extract_relevant_lines(lines, pattern_def["pattern"])
            return FailureReport(
                summary=pattern_def["summary"],
                root_cause=pattern_def["root_cause"],
                failed_stage=_detect_stage(lines),
                fix_suggestion=pattern_def["fix"],
                relevant_lines=relevant,
                known_pattern=True,
                category=pattern_def.get("category", ""),
            )

    error_lines = _extract_error_lines(lines)
    stage = _detect_stage(lines)

    return FailureReport(
        summary="Unknown failure — no matching pattern found",
        root_cause=_guess_root_cause(error_lines),
        failed_stage=stage,
        fix_suggestion=f"Review the error lines below. Consider adding a pattern for it to {PATTERNS_FILE}.",
        relevant_lines=error_lines[:20],
        known_pattern=False,
    )


def _detect_stage(lines: list[str]) -> str:
    current_stage = "Unknown"
    for line in lines:
        if "Phase:" in line or "Stage:" in line or "[Pipeline]" in line:
            stage_match = re.search(r"(?:Phase|Stage|phase|stage)[:\s]+(.+?)(?:\s*$|\s*\[)", line)
            if stage_match:
                current_stage = stage_match.group(1).strip()
        if re.search(r"(error|fail|exception)", line, re.IGNORECASE):
            break
    return current_stage


def _extract_relevant_lines(lines: list[str], pattern: str) -> list[str]:
    relevant = []
    for i, line in enumerate(lines):
        if re.search(pattern, line, re.IGNORECASE):
            start = max(0, i - 3)
            end = min(len(lines), i + 5)
            relevant.extend(lines[start:end])
            break
    return relevant


def _extract_error_lines(lines: list[str]) -> list[str]:
    errors = []
    for i, line in enumerate(lines):
        if re.search(r"(error|fatal|exception|failed|FAILURE)", line, re.IGNORECASE):
            if not re.search(r"(0 error|no error|error.js|error\.py|errorhandl)", line, re.IGNORECASE):
                start = max(0, i - 2)
                end = min(len(lines), i + 3)
                errors.extend(lines[start:end])
    return errors


def _guess_root_cause(error_lines: list[str]) -> str:
    if not error_lines:
        return "No clear error messages found in log. The build may have been aborted manually."
    combined = "\n".join(error_lines[:5])
    return f"First error occurrence:\n{combined}"


def extract_context_window(log_text: str, window_size: int = 300) -> str:
    """Extract the most relevant portion of a log around the failure point."""
    lines = log_text.split("\n")
    failure_idx = None

    for i in range(len(lines) - 1, -1, -1):
        if re.search(r"(FAILURE|FAILED|exit status [1-9]|Cannot find|Error:)", lines[i], re.IGNORECASE):
            if not re.search(r"(previous completed|Slack Notifications)", lines[i]):
                failure_idx = i
                break

    if failure_idx is None:
        for i in range(len(lines) - 1, -1, -1):
            if re.search(r"(error|fatal|exception)", lines[i], re.IGNORECASE):
                if not re.search(r"(0 error|no error|error\.js|errorhandl)", lines[i], re.IGNORECASE):
                    failure_idx = i
                    break

    if failure_idx is None:
        return "\n".join(lines[-window_size:])

    half = window_size // 2
    start = max(0, failure_idx - half)
    end = min(len(lines), failure_idx + half)
    return "\n".join(lines[start:end])


def save_pattern(summary: str, pattern: str, root_cause: str, fix: str,
                 category: str = "", path: Path | None = None) -> None:
    """Append a custom pattern to the user patterns file."""
    re.compile(pattern)
    target = Path(path) if path else PATTERNS_FILE
    patterns = []
    if target.exists():
        patterns = json.loads(target.read_text())
    patterns.append({
        "pattern": pattern,
        "summary": summary,
        "root_cause": root_cause,
        "fix": fix,
        "category": category,
    })
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(patterns, indent=2))
