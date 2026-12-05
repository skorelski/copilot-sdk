"""Release-notes agent built on the Copilot SDK (microsoft-copilot-sdk, v2 API).

Point it at any git repo and a revision range; the agent calls two custom,
read-only tools (git log, git diff --stat) and writes grouped release notes.

Usage:
    python main.py /path/to/repo v1.2.0..HEAD
"""

import asyncio
import subprocess
import sys
from pathlib import Path

from copilot import CopilotClient, define_tool
from copilot.session import PermissionHandler
from copilot.session_events import AssistantMessageDeltaData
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

    def on_event(event):
        if isinstance(event.data, AssistantMessageDeltaData):
            sys.stdout.write(event.data.delta_content)
            sys.stdout.flush()

    # v2: `mode` is required. "coding-agent" is the old default behavior.
    async with CopilotClient(mode="coding-agent") as client:
        session = await client.create_session(
            model="auto",
            # approve_all is fine for a demo; the agent is limited to our two tools below.
            permissions={"on_request": PermissionHandler.approve_all},
            tools={
                "definitions": [git_log, git_diff_stat],
                "available_tools": ["git_log", "git_diff_stat"],
            },
            events={"streaming": True, "on_event": on_event},
        )
        try:
            await session.send_and_wait(
                f"{SYSTEM_PROMPT}\n\nWrite release notes for revision range: {revision_range}",
                timeout=300,  # default is 60s
            )
            print()
        finally:
            await session.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python main.py <repo-path> <revision-range>")
    asyncio.run(main(sys.argv[1], sys.argv[2]))
