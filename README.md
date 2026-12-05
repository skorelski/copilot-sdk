# Release-notes agent (GitHub Copilot SDK)

A small agent that turns a git history range into grouped release notes.
It shows the core SDK pieces: client, session, custom tools, streaming events.

## Prerequisites
- Python 3.11+
- A GitHub Copilot subscription (free tier works, limited usage)
- Copilot CLI authenticated (`copilot --version`; the Python SDK bundles it)

## Run
```bash
pip install -r requirements.txt
python main.py /path/to/repo v1.2.0..HEAD
```

## How it works
1. `CopilotClient` starts the Copilot CLI in server mode and manages its lifecycle.
2. `create_session` configures the model, streaming, and two custom tools
   (`git_log`, `git_diff_stat`), each with a Pydantic schema for its parameters.
3. The agent decides when to call the tools, then streams Markdown back via
   `assistant.message_delta` events.

## Notes
- The SDK API here follows GitHub's quickstart. The PyPI package `github-copilot-sdk`
  is marked deprecated in favor of `microsoft-copilot-sdk`; check the migration
  guide before adopting this in a real project.
- `approve_all` is demo-grade. Restrict permissions before pointing this at anything important.
