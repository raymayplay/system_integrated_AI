"""Background missions and routines: Ray working on its own.

Mission  - a task run by its own agent in the background ("research laptops
           under 80k and make me a report"), so Ray stays free. Several can run.
Routine  - a saved schedule that starts missions: "every morning at 9 give me
           a briefing", or a watcher: "check every 30 minutes and tell me when
           the iPhone drops below 60k" (stops once it has told you).
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

ROUTINES_PATH = Path.home() / ".ray" / "routines.json"
_ids = itertools.count(1)


@dataclass
class Mission:
    id: int
    title: str
    task: str
    announce: str = "always"  # "always", or "on_notify" for watchers (speak only if the condition came true)
    status: str = "running"  # running, done, failed, cancelled
    step: str = "Starting"
    plan: List[str] = field(default_factory=list)
    done: Set[int] = field(default_factory=set)
    result: str = ""
    started: float = field(default_factory=time.time)
    finished: float = 0.0
    routine_id: Optional[str] = None
    agent: Any = None

    def progress(self) -> str:
        if self.plan:
            return f"step {min(len(self.done) + 1, len(self.plan))}/{len(self.plan)}"
        return ""


def short_title(task: str, words: int = 6) -> str:
    task = re.sub(r"^(?:please |can you |could you )", "", task.strip(), flags=re.I)
    parts = task.split()
    return " ".join(parts[:words]) + ("…" if len(parts) > words else "")


class MissionManager:
    def __init__(self, agent_factory: Callable[[], Any], on_notify: Callable[[str], None] = lambda t: None) -> None:
        self.agent_factory = agent_factory
        self.on_notify = on_notify
        self.on_change: Callable[[], None] = lambda: None
        self.missions: List[Mission] = []
        self.on_finished: Callable[[Mission], None] = lambda m: None  # used by the scheduler for watchers

    def start(self, task: str, title: str = "", announce: str = "always", routine_id: Optional[str] = None, prompt: str = "") -> Mission:
        mission = Mission(next(_ids), title or short_title(task), task, announce=announce, routine_id=routine_id)
        agent = self.agent_factory()
        mission.agent = agent

        def on_step(text: str) -> None:
            mission.step = text.rstrip("…")
            self.on_change()

        def on_plan(steps, done) -> None:
            mission.plan, mission.done = list(steps), set(done)
            self.on_change()

        agent.on_step = on_step
        agent.on_plan = on_plan
        agent.on_start = lambda: None
        self.missions.append(mission)
        self.on_change()

        instruction = prompt or (
            "You are running as a background mission: the user isn't watching, so work through the whole task on your own "
            "(make a plan with set_plan first). If the result is long or detailed, save it with write_report. "
            f"Finish with a short spoken summary.\n\nTask: {task}"
        )

        def work() -> None:
            try:
                mission.result = agent.run(instruction)
                if mission.status == "running":
                    mission.status = "done"
            except Exception as exc:
                mission.status, mission.result = "failed", f"Error: {exc}"
            mission.finished = time.time()
            self.on_change()
            if mission.status == "cancelled":
                return
            self.on_finished(mission)
            if mission.announce == "always":
                prefix = "Mission done" if mission.status == "done" else "Mission failed"
                self.on_notify(f"{prefix}: {mission.title}. {mission.result}")

        threading.Thread(target=work, daemon=True, name=f"ray-mission-{mission.id}").start()
        return mission

    def running(self) -> List[Mission]:
        return [m for m in self.missions if m.status == "running"]

    def visible(self, keep_finished_for: float = 60) -> List[Mission]:
        now = time.time()
        return [m for m in self.missions if m.status == "running" or now - m.finished < keep_finished_for]

    def cancel(self, match: str = "") -> List[Mission]:
        words = set(re.findall(r"\w+", match.lower())) - {"the", "a", "mission", "missions", "all", "task"}
        cancelled = []
        for mission in self.running():
            if not words or words & set(re.findall(r"\w+", mission.title.lower() + " " + mission.task.lower())):
                mission.status = "cancelled"
                mission.finished = time.time()
                if mission.agent is not None:
                    mission.agent.cancel()
                cancelled.append(mission)
        self.on_change()
        return cancelled

    def summary(self) -> str:
        running = self.running()
        if not running:
            return "I'm not working on anything in the background right now."
        parts = [f"{m.title} ({m.progress() or m.step})" for m in running]
        return f"I'm working on {len(running)} thing{'s' if len(running) > 1 else ''}: " + "; ".join(parts) + "."


# ----------------------------------------------------------------- routines
@dataclass
class Routine:
    id: str
    task: str
    daily_at: str = ""  # "HH:MM" (24h), or "" for interval routines
    every_minutes: float = 0.0
    weekdays_only: bool = False
    watch: bool = False  # watcher: only speaks when the condition is true, then stops
    last_run: float = 0.0
    created: float = field(default_factory=time.time)

    def describe(self) -> str:
        if self.daily_at:
            hour, minute = map(int, self.daily_at.split(":"))
            when = f"every {'weekday' if self.weekdays_only else 'day'} at {dt.time(hour, minute).strftime('%I:%M %p').lstrip('0').replace(':00 ', ' ')}"
        else:
            mins = self.every_minutes
            when = f"every {mins / 60:g} hour{'s' if mins != 60 else ''}" if mins >= 60 else f"every {mins:g} minutes"
        return f"{'Watching' if self.watch else 'Routine'} {when}: {self.task}"

    def due(self, now: dt.datetime) -> bool:
        if self.daily_at:
            if self.weekdays_only and now.weekday() >= 5:
                return False
            hour, minute = map(int, self.daily_at.split(":"))
            target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return now >= target and self.last_run < target.timestamp()
        return self.every_minutes > 0 and now.timestamp() - self.last_run >= self.every_minutes * 60


class RoutineStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or ROUTINES_PATH
        self.lock = threading.Lock()
        self.routines: List[Routine] = self._load()

    def _load(self) -> List[Routine]:
        try:
            return [Routine(**item) for item in json.loads(self.path.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps([asdict(r) for r in self.routines], indent=2), encoding="utf-8")

    def add(self, task: str, daily_at: str = "", every_minutes: float = 0, weekdays_only: bool = False, watch: bool = False) -> Routine:
        if not daily_at and every_minutes <= 0:
            every_minutes = 30 if watch else 60
        if daily_at:
            hour, _, minute = daily_at.partition(":")
            daily_at = f"{int(hour) % 24:02d}:{int(minute or 0) % 60:02d}"
        routine = Routine(
            id=f"r{int(time.time() * 1000) % 10_000_000}", task=task.strip(), daily_at=daily_at, every_minutes=float(every_minutes),
            weekdays_only=weekdays_only, watch=watch,
            # watchers check right away; schedules start from the next occurrence
            last_run=0.0 if watch else time.time(),
        )
        with self.lock:
            self.routines.append(routine)
            self.save()
        return routine

    def remove(self, match: str = "", routine_id: str = "") -> List[Routine]:
        words = set(re.findall(r"\w+", match.lower())) - {"the", "a", "my", "routine", "routines", "all", "watcher", "stop", "cancel"}
        with self.lock:
            removed = [
                r for r in self.routines
                if (routine_id and r.id == routine_id) or (not routine_id and (not words or words & set(re.findall(r"\w+", r.task.lower()))))
            ]
            self.routines = [r for r in self.routines if r not in removed]
            self.save()
        return removed

    def due(self, now: Optional[dt.datetime] = None) -> List[Routine]:
        now = now or dt.datetime.now()
        with self.lock:
            due = [r for r in self.routines if r.due(now)]
            for routine in due:
                routine.last_run = now.timestamp()
            if due:
                self.save()
        return due

    def describe(self) -> str:
        if not self.routines:
            return "You don't have any routines yet. Try: every morning at 9, give me a briefing."
        return " ".join(f"{i + 1}. {r.describe()}." for i, r in enumerate(self.routines))


class Scheduler:
    """Starts missions when routines are due. Checks every 20 seconds."""

    def __init__(self, store: RoutineStore, missions: MissionManager) -> None:
        self.store = store
        self.missions = missions
        missions.on_finished = self._finished

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="ray-scheduler").start()

    def _loop(self) -> None:
        while True:
            self.tick()
            time.sleep(20)

    def tick(self, now: Optional[dt.datetime] = None) -> List[Mission]:
        started = []
        for routine in self.store.due(now):
            if routine.watch:
                if any(m.routine_id == routine.id for m in self.missions.running()):
                    continue  # the previous check is still running
                prompt = (
                    f"This is an automatic check the user asked for: {routine.task}\n"
                    "Find out the current situation with your tools. If what the user is waiting for is true now, call "
                    "notify_user with one short sentence. If it isn't true yet, do not call notify_user; just reply 'not yet'."
                )
                started.append(self.missions.start(routine.task, f"Watching: {short_title(routine.task, 5)}", "on_notify", routine.id, prompt))
            else:
                prompt = f"Scheduled routine the user set up: {routine.task}\nDo it now, then give a short, friendly spoken summary."
                started.append(self.missions.start(routine.task, short_title(routine.task, 5), "always", routine.id, prompt))
        return started

    def _finished(self, mission: Mission) -> None:
        if mission.routine_id and mission.agent is not None and getattr(mission.agent, "notified", False):
            routine = next((r for r in self.store.routines if r.id == mission.routine_id), None)
            if routine is not None and routine.watch:
                self.store.remove(routine_id=routine.id)  # the watcher did its job


# --------------------------------------------------------------- reports
_REPORT_CSS = """
:root{--bg:#0b1020;--card:#121933;--text:#e9eeff;--muted:#9aa6d1;--accent:#38f0ff}
@media (prefers-color-scheme: light){:root{--bg:#f5f7ff;--card:#fff;--text:#141a33;--muted:#5a6488;--accent:#0b7ea8}}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.65 "Segoe UI",system-ui,sans-serif}
main{max-width:860px;margin:40px auto;padding:32px 40px;background:var(--card);border-radius:18px}
h1{font-size:2rem;margin:0 0 4px}h2{margin-top:2rem;border-bottom:1px solid #8883;padding-bottom:4px}
.meta{color:var(--muted);margin-bottom:24px}a{color:var(--accent)}code{background:#8882;padding:1px 5px;border-radius:5px}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #8884;padding:6px 10px;text-align:left}
"""


def markdown_to_html(markdown: str) -> str:
    import html as _html

    def inline(text: str) -> str:
        text = _html.escape(text)
        text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', text)
        text = re.sub(r"(?<![\"=>])(https?://[^\s<]+)", r'<a href="\1">\1</a>', text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"(?<!\*)\*(?!\s)(.+?)\*", r"<em>\1</em>", text)
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)

    out: List[str] = []
    list_tag = ""
    paragraph: List[str] = []
    table: List[List[str]] = []

    def flush() -> None:
        nonlocal list_tag, paragraph, table
        if paragraph:
            out.append(f"<p>{inline(' '.join(paragraph))}</p>")
            paragraph = []
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = ""
        if table:
            rows = [r for r in table if not all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in r)]
            html_rows = [f"<tr>{''.join(f'<{tag}>{inline(c.strip())}</{tag}>' for c in row)}</tr>"
                         for i, row in enumerate(rows) for tag in ["th" if i == 0 else "td"]]
            out.append("<table>" + "".join(html_rows) + "</table>")
            table = []

    for raw in markdown.splitlines():
        line = raw.rstrip()
        heading = re.match(r"^(#{1,4})\s+(.*)", line)
        bullet = re.match(r"^\s*[-*]\s+(.*)", line)
        numbered = re.match(r"^\s*\d+[.)]\s+(.*)", line)
        if line.startswith("|") and line.endswith("|"):
            if paragraph or list_tag:
                flush()
            table.append(line.strip("|").split("|"))
            continue
        if table:
            flush()
        if heading:
            flush()
            level = len(heading.group(1)) + 1
            out.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
        elif bullet or numbered:
            tag = "ul" if bullet else "ol"
            if paragraph:
                out.append(f"<p>{inline(' '.join(paragraph))}</p>")
                paragraph = []
            if list_tag != tag:
                if list_tag:
                    out.append(f"</{list_tag}>")
                out.append(f"<{tag}>")
                list_tag = tag
            out.append(f"<li>{inline((bullet or numbered).group(1))}</li>")
        elif not line.strip():
            flush()
        else:
            if list_tag:
                out.append(f"</{list_tag}>")
                list_tag = ""
            paragraph.append(line.strip())
    flush()
    return "\n".join(out)


def save_report(title: str, markdown: str, folder: Path) -> Path:
    import html as _html

    folder.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now()
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] or "report"
    path = folder / f"{slug}-{stamp:%Y%m%d-%H%M}.html"
    path.write_text(
        f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{_html.escape(title)}</title><style>{_REPORT_CSS}</style></head><body><main>"
        f"<h1>{_html.escape(title)}</h1><div class='meta'>Researched by Ray · {stamp:%d %B %Y, %I:%M %p}</div>"
        f"{markdown_to_html(markdown)}</main></body></html>",
        encoding="utf-8",
    )
    return path
