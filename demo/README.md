# Demo: try JenSher without a Jenkins server

`fake_jenkins.py` is a tiny, stdlib-only Jenkins stand-in with fictional builds: a
`my-pipeline #1234` whose sub-job `deploy-web-app #567` fails with an NX "Cannot find
project" error. It is read-only and answers only the endpoints JenSher uses.

## Try the real tools against it

```bash
python3 demo/fake_jenkins.py &                  # http://127.0.0.1:8765
python3 demo/demo.py setup /tmp/jsh-demo        # demo config + 3 past failures in memory
HOME=/tmp/jsh-demo python3 .claude/skills/jensher/scripts/jensher.py analyze_failure '{"build_number": 1234}'
HOME=/tmp/jsh-demo jcli tool get_build_summary '{}'   # pass rate, failed builds, time lost
```

`HOME=/tmp/jsh-demo` keeps the demo config away from your real
`~/.config/jenkins-cli/`. The agent (`jcli`) still needs an Anthropic API key or Bedrock
access: `HOME=/tmp/jsh-demo jcli why 1234`.

## Re-record the GIF

Install [vhs](https://github.com/charmbracelet/vhs), start the fake Jenkins, then run
`vhs demo/jensher.tape`, which writes `docs/demo.gif`.

`demo.py replay` runs the skill's tools live and then prints the diagnosis Claude Code
gave for that output in a real session. The model's answer is replayed, so recording
needs no API key and the GIF is the same every time.
