"""Release-notes agent built on the GitHub Copilot SDK.

Point it at any git repo and a revision range; the agent calls two custom,
read-only tools (git log, git diff --stat) and writes grouped release notes.

Usage:
    python main.py /path/to/repo v1.2.0..HEAD
"""

import asyncio
import subprocess
import sys
from pathlib import Path

from copilot import CopilotClient
from copilot.session import PermissionHandler
from copilot.session_events import SessionEventType
from copilot.tools import define_tool
from pydantic import BaseModel, Field

REPO: Path = Path(".")


def run_git(*args: str) -> str:
    """Run a read-only git command inside REPO and return its output."""
    result = subprocess.run(
        ["git", "-C", str(REPO), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        return f"git error: {result.stderr.strip()}"
    return result.stdout[:20_000]  # keep tool output bounded


class RangeParams(BaseModel):
    revision_range: str = Field(
        description="Git revision range, e.g. 'v1.2.0..HEAD' or 'HEAD~20..HEAD'"
    )


@define_tool(description="List commits (hash, author, subject, body) in a revision range")
async def git_log(params: RangeParams) -> str:
    return run_git(
        "log", params.revision_range, "--no-merges",
        "--pretty=format:%h | %an | %s%n%b%n---",
    )


@define_tool(description="Show files changed and line counts (git diff --stat) for a revision range")
async def git_diff_stat(params: RangeParams) -> str:
    return run_git("diff", "--stat", params.revision_range)


SYSTEM_PROMPT = """You write release notes for a software project.
Use the git_log and git_diff_stat tools to inspect the requested range.
Output Markdown with sections: Highlights, Features, Fixes, Internal.
Merge related commits into one bullet, write for users not developers,
and flag anything that looks like a breaking change under a 'Breaking' heading.
Do not invent changes that are not in the commit history."""


async def main(repo: str, revision_range: str) -> None:
    global REPO
    REPO = Path(repo).resolve()

    client = CopilotClient(mode="coding-agent")
    await client.start()
    try:
        session = await client.create_session(
            # NOTE: approve_all also approves the CLI's built-in tools (shell, file
            # writes). Fine for a throwaway demo; use a stricter handler in real use.
            permissions={"on_request": PermissionHandler.approve_all},
            model="auto",
            tools={"definitions": [git_log, git_diff_stat]},
        )

        def on_event(event):
            if event.type == SessionEventType.ASSISTANT_MESSAGE_DELTA:
                sys.stdout.write(event.data.delta_content)
                sys.stdout.flush()
            elif event.type == SessionEventType.SESSION_IDLE:
                print()

        session.on(on_event)
        await session.send_and_wait(
            f"{SYSTEM_PROMPT}\n\nWrite release notes for revision range: {revision_range}"
        )
    finally:
        await client.stop()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python main.py <repo-path> <revision-range>")
    asyncio.run(main(sys.argv[1], sys.argv[2]))
