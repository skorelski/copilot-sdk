# Release-notes agent (Copilot SDK, v2)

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
1. `CopilotClient(mode="coding-agent")` starts the Copilot runtime and manages its lifecycle.
2. `create_session` configures the model, permissions, streaming events, and two custom tools
   (`git_log`, `git_diff_stat`), each with a Pydantic schema for its parameters.
3. The agent decides when to call the tools, then streams Markdown back via
   streamed `AssistantMessageDeltaData` events.

## Notes
- Uses `microsoft-copilot-sdk` (v2). The old `github-copilot-sdk` package is deprecated;
  uninstall it first with `pip uninstall github-copilot-sdk`.
- The agent is limited to the two git tools via `available_tools`; `approve_all` only sees those.
