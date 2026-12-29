# JenSher architecture

This document describes how the pieces of JenSher fit together. For installation and
usage, see the [README](../README.md).

## Two front ends, one data layer

```
                ┌──────────────────────────┐        ┌─────────────────────────────┐
                │  jcli (interactive agent)│        │  Claude Code skill          │
                │  jensher/cli.py, jensher/agent.py│        │  .claude/skills/jensher/    │
                └────────────┬─────────────┘        └──────────────┬──────────────┘
                             │ tool calls                          │ python3 jensher.py <tool> '<json>'
                ┌────────────▼─────────────┐        ┌──────────────▼──────────────┐
                │ Tool registry            │        │ Stdlib-only tool runner     │
                │ jensher/tools/*.py           │        │ scripts/jensher.py + jsh/   │
                └────────────┬─────────────┘        └──────────────┬──────────────┘
                             └──────────────┬──────────────────────┘
                                            │
            ┌───────────────┬───────────────┼────────────────┬──────────────────┐
            ▼               ▼               ▼                ▼                  ▼
     Jenkins client   Failure analyzer  Build memory    Branch resolver    Config
     (curl / cloud-   (regex patterns,  (TF-IDF over    (repo_map →        (~/.config/
      flared curl)     sub-job drill)    local JSON)     local repos)       jenkins-cli/)
```

- **`jcli`** runs its own agent loop and talks to an LLM (Anthropic API or AWS Bedrock).
- **The Claude Code skill** uses Claude Code itself as the model. Its script is
  stdlib-only and vendors copies of `config.py`, `jenkins_client.py`,
  `failure_analyzer.py` and `build_memory.py` under `scripts/jsh/`. A test
  (`tests/test_skill_sync.py`) fails if the copies drift from `jensher/`.

Both front ends read the same config and memory, so failures saved from one are
visible in the other.

## Agent loop (`jensher/agent.py`)

1. The system prompt (`jensher/prompts.py`) is extended at runtime with the current
   Jenkins user and the configured default job / job aliases.
2. Each user turn is sent with the tool definitions from the registry.
3. Streamed text is printed as it arrives; tool calls are executed and their results
   sent back. At most 15 model calls are made per turn.
4. `propose_edit` is special-cased: the diff is shown and nothing is written, committed
   or pushed without an explicit `y` from the user at each step.

Messages are kept in the Bedrock Converse format internally.

## LLM providers (`jensher/llm.py`)

`create_llm_client()` picks a provider from `provider` in the config (or the
`JENSHER_PROVIDER` env var). If neither is set, Bedrock is used when
`bedrock_model_arn` is present, otherwise the Anthropic API.

| Provider | Module | Auth | Notes |
|---|---|---|---|
| `anthropic` | `jensher/anthropic_client.py` | `ANTHROPIC_API_KEY` env var, `anthropic_api_key` in config, or the SDK's own credential resolution | Default model `claude-sonnet-5-5`. Translates Converse messages, tools and stream events to and from the Messages API, and replays each assistant turn's raw content (including thinking blocks) unchanged. Server-side refusal fallback is on by default (`anthropic_refusal_fallback`). |
| `bedrock` | `jensher/bedrock.py` | boto3 (profile from `aws_profile`, region from `aws_region` → `AWS_REGION`/`AWS_DEFAULT_REGION` → profile default) | Uses the Converse streaming API. On an expired SSO session the agent runs `aws sso login` and retries. |

Both clients expose the same small surface: `converse_stream()`, `model_name`,
`aws_profile` and `provider`. Adding another provider means implementing that surface.

## Failure analysis (`jensher/failure_analyzer.py`)

`analyze_failure`:

1. Fetches the console log of the requested build.
2. If it is a parent job (for example a MultiJob), finds the last
   `Finished Build : #N of Job : X with status : FAILURE` line and switches to that
   sub-job's log.
3. Runs the patterns in order: user patterns first, then the built-ins. The first
   match wins and returns a summary, root cause, fix, `category` and nearby lines.
4. With no match, returns the error lines it found and a context window around the
   last failure marker, so the model can reason over the raw log.

User patterns are loaded from `~/.config/jenkins-cli/failure_patterns.json` and from
`patterns_file` in the config. Entries with invalid regexes are skipped.

## Memory (`jensher/build_memory.py`)

- Stored as one JSON file per entry under `~/.config/jenkins-cli/memory/{failures,patterns,resolutions}/`.
- Search is TF-IDF with smoothed IDF, boosted for matches in the key and tags, and
  slightly decayed by age.
- When a failure is saved and 3 or more stored failures share its category (or the
  start of its summary), a `pattern-<CATEGORY>` entry is created or updated with the
  occurrence count, an estimate of time wasted (45 minutes per failure) and a
  suggested systemic fix.

## Jenkins access (`jensher/jenkins_client.py`)

All calls go through `curl` with Basic Auth (username + API token). If
`cloudflared_path` is set, requests go through `cloudflared access curl` instead, and an
expired Cloudflare Access session triggers `cloudflared access login`. The tools only
read from Jenkins; the client's trigger and stop helpers are not exposed as tools.

## Code tools (`jensher/tools/code_tools.py`)

`search_code`, `read_file`, `git_status`, `git_checkout_branch`, `propose_edit` and
`apply_edit` work on repos under `repos_dir`. A repo can be referred to by its folder
name or, through `repo_map`, by the Jenkins build parameter that selects its branch
(for example `ApiBranch` → `api-service`).

## Files on disk

| What | Where |
|---|---|
| Config (credentials) | `~/.config/jenkins-cli/config.json` (mode 600) |
| Custom failure patterns | `~/.config/jenkins-cli/failure_patterns.json` |
| Failure memory | `~/.config/jenkins-cli/memory/failures/` |
| Detected patterns | `~/.config/jenkins-cli/memory/patterns/` |
| Resolutions | `~/.config/jenkins-cli/memory/resolutions/` |
