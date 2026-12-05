# Copilot SDK review lab

An HTML page that runs code-review scenarios (PR review, security audit, test gaps,
breaking-change check, or your own diff) in two modes:

- **Simulation**: runs entirely in the browser with canned reviews. No setup.
- **Live**: the page calls a small Python backend that drives the GitHub Copilot SDK.

## Run it

```bash
pip install -r requirements.txt
python server.py            # http://127.0.0.1:8000
```

Open http://127.0.0.1:8000. If the backend is reachable the page switches to Live
automatically. You can also open `index.html` directly and type the backend URL.

Requirements: Python 3.11+, a GitHub Copilot subscription (free tier works with limited
usage), Copilot CLI authenticated (the Python SDK bundles the CLI).

## How it fits together

```
index.html  --POST /api/review (SSE)-->  server.py  -->  Copilot SDK  -->  Copilot CLI  -->  model
   ^                                         |
   |  delta / tool / done events             +-- custom tools: list_changed_files,
   +-----------------------------------------+                  scan_for_secrets, get_added_lines
```

- `server.py` creates one session per review, registers three read-only tools over the
  posted diff, and streams `delta`, `tool`, `done` and `error` events as server-sent events.
- `index.html` renders the Markdown as it streams and counts findings by severity.

## Notes

- Environment variable `COPILOT_MODEL` picks the model (default `auto`); `PORT` the port.
- The backend binds to localhost and uses `PermissionHandler.approve_all`, which also
  approves the CLI's built-in shell and file tools. The prompt tells the agent to use only
  the three tools, but that is an instruction, not a guarantee. Write a stricter permission
  handler before exposing this beyond your machine.
- One review runs at a time (the tools read the "current" diff from a module-level dict).
- The API calls follow GitHub's quickstart. The PyPI package `github-copilot-sdk` is marked
  deprecated in favor of `microsoft-copilot-sdk`; check its migration guide.
