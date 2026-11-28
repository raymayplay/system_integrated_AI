"""Hands-free coding: Claude Code builds in the background, Ray publishes to GitHub.

"Tell Claude to make a to-do app"   -> starts Claude Code in ~/RayProjects/to-do-app
"Tell Claude to add dark mode"      -> continues the same project and conversation
"Push it to GitHub"                 -> git commit + `gh repo create --push` (or `git push`)

Claude Code runs headless (`claude -p`) so it never stops to ask; Ray follows its
progress from the JSON event stream and announces when it's done.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional

IS_WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
PROJECTS_DIR = Path.home() / "RayProjects"


def slug(text: str, limit: int = 40) -> str:
    text = re.sub(r"\bto[- ]do\b", "todo", text.lower())
    words = re.sub(r"[^a-z0-9 ]+", " ", text).split()
    stop = {"a", "an", "the", "me", "make", "build", "create", "write", "please", "for", "with", "that", "and", "to", "of", "simple", "new"}
    kept = [w for w in words if w not in stop][:4] or words[:4] or ["project"]
    return "-".join(kept)[:limit].strip("-") or "project"


def _describe_tool(name: str, data: dict) -> str:
    path = data.get("file_path") or data.get("path") or ""
    target = Path(path).name if path else ""
    if name in ("Write", "Edit", "MultiEdit"):
        return f"{'Writing' if name == 'Write' else 'Editing'} {target}"
    if name == "Bash":
        command = str(data.get("command", "")).split("\n")[0]
        return f"Running {command[:50]}"
    if name in ("Read", "Glob", "Grep"):
        return "Reading the code"
    if name in ("WebSearch", "WebFetch"):
        return "Looking things up"
    return f"Using {name}"


class ClaudeCodeJob:
    """One Claude Code run in a project folder."""

    def __init__(self, folder: Path, task: str, resume: bool, on_progress: Callable[[str], None],
                 on_done: Callable[["ClaudeCodeJob"], None]) -> None:
        self.folder = folder
        self.task = task
        self.resume = resume
        self.on_progress = on_progress
        self.on_done = on_done
        self.progress = "Starting"
        self.result = ""
        self.success = False
        self.finished = False
        self.started = time.time()
        self.files: List[str] = []
        self._process: Optional[subprocess.Popen] = None

    def command(self) -> List[str]:
        exe = shutil.which("claude") or "claude"
        cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions"]
        if self.resume:
            cmd.append("--continue")  # same conversation: "now add dark mode" knows what "it" is
        return cmd

    def start(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        log = self.folder / ".ray-claude.log"
        self._process = subprocess.Popen(
            self.command(), cwd=self.folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
        )
        assert self._process.stdin is not None
        self._process.stdin.write(self.task)  # the prompt goes in on stdin: no quoting problems
        self._process.stdin.close()
        threading.Thread(target=self._follow, args=(log,), daemon=True, name="ray-claude-code").start()

    def _follow(self, log_path: Path) -> None:
        assert self._process is not None and self._process.stdout is not None
        with log_path.open("a", encoding="utf-8") as log:
            for line in self._process.stdout:
                log.write(line)
                self._handle(line)
        self._process.wait()
        if not self.result:
            self.result = "Claude Code stopped without a summary. Check .ray-claude.log in the project folder."
        self.success = self.success and self._process.returncode == 0
        self.finished = True
        self.on_done(self)

    def _handle(self, line: str) -> None:
        try:
            event = json.loads(line)
        except ValueError:
            return
        kind = event.get("type")
        if kind == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    data = block.get("input", {}) or {}
                    if block.get("name") == "Write" and data.get("file_path"):
                        self.files.append(Path(data["file_path"]).name)
                    self.progress = _describe_tool(block.get("name", ""), data)
                    self.on_progress(self.progress)
        elif kind == "result":
            self.result = str(event.get("result") or "").strip()
            self.success = not event.get("is_error", False) and event.get("subtype") == "success"

    def stop(self) -> None:
        if self._process and self._process.poll() is None:
            self._process.terminate()

    def status(self) -> str:
        minutes = (time.time() - self.started) / 60
        if not self.finished:
            return f"Claude Code is still working on {self.folder.name} ({minutes:.0f} min so far). Right now: {self.progress}."
        state = "finished" if self.success else "stopped with a problem"
        return f"Claude Code {state} on {self.folder.name}. {self.result[:600]}"


class CodingWorkspace:
    """Remembers the current project, so follow-ups ("add dark mode", "push it") apply to it."""

    def __init__(self, on_notify: Callable[[str], None] = lambda text: None,
                 on_progress: Callable[[str], None] = lambda text: None) -> None:
        self.on_notify = on_notify
        self.on_progress = on_progress
        self.project: Optional[Path] = None
        self.job: Optional[ClaudeCodeJob] = None

    @staticmethod
    def claude_installed() -> bool:
        return shutil.which("claude") is not None

    @staticmethod
    def gh_installed() -> bool:
        return shutil.which("gh") is not None

    def busy(self) -> bool:
        return self.job is not None and not self.job.finished

    def folder_for(self, task: str, folder: str = "", new_project: bool = True) -> Path:
        if folder:
            path = Path(os.path.expandvars(folder)).expanduser()
            return path if path.is_absolute() else PROJECTS_DIR / path
        if not new_project and self.project is not None:
            return self.project
        base = PROJECTS_DIR / slug(task)
        path, n = base, 2
        while path.exists() and any(path.iterdir()):
            path, n = base.with_name(f"{base.name}-{n}"), n + 1
        return path

    def start(self, task: str, folder: Path) -> str:
        if not self.claude_installed():
            return "Claude Code isn't installed. Install it from claude.com/claude-code, then run claude once to sign in."
        if self.busy():
            return f"Claude Code is still busy with {self.job.folder.name}. Ask me for its status, or wait until it's done."
        resume = self.project is not None and folder == self.project and (folder / ".ray-claude.log").exists()
        self.project = folder
        self.job = ClaudeCodeJob(folder, task, resume, self.on_progress, self._finished)
        self.job.start()
        self._open_editor(folder)
        verb = "continuing" if resume else "building it"
        return f"Claude Code is {verb} in {folder.name}. I'll tell you when it's done."

    def _open_editor(self, folder: Path) -> None:
        code = shutil.which("code")
        if code and os.getenv("RAY_OPEN_EDITOR", "1") != "0":
            subprocess.Popen([code, str(folder)], shell=IS_WINDOWS, creationflags=NO_WINDOW)

    def _finished(self, job: ClaudeCodeJob) -> None:
        summary = _first_sentences(job.result, 2)
        if job.success:
            self.on_notify(f"Claude Code finished {job.folder.name}. {summary} Say push it to GitHub when you're ready.")
        else:
            self.on_notify(f"Claude Code ran into a problem on {job.folder.name}. {summary}")

    def status(self) -> str:
        if self.job is None:
            return "Claude Code hasn't been asked to do anything yet."
        return self.job.status()

    # ---------------------------------------------------------------- GitHub
    def publish(self, repo_name: str = "", private: bool = True, description: str = "") -> str:
        folder = self.project
        if folder is None or not folder.exists():
            return "There's no project to publish yet. Ask Claude to build something first."
        if self.busy():
            return "Claude Code is still working. I'll publish once it's finished."
        if not shutil.which("git"):
            return "Git isn't installed. Install it from git-scm.com."
        if not self.gh_installed():
            return "The GitHub CLI isn't installed. Run: winget install GitHub.cli, then gh auth login."
        run = lambda *args: subprocess.run(args, cwd=folder, capture_output=True, text=True, creationflags=NO_WINDOW)
        auth = run("gh", "auth", "status")
        if auth.returncode != 0:
            return "You're not signed in to GitHub yet. Open a terminal and run: gh auth login."
        if not (folder / ".git").exists():
            run("git", "init", "-b", "main")
        from . import tools
        from .privacy import check_before_publish

        problems = check_before_publish(folder, tools.NOTES_PATH)  # also adds a protective .gitignore
        if problems:
            listed = "; ".join(problems[:5]) + (f"; and {len(problems) - 5} more" if len(problems) > 5 else "")
            return (f"I didn't publish, to protect your privacy: {listed}. Remove that data or add those files to "
                    ".gitignore, then say push it again.")
        run("git", "add", "-A")
        if run("git", "diff", "--cached", "--quiet").returncode != 0:
            commit = run("git", "commit", "-m", "Update from Ray" if (folder / ".git" / "refs" / "heads" / "main").exists() else "Initial commit")
            if commit.returncode != 0:
                return f"Git commit failed: {(commit.stderr or commit.stdout).strip()[:300]}"
        has_remote = run("git", "remote", "get-url", "origin").returncode == 0
        if has_remote:
            push = run("git", "push", "-u", "origin", "HEAD")
            return "Pushed the latest changes to GitHub." if push.returncode == 0 else f"Push failed: {push.stderr.strip()[:300]}"
        name = slug(repo_name or folder.name, limit=60) if repo_name else folder.name
        args = ["gh", "repo", "create", name, "--private" if private else "--public", "--source", ".", "--remote", "origin", "--push"]
        if description:
            args += ["--description", description]
        created = run(*args)
        if created.returncode != 0:
            return f"Creating the repo failed: {(created.stderr or created.stdout).strip()[:300]}"
        url = (created.stdout.strip().splitlines() or [""])[0]
        if url.startswith("http"):
            import webbrowser

            webbrowser.open(url)
        return f"Created the {'private' if private else 'public'} repo {name} on GitHub and pushed the code."


def _first_sentences(text: str, count: int) -> str:
    text = re.sub(r"[*_`#>]+", "", text or "").replace("\n", " ")
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(parts[:count])[:300]
