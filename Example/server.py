"""Backend for the Copilot SDK review lab.

Wraps the Copilot SDK (microsoft-copilot-sdk, v2 API) behind one streaming endpoint so
the HTML page can run real reviews. Run:  python server.py   then open http://127.0.0.1:8000

Binds to localhost only. The agent is limited to the three tools below via
`available_tools`; the permission handler still approves whatever it is offered.
"""

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from copilot import CopilotClient, define_tool
from copilot.session import PermissionHandler
from copilot.session_events import AssistantMessageDeltaData
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
MODEL = os.environ.get("COPILOT_MODEL", "auto")
MODE = os.environ.get("COPILOT_MODE", "coding-agent")  # v2 requires a mode: coding-agent | empty
REVIEW_TIMEOUT = float(os.environ.get("REVIEW_TIMEOUT", "300"))  # send_and_wait defaults to 60s
MAX_DIFF = 60_000
TOOL_NAMES = ["list_changed_files", "scan_for_secrets", "get_added_lines"]

# One review at a time: the tools below read the "current" diff from this dict.
CURRENT: dict = {"files": {}, "emit": None}
LOCK = asyncio.Lock()


# ---------- diff helpers ----------

def parse_diff(diff: str) -> dict:
    """Return {path: {"add": n, "del": n, "lines": [(lineno, text), ...]}} for added lines."""
    files: dict = {}
    cur = None
    lineno = 0
    for line in diff.splitlines():
        m = re.match(r"^\+\+\+ b/(.+)$", line)
        if m:
            cur = files[m.group(1)] = {"add": 0, "del": 0, "lines": []}
            continue
        if line.startswith("--- ") or line.startswith("diff "):
            continue
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", line)
        if m:
            lineno = int(m.group(1))
            continue
        if cur is None:
            continue
        if line.startswith("+"):
            cur["add"] += 1
            cur["lines"].append((lineno, line[1:]))
            lineno += 1
        elif line.startswith("-"):
            cur["del"] += 1
        else:
            lineno += 1
    return files


SECRET_RULES = [
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key id"),
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}"), "GitHub personal access token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "Private key"),
    (
        re.compile(r"(api[_-]?key|secret|token|passwd|password)\s*[=:]\s*['\"][^'\"]{8,}['\"]", re.I),
        "Hard-coded credential",
    ),
]


def emit(event: dict) -> None:
    fn = CURRENT.get("emit")
    if fn:
        fn(event)


# ---------- custom tools the agent can call ----------

class ListParams(BaseModel):
    include_tests: bool = Field(default=True, description="Include test files in the listing")


class NoParams(BaseModel):
    pass


class FileParams(BaseModel):
    path: str = Field(description="Path of a changed file, as listed by list_changed_files")


@define_tool(description="List the files changed in the pull request with added/removed line counts")
async def list_changed_files(params: ListParams) -> str:
    rows = []
    for path, f in CURRENT["files"].items():
        if not params.include_tests and "test" in path.lower():
            continue
        rows.append(f"{path} (+{f['add']} -{f['del']})")
    result = "\n".join(rows) or "no files found in diff"
    emit({"type": "tool", "name": "list_changed_files", "args": {}, "result": result.replace("\n", ", ")})
    return result


@define_tool(description="Scan the added lines of the pull request for hard-coded secrets and keys")
async def scan_for_secrets(params: NoParams) -> str:
    hits = []
    for path, f in CURRENT["files"].items():
        for lineno, text in f["lines"]:
            for rule, label in SECRET_RULES:
                if rule.search(text):
                    hits.append(f"{path}:{lineno} {label}")
    result = "\n".join(hits) or "no secrets found"
    emit({"type": "tool", "name": "scan_for_secrets", "args": {}, "result": result.replace("\n", ", ")})
    return result


@define_tool(description="Return the added lines of one changed file, with new-file line numbers")
async def get_added_lines(params: FileParams) -> str:
    f = CURRENT["files"].get(params.path)
    result = "\n".join(f"{n}: {t}" for n, t in f["lines"]) if f else f"unknown file: {params.path}"
    emit({"type": "tool", "name": "get_added_lines", "args": {"path": params.path},
          "result": f"{len(f['lines']) if f else 0} lines"})
    return result


# ---------- prompt ----------

INSTRUCTIONS = """You are a careful senior code reviewer.
Inspect the pull request using the tools list_changed_files, scan_for_secrets and
get_added_lines. The diff is your only input.

Reply in Markdown with exactly these sections:
## Summary
Two sentences.
## Findings
One finding per heading, formatted as: ### [high|medium|low] Short title — `file:line`
Then 1-3 sentences on why it matters and, where useful, a short fenced code fix.
## Verdict
One line: approve / approve after fixes / request changes."""


class ReviewRequest(BaseModel):
    scenario: str = "custom"
    title: str = ""
    instructions: str = ""
    diff: str = Field(max_length=MAX_DIFF)


def sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


# ---------- app ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Listen immediately; start the Copilot runtime in the background. The first run can
    # take a while because the SDK stages its runtime, and a sign-in problem can stall it.
    app.state.client = CopilotClient(mode=MODE)
    app.state.ready = asyncio.Event()
    app.state.error = None

    async def boot() -> None:
        print("Starting Copilot runtime (the first run may download it)...", flush=True)
        try:
            await app.state.client.start()
            print("Copilot runtime ready.", flush=True)
        except Exception as exc:
            app.state.error = f"{type(exc).__name__}: {exc}"
            print(f"Copilot runtime failed to start: {app.state.error}", flush=True)
        finally:
            app.state.ready.set()

    boot_task = asyncio.create_task(boot())
    try:
        yield
    finally:
        boot_task.cancel()
        if app.state.ready.is_set() and not app.state.error:
            await app.state.client.stop()


app = FastAPI(lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/")
async def index():
    return FileResponse(ROOT / "index.html")


@app.get("/api/health")
async def health():
    if not app.state.ready.is_set():
        runtime = "starting"
    else:
        runtime = "error" if app.state.error else "ready"
    return {"ok": True, "model": MODEL, "runtime": runtime, "error": app.state.error}


@app.post("/api/review")
async def review(req: ReviewRequest):
    async def stream():
        if not app.state.ready.is_set():
            yield sse({"type": "delta", "text": ""})  # keep the connection open while waiting
        await app.state.ready.wait()
        if app.state.error:
            yield sse({"type": "error", "message": "Copilot runtime failed to start: " + app.state.error})
            return
        async with LOCK:
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue = asyncio.Queue()

            def push(event: dict) -> None:
                loop.call_soon_threadsafe(queue.put_nowait, event)

            CURRENT["files"] = parse_diff(req.diff)
            CURRENT["emit"] = push

            prompt = (
                f"{INSTRUCTIONS}\n\nScenario: {req.scenario}\nPR title: {req.title}\n"
                f"Extra instructions from the user: {req.instructions or 'none'}\n\n"
                f"Review this pull request.\n\n```diff\n{req.diff}\n```"
            )
            def on_event(event) -> None:
                if isinstance(event.data, AssistantMessageDeltaData):
                    push({"type": "delta", "text": event.data.delta_content})

            task = None
            session = None
            try:
                session = await app.state.client.create_session(
                    model=MODEL,
                    permissions={"on_request": PermissionHandler.approve_all},
                    tools={
                        "definitions": [list_changed_files, scan_for_secrets, get_added_lines],
                        "available_tools": TOOL_NAMES,  # no shell or file tools for the agent
                    },
                    events={"streaming": True, "on_event": on_event},
                )
                task = asyncio.create_task(session.send_and_wait(prompt, timeout=REVIEW_TIMEOUT))
                task.add_done_callback(
                    lambda t: push({"type": "error", "message": str(t.exception())})
                    if not t.cancelled() and t.exception()
                    else push({"type": "done"})
                )
                while True:
                    event = await queue.get()
                    yield sse(event)
                    if event["type"] in ("done", "error"):
                        break
            except Exception as exc:  # surface SDK/startup errors to the page
                yield sse({"type": "error", "message": str(exc)})
            finally:
                if task and not task.done():
                    task.cancel()
                if session:
                    await session.disconnect()
                CURRENT["emit"] = None

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
