# Copilot SDK review lab

An HTML page that runs code-review scenarios (PR review, security audit, test gaps,
breaking-change check, or your own diff) in two modes:

- **Simulation**: runs entirely in the browser with canned reviews. No setup.
- **Live**: the page calls a small Python backend that drives the Copilot SDK.

## Run it

```bash
pip install -r requirements.txt
python server.py            # http://127.0.0.1:8000
```

Open http://127.0.0.1:8000. If the backend is reachable the page switches to Live
automatically. You can also open `index.html` directly and type the backend URL.

Requirements: Python 3.11+, a GitHub Copilot subscription (free tier works with limited
usage), Copilot CLI authenticated (the SDK stages its runtime on first use).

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
- The backend binds to localhost. The agent is restricted to the three review tools with
  `tools={"available_tools": [...]}`, so it gets no shell or file tools. The permission handler is
  still `approve_all` (it only ever sees requests for those tools); write a stricter one before
  exposing this beyond your machine.
- Environment variables: `COPILOT_MODE` (`coding-agent` default, or `empty`) and
  `REVIEW_TIMEOUT` seconds (default 300; the SDK's own default is 60).
- One review runs at a time (the tools read the "current" diff from a module-level dict).
- Uses `microsoft-copilot-sdk` (v2 API). The old `github-copilot-sdk` package is deprecated.
  Uninstall it first: `pip uninstall github-copilot-sdk`.
