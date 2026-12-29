# JenSher (Jenkins Sherlock)

[![CI](https://github.com/Dev-Raj-2/JenSher/actions/workflows/ci.yml/badge.svg)](https://github.com/Dev-Raj-2/JenSher/actions/workflows/ci.yml)

**A build detective for Jenkins.** Ask why a build failed and JenSher fetches the log,
drills into the sub-job that actually broke, matches it against known failure patterns,
checks its memory for past occurrences, and explains the fix in plain English. It can
also propose a code change in your local repos and apply it once you confirm.

It runs entirely on your machine: no server, no database, nothing to deploy.

You can use it in two ways:

- **`jcli`**, an interactive terminal agent backed by Claude through the
  [Anthropic API](https://docs.anthropic.com/) or AWS Bedrock.
- **A Claude Code skill**, where Claude Code does the reasoning and JenSher supplies
  the Jenkins data and memory. No API key or AWS account is needed for this mode.

---

## Demo

![JenSher diagnosing a failed build as a Claude Code skill](docs/demo.gif)

*The skill in Claude Code. The JenSher tool calls run live against [`demo/fake_jenkins.py`](demo/fake_jenkins.py); the diagnosis is replayed from a real Claude Code session over that same output. All jobs, branches and people are fictional. [Reproduce it](demo/README.md).*

The same question asked through the `jcli` terminal agent:

```
$ jcli why 1234

you  Analyze build #1234 of the job 'my-pipeline' and explain why it failed.
jcli
     ⚙ analyze_failure #1234
     ⚙ search_memory "NX project not found billing-dashboard"

 Build #1234 of my-pipeline failed in the sub-job deploy-web-app #567.

 Root cause: NX couldn't find project 'billing-dashboard'. The project was added
 on main last week, and the branch in WebBranch (feature/new-checkout) is behind main.

 Fix:
   git fetch origin && git rebase origin/main
   npx nx show project billing-dashboard   # confirm it now resolves

 I've seen this 3 times before (about 2h15m of lost build time).
 Systemic fix: add a CI pre-check that validates NX project references before
 triggering builds.

 Want me to look at the branch and propose a fix?
```

All names above are made up.

---

## Features

- **Failure diagnosis.** Analyzes any build by number and follows parent jobs
  (MultiJob-style) into the failed sub-job automatically.
- **Built-in failure patterns**, plus your own. The built-ins cover NX "project not
  found", npm/yarn dependency conflicts, Composer conflicts, Liquibase checksum
  mismatches, Docker/ECR image pull failures, ECS secrets access, database connection
  refused, missing git branches, timeouts, OOM kills, frontend build failures and
  Lambda reserved-concurrency exhaustion.
- **Persistent memory.** Every analysis is saved locally and searchable with TF-IDF.
  Three or more similar failures become a *pattern*, with an occurrence count, an
  estimate of time wasted and a suggested systemic fix.
- **Code fixer (optional).** Searches your local clones, checks out the failing branch
  and proposes a diff. Nothing is written, committed or pushed without your
  confirmation at each step.
- **Knows who you are.** "Show my builds" filters by your Jenkins username.
- **Read-only against Jenkins.** It never triggers, stops or changes builds.

---

## Requirements

- Python 3.11 or newer
- `curl`
- A Jenkins account and API token (Jenkins → your name → Configure → API Token → Add new Token)
- For the `jcli` agent, one of:
  - an Anthropic API key (`ANTHROPIC_API_KEY`), or
  - AWS credentials with access to Claude on Bedrock
- Optional: [`cloudflared`](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
  if your Jenkins is behind Cloudflare Access
- Optional: [Claude Code](https://docs.anthropic.com/en/docs/claude-code) for the skill

---

## Install

### pipx (recommended for the CLI)

```bash
pipx install "jensher[anthropic] @ git+https://github.com/Dev-Raj-2/JenSher.git"
# or, for Bedrock:
pipx install "jensher[bedrock] @ git+https://github.com/Dev-Raj-2/JenSher.git"
```

### From a clone

```bash
git clone https://github.com/Dev-Raj-2/JenSher.git
cd JenSher
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[anthropic]"      # or ".[bedrock]", or ".[all]"
```

### Everything, including the Claude Code skill

```bash
git clone https://github.com/Dev-Raj-2/JenSher.git
cd JenSher
./install.sh
```

`install.sh`:

1. creates `.venv` and installs the package with all extras,
2. links `jcli` into `~/.local/bin`,
3. symlinks the skill to `~/.claude/skills/jensher` (it stays current with `git pull`),
4. adds a short routing rule to `~/.claude/CLAUDE.md` so Jenkins questions trigger the
   skill. Set `JENSHER_NO_ROUTING=1` to skip this step.

---

## Configure

```bash
jcli configure
```

This asks for your Jenkins URL, username, API token, default job, repos directory and
LLM provider, and writes `~/.config/jenkins-cli/config.json` with owner-only
permissions. You can also copy [`config.example.json`](config.example.json) there and
edit it by hand.

| Key | Purpose |
|---|---|
| `url`, `username`, `api_token` | Jenkins connection |
| `cloudflared_path` | Set to `cloudflared` only if Jenkins is behind Cloudflare Access. Empty means plain `curl`. |
| `default_job` | Job used when you don't name one, e.g. `"my-pipeline"` |
| `job_aliases` | Short names → job names, e.g. `{"deploy": "deploy-web-app"}`. Aliases are case-insensitive. |
| `repos_dir` | Where your repos are cloned (for the code fixer). Default `~/repos`. |
| `repo_map` | Jenkins build parameter → repo folder, e.g. `{"ApiBranch": "api-service"}`. Lets the agent map a build's branch parameters to local repos. Empty by default. |
| `patterns_file` | Optional extra failure-pattern file (see below) |
| `provider` | `"anthropic"` or `"bedrock"`. If empty: Bedrock when `bedrock_model_arn` is set, else Anthropic. The `JENSHER_PROVIDER` env var overrides it. |
| `anthropic_model` | Default `claude-sonnet-5-5` |
| `anthropic_api_key` | Optional. The `ANTHROPIC_API_KEY` env var takes precedence. |
| `anthropic_refusal_fallback` | Default `true`. If the model declines a request, the API retries it on a fallback model. Set `false` to turn this off. |
| `aws_profile`, `aws_region` | Bedrock credentials. The region falls back to `AWS_REGION`, then `AWS_DEFAULT_REGION`, then the profile's default. |
| `bedrock_model_arn` | Bedrock model ID or inference profile ARN |

Example job setup:

```json
{
  "default_job": "my-pipeline",
  "job_aliases": {
    "build": "my-pipeline",
    "deploy": "deploy-web-app",
    "nightly": "nightly-integration-tests"
  }
}
```

With that, "why did the deploy build 567 fail?" looks up `deploy-web-app #567`, and
`jcli why 1234` looks up `my-pipeline #1234`.

---

## Usage

### CLI

| Command | What it does |
|---|---|
| `jcli` | Start the conversational agent |
| `jcli why <num> [job]` | Explain why a build failed (default job if `job` is omitted) |
| `jcli summary` | Pass/fail rate and estimated time wasted for the default job |
| `jcli history` | Recent failures from memory |
| `jcli patterns` | Recurring failure patterns with stats |
| `jcli diff <a> <b>` | Compare two builds' parameters and outcomes |
| `jcli jobs` | List Jenkins jobs and their status |
| `jcli tool <name> '<json>'` | Run one tool headlessly and print its JSON (no LLM) |
| `jcli configure` | Set up credentials |
| `jcli help` | Show help |

Inside the agent, just talk:

```
you: why did 1234 fail?
you: show my builds
you: what failed this week?
you: fix it
you: compare build 1230 and 1234
you: what's the systemic fix for the NX failures?
```

### Claude Code skill

After `./install.sh` and `jcli configure`, restart Claude Code and ask:

```
why did build 1234 fail?
show me JenSher failure patterns
what failed on the nightly job this week?
```

Or invoke it with `/jensher`. The skill runs
`python3 ~/.claude/skills/jensher/scripts/jensher.py <tool> '<json>'`, a stdlib-only
script that reads the same config and memory as `jcli`. Claude Code's own tools
handle code edits, with your confirmation.

---

## Adding your own failure patterns

Create `~/.config/jenkins-cli/failure_patterns.json` (or point `patterns_file` at any
JSON file). It is a list of objects:

```json
[
  {
    "pattern": "No space left on device",
    "category": "DISK_FULL",
    "summary": "Jenkins agent ran out of disk space",
    "root_cause": "The workspace or Docker storage on the build agent is full.",
    "fix": "1. df -h && docker system df\n2. docker system prune -af --filter 'until=24h'\n3. Add cleanWs() at the end of the pipeline."
  }
]
```

- `pattern` is a Python regular expression, matched case-insensitively against the
  whole log.
- Your patterns are checked **before** the built-ins, so you can override them.
- Entries with an invalid regex are skipped.
- `category` is what memory uses to group recurring failures.

See [`failure_patterns.example.json`](failure_patterns.example.json) for more examples.
If a pattern would be useful to everyone, please open a pull request adding it to
`KNOWN_PATTERNS` in `jensher/failure_analyzer.py`.

---

## Privacy

- **When you use `jcli`, build logs, error messages and tool results are sent to the LLM
  provider you configured** (Anthropic or AWS Bedrock). That includes the contents of
  any source files the agent reads with the code tools. Don't use it on logs you're not
  allowed to share with that provider.
- In skill mode, the same data goes to whichever model your Claude Code session uses.
- Your Jenkins token is stored locally in `~/.config/jenkins-cli/config.json`
  (mode 600) and is only sent to your Jenkins server.
- Memory and patterns are plain JSON files under `~/.config/jenkins-cli/`. Nothing is
  shared between users.

---

## How it works

See [docs/architecture.md](docs/architecture.md) for the agent loop, the provider
abstraction, pattern matching and the memory model.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

The skill vendors stdlib-only copies of a few modules under
`.claude/skills/jensher/scripts/jsh/`. When you change `jensher/config.py`,
`jensher/jenkins_client.py`, `jensher/failure_analyzer.py` or `jensher/build_memory.py`, update the
copy as well; `tests/test_skill_sync.py` checks that they match.

## License

[MIT](LICENSE)
