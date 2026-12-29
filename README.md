<p align="center">
  <img src="docs/assets/banner.svg" alt="JenSher, Jenkins Sherlock: tells you why the build failed, where, and the exact fix" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Dev-Raj-2/JenSher/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Dev-Raj-2/JenSher/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-89dceb?logo=python&logoColor=white">
  <img alt="Claude Code skill" src="https://img.shields.io/badge/Claude%20Code-skill-cba6f7">
  <img alt="Jenkins: read-only" src="https://img.shields.io/badge/Jenkins-read--only-94e2d5?logo=jenkins&logoColor=white">
  <img alt="Runs on your machine" src="https://img.shields.io/badge/runs-on%20your%20machine-a6e3a1">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-f9e2af"></a>
</p>

<p align="center">
  <a href="#-get-started"><b>Get started</b></a> ·
  <a href="#-try-it-without-a-jenkins"><b>Try it without Jenkins</b></a> ·
  <a href="#-the-usual-suspects"><b>Failure patterns</b></a> ·
  <a href="#-configuration"><b>Configuration</b></a> ·
  <a href="#-what-it-can-and-cannot-do"><b>Safety</b></a>
</p>

---

**Ask "why did build 1234 fail?" and get the real reason, the sub-job it happened in, and a fix
you can paste.** JenSher reads the build from Jenkins, follows a parent job down to the sub-job
that actually broke, matches the log against known failure patterns, remembers every failure it
has seen, and lets Claude explain it in plain English. No server, no database, nothing to deploy.

<p align="center">
  <img src="docs/demo.gif" alt="JenSher in Claude Code diagnosing a failed build: follows my-pipeline #1234 into deploy-web-app #567, matches the NX pattern, finds 3 past occurrences and gives the fix" width="100%">
  <br><sub><i>The Claude Code skill on a made-up pipeline. The JenSher tool calls run live against
  <a href="demo/fake_jenkins.py"><code>demo/fake_jenkins.py</code></a>; the diagnosis is replayed from a
  real Claude Code session over that same output. <a href="demo/README.md">Reproduce it</a>.</i></sub>
</p>

> [!NOTE]
> Early days (v0.3). It works and it's tested, but expect changes before 1.0.

## 🔎 Why JenSher

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🧬 Finds the build that really broke</h3>
      A pipeline that triggers other jobs fails with a useless "sub-build failed". JenSher reads the
      parent log, finds the failed sub-job and its build number, and analyses that log instead.
    </td>
    <td width="50%" valign="top">
      <h3>🧩 Knows the usual suspects</h3>
      14 built-in patterns, from NX and npm conflicts to OOM kills, Liquibase checksums, Docker image
      pulls and Lambda concurrency, each with a specific fix. Add your own in a JSON file.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>🧠 Remembers every case</h3>
      Each analysis is saved locally and searchable. Three alike become a <b>pattern</b> with a count,
      the build time lost, and a suggested systemic fix, so "this again?" has an answer.
    </td>
    <td valign="top">
      <h3>🤝 Two ways to run it</h3>
      <code>jcli</code>, a terminal agent backed by Claude (Anthropic API or AWS Bedrock), or a
      <b>Claude Code skill</b>, where Claude Code does the reasoning and no API key is needed.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>🔒 Read-only on Jenkins</h3>
      It reads builds, parameters and logs. It has no tool to trigger, stop or change a build, so a
      curious question can't turn into a redeploy.
    </td>
    <td valign="top">
      <h3>🛠️ Fixes, with your say-so</h3>
      The optional code fixer finds the failing branch in your local clone and proposes an edit as a
      diff. Nothing is written until you answer <b>y</b>, and it can't commit or push.
    </td>
  </tr>
</table>

## 🧭 How it works

<p align="center">
  <img src="docs/assets/how-it-works.svg" alt="How JenSher works: you ask; it fetches the build and log read-only, follows sub-jobs to the one that broke, matches 14 built-in patterns plus yours, checks memory for earlier occurrences and time lost, then Claude explains the cause and exact fix, which is saved to memory. The optional fixer checks out the failing branch locally and proposes an edit that is applied only after you answer y." width="100%">
</p>

The detailed version, including the agent loop, the provider layer and the memory model, is in
[docs/architecture.md](docs/architecture.md).

## 🚀 Get started

You need **Python 3.11+**, `curl`, and a Jenkins API token (Jenkins → your name → **Configure**
→ **API Token** → **Add new Token**).

<details open>
<summary><b>🅰️ As a Claude Code skill (no API key)</b></summary>
<br>

```bash
git clone https://github.com/Dev-Raj-2/JenSher.git && cd JenSher
./install.sh        # venv + jcli on your PATH + the skill linked into ~/.claude/skills
jcli configure      # Jenkins URL, user, token, default job
```

Restart [Claude Code](https://docs.anthropic.com/en/docs/claude-code) and ask *"why did build 1234
fail?"*, or run `/jensher`. `install.sh` also adds a one-line routing rule to `~/.claude/CLAUDE.md`
so Jenkins questions find the skill; set `JENSHER_NO_ROUTING=1` to skip that.

</details>

<details>
<summary><b>🅱️ As the <code>jcli</code> terminal agent</b></summary>
<br>

```bash
pipx install "jensher[anthropic] @ git+https://github.com/Dev-Raj-2/JenSher.git"
#   or, for AWS Bedrock:  pipx install "jensher[bedrock] @ git+https://github.com/Dev-Raj-2/JenSher.git"
export ANTHROPIC_API_KEY=sk-ant-...     # or set up Bedrock in `jcli configure`
jcli configure
jcli why 1234
```

`jcli configure` writes `~/.config/jenkins-cli/config.json` with owner-only permissions. If your
Jenkins sits behind Cloudflare Access, install
[`cloudflared`](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
and set `cloudflared_path`; otherwise plain `curl` is used.

</details>

### 🧪 Try it without a Jenkins

A tiny fake Jenkins with fictional builds ships in [`demo/`](demo/README.md):

```bash
python3 demo/fake_jenkins.py &                  # http://127.0.0.1:8765
python3 demo/demo.py setup /tmp/jsh-demo        # demo config + 3 past failures in memory
HOME=/tmp/jsh-demo jcli tool analyze_failure '{"build_number": 1234}'
HOME=/tmp/jsh-demo jcli tool get_build_summary '{}'
```

`HOME=/tmp/jsh-demo` keeps the demo away from your real config. `jcli tool` runs a single tool and
prints its JSON, with no LLM involved.

## ⌨️ Commands

| | Command | What it does |
|:-:|---|---|
| 💬 | `jcli` | Start the conversational agent |
| ❓ | `jcli why <num> [job]` | Explain why a build failed (default job if you leave `job` out) |
| 📊 | `jcli summary` | Pass/fail rate and time lost for the default job |
| 📜 | `jcli history` | Recent failures from memory |
| 🔁 | `jcli patterns` | Recurring failures, with counts and time lost |
| ⚖️ | `jcli diff <a> <b>` | Compare two builds' parameters and outcomes |
| 📋 | `jcli jobs` | List Jenkins jobs and their status |
| 🔧 | `jcli tool <name> '<json>'` | Run one tool headlessly and print its JSON (no LLM) |
| ⚙️ | `jcli configure` | Set up Jenkins and the LLM provider |

Inside the agent, just talk:

```
why did 1234 fail?            show my builds              what failed this week?
compare build 1230 and 1234   fix it                      what's the systemic fix for the NX failures?
```

## 🧩 The usual suspects

Built-in patterns, checked after your own. Each match comes with a root cause and a specific fix.

| | Category | Catches |
|:-:|---|---|
| 🧱 | `NX_PROJECT_NOT_FOUND` | NX can't find a project: usually a branch behind the default branch |
| 📦 | `NPM_DEPENDENCY_CONFLICT` | npm or Yarn can't resolve conflicting package versions |
| 🎼 | `COMPOSER_DEPENDENCY_CONFLICT` | PHP Composer version constraints that can't be satisfied |
| 🌿 | `GIT_BRANCH_NOT_FOUND` | Clone or fetch of a branch or repo that doesn't exist |
| 🐳 | `ECR_IMAGE_NOT_FOUND` | A Docker image or tag missing from the registry |
| 🚢 | `DOCKER_PULL_FAILED` | ECS can't pull the container image |
| 🔐 | `ECS_SECRETS_ACCESS` | An ECS task that can't read its secrets at start-up |
| 🐘 | `DATABASE_CONNECTION` | PostgreSQL refused the connection |
| 🧾 | `LIQUIBASE_CHECKSUM_MISMATCH` | A changeset edited after it was applied |
| ⏱️ | `BUILD_TIMEOUT` | A step that ran past its time limit |
| 💥 | `OOM_KILLED` | Out of memory (exit code 137) |
| λ | `LAMBDA_CONCURRENCY_EXHAUSTED` | The account's unreserved Lambda concurrency ran out |
| 🎨 | `FRONTEND_BUILD_FAILED` | A frontend build that failed without logging why |
| 🐚 | `SHELL_COMMAND_FAILED` | A shell step that exited non-zero in AWS CodeBuild |

### ✍️ Teach it your own

Create `~/.config/jenkins-cli/failure_patterns.json`, or point `patterns_file` at any JSON file:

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

`pattern` is a Python regular expression matched case-insensitively against the whole log. Your
patterns run **before** the built-ins, so they can override them; entries with an invalid regex are
skipped. More examples are in [`failure_patterns.example.json`](failure_patterns.example.json). If a
pattern would help everyone, a pull request adding it to `KNOWN_PATTERNS` in
[`jensher/failure_analyzer.py`](jensher/failure_analyzer.py) is very welcome.

## 🧰 Configuration

<details>
<summary><b>Every key in <code>~/.config/jenkins-cli/config.json</code></b></summary>
<br>

| Key | Purpose |
|---|---|
| `url`, `username`, `api_token` | Jenkins connection |
| `cloudflared_path` | `cloudflared` only if Jenkins is behind Cloudflare Access. Empty means plain `curl`. |
| `default_job` | The job used when you don't name one, e.g. `"my-pipeline"` |
| `job_aliases` | Short names for jobs, e.g. `{"deploy": "deploy-web-app"}`. Case-insensitive. |
| `repos_dir` | Where your repos are cloned, for the code fixer. Default `~/repos`. |
| `repo_map` | Build parameter → repo folder, e.g. `{"ApiBranch": "api-service"}`, so a build's branch parameters map to local clones |
| `patterns_file` | An extra failure-pattern file |
| `provider` | `"anthropic"` or `"bedrock"`. Empty: Bedrock when `bedrock_model_arn` is set, else Anthropic. `JENSHER_PROVIDER` overrides it. |
| `anthropic_model` | Default `claude-sonnet-5-5` |
| `anthropic_api_key` | Optional; the `ANTHROPIC_API_KEY` environment variable wins |
| `anthropic_refusal_fallback` | Default `true`: if the model declines, the API retries on a fallback model |
| `aws_profile`, `aws_region` | Bedrock credentials. The region falls back to `AWS_REGION`, `AWS_DEFAULT_REGION`, then the profile's own. |
| `bedrock_model_arn` | Bedrock model ID or inference profile ARN |

With `"default_job": "my-pipeline"` and `"job_aliases": {"deploy": "deploy-web-app"}`,
*"why did the deploy build 567 fail?"* looks up `deploy-web-app #567`, and `jcli why 1234` looks
up `my-pipeline #1234`. Different aliases usually have their own build numbers.

</details>

## 🔍 What it can and cannot do

| | Can it? |
|---|:-:|
| Read jobs, builds, parameters and console logs | ✅ |
| Trigger, stop, or change a build or job | ❌ There is no tool for it |
| Fetch and check out the failing branch in your local clone (code fixer) | ✅ |
| Write a file | ✅ Only after it shows the diff and you answer **y** |
| Commit or push | ❌ There is no tool for it |
| Send your Jenkins token anywhere but your Jenkins | ❌ |

## 🔐 Privacy

- **Build logs, error messages and tool results go to the LLM you configure** (Anthropic or AWS
  Bedrock), including any source files the code tools read. Don't point it at logs you may not
  share with that provider.
- In skill mode the same data goes to the model your Claude Code session uses.
- Your Jenkins token stays in `~/.config/jenkins-cli/config.json` (mode 600) and is only sent to
  your Jenkins.
- Memory and patterns are plain JSON files under `~/.config/jenkins-cli/`, private to your user.

## 🛠️ Development

```bash
git clone https://github.com/Dev-Raj-2/JenSher.git && cd JenSher
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check . && pytest
```

The skill keeps stdlib-only copies of `config.py`, `jenkins_client.py`, `failure_analyzer.py` and
`build_memory.py` under `.claude/skills/jensher/scripts/jsh/`. Change both;
`tests/test_skill_sync.py` fails if they drift apart.

The demo GIF is recorded with [VHS](https://github.com/charmbracelet/vhs): `vhs demo/jensher.tape`.
See [demo/README.md](demo/README.md).

## 🗺️ Roadmap

- [x] Failure diagnosis that follows parent jobs into the failed sub-job
- [x] 14 built-in failure patterns, plus your own
- [x] Local memory with TF-IDF search and recurring-pattern stats
- [x] Optional code fixer with diff preview and confirmation
- [x] Anthropic API and AWS Bedrock providers
- [x] Claude Code skill that needs no API key
- [x] A fake Jenkins for trying it out and recording demos
- [ ] Ask before checking out a branch, not just before editing
- [ ] Stage-level detail for Declarative Pipelines (the `failed_stage` field)
- [ ] First release on PyPI
- [ ] More built-in patterns: pull requests welcome

## 🙏 Thanks

- [Jenkins](https://www.jenkins.io/) and its REST API, which make all of this possible.
- [Claude](https://www.anthropic.com/claude) and [Claude Code](https://docs.anthropic.com/en/docs/claude-code) do the reasoning.
- [VHS](https://github.com/charmbracelet/vhs) by Charm records the demo, in the
  [Catppuccin](https://github.com/catppuccin/catppuccin) Mocha colours this README borrows.
- [Rich](https://github.com/Textualize/rich) draws the terminal UI.

## 📄 Licence

[MIT](LICENSE). Use it, change it, share it.
