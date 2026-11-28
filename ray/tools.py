"""Everything Ray's agents can do, shared by the local (Ollama) and Claude agents."""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Dict, List

from .browser import Browser, BrowserError
from .apps import AppInstaller
from .claude_code import CodingWorkspace
from .screen import Screen, ScreenError
from .system import IS_WINDOWS, System

PROJECTS_DIR = Path.home() / "RayProjects"
NOTES_PATH = Path.home() / ".ray" / "notes.txt"


def known_facts(limit: int = 60) -> str:
    """What the user has told Ray to remember: name, location, job details, preferences..."""
    try:
        lines = [l.strip() for l in NOTES_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return ""
    return "\n".join(f"- {l}" for l in lines[-limit:])
YES_RE = re.compile(r"\b(yes|yeah|yep|yup|sure|ok|okay|go ahead|do it|confirm|confirmed|please do|correct|right|absolutely)\b", re.I)
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

_S = {"type": "string"}
_ELEMENT = {"type": "integer", "description": "The [number] of the element from the latest page read."}


def _spec(name: str, description: str, properties: Dict[str, Any] | None = None) -> Dict[str, Any]:
    properties = properties or {}
    return {
        "name": name,
        "description": description,
        "input_schema": {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False},
    }


# Tools both agents get. The Claude agent adds Anthropic's own web search;
# the local agent adds web_search / read_webpage below.
TOOL_SPECS: List[Dict[str, Any]] = [
    _spec("quick_command", "Run one of Ray's built-in PC commands, written as the user would say it, e.g. 'open spotify', "
          "'close chrome', 'play lofi beats on youtube', 'search youtube for pasta recipes', 'volume up', 'pause', 'open downloads'.",
          {"command": _S}),
    _spec("open_settings", "Open a Windows Settings page, e.g. 'bluetooth', 'wifi', 'display', 'sound', 'windows update'. '' opens Settings home.",
          {"page": _S}),
    _spec("set_dark_mode", "Switch Windows between dark mode (true) and light mode (false).", {"dark": {"type": "boolean"}}),
    _spec("set_brightness", "Set the screen brightness from 0 to 100 (laptop screens).", {"percent": {"type": "integer"}}),
    _spec("list_windows", "List the titles of the app windows open on the PC."),
    _spec("focus_window", "Bring an open app window to the front by (part of) its title, e.g. 'Notepad', 'Visual Studio Code'.", {"title": _S}),
    _spec("type_text", "Type text into the app window that is currently in front (use focus_window first).", {"text": _S}),
    _spec("press_keys", "Press a key or shortcut in the app in front, e.g. 'enter', 'ctrl+s', 'ctrl+shift+t', 'alt+tab', 'win+d'.", {"keys": _S}),
    _spec("screen_read", "Look at an app on the screen: brings it to the front and returns its text plus numbered buttons, menus, "
          "tabs, links and text boxes. window='' means the app currently in front (not Ray). Use before screen_click / screen_type.",
          {"window": _S}),
    _spec("screen_click", "Click a numbered element from the latest screen_read. double=true for a double-click (e.g. open a file).",
          {"element": _ELEMENT, "double": {"type": "boolean"}}),
    _spec("screen_type", "Click a numbered text box from the latest screen_read, replace its text, and optionally press Enter.",
          {"element": _ELEMENT, "text": _S, "submit": {"type": "boolean"}}),
    _spec("screen_scroll", "Scroll the app in front up or down.", {"direction": {"type": "string", "enum": ["up", "down"]}}),
    _spec("look_at_screen", "Take a screenshot and ask a vision model about it, for things screen_read can't describe "
          "(pictures, videos, games, charts). Ask a specific question.", {"question": _S}),
    _spec("find_files", "Find files by name in the user's Desktop, Documents, Downloads, Pictures, Music, Videos and RayProjects.", {"name": _S}),
    _spec("read_file", "Read a text file (code, notes, csv...) and return its content.", {"path": _S}),
    _spec("write_file", f"Create or overwrite a text file (code, notes, documents). Relative paths are saved in {PROJECTS_DIR}. Returns the full path.",
          {"path": _S, "content": _S}),
    _spec("open_path", "Open a file or folder with its default app (or VS Code for code files).", {"path": _S}),
    _spec("run_powershell", "Run a PowerShell command on the user's PC and return its output. The user approves each command, so explain why in 'reason'.",
          {"command": _S, "reason": _S}),
    _spec("claude_code", "Have Claude Code build or change software. It works in the background (minutes) and the user is told "
          "when it's done. new_project=true starts a fresh folder in RayProjects; false continues the current project "
          "(follow-ups like 'add dark mode'). 'folder' can be '' to choose automatically.",
          {"task": _S, "folder": _S, "new_project": {"type": "boolean"}}),
    _spec("claude_code_status", "Check what Claude Code is doing or whether it has finished."),
    _spec("github_publish", "Put the current Claude Code project on GitHub: commits, creates the repo (or pushes to the existing one). "
          "The user is asked to confirm.", {"repo_name": _S, "private": {"type": "boolean"}, "description": _S}),
    _spec("install_app", "Download and install an app from the Windows package catalog (winget), e.g. 'Spotify', 'VLC', 'Discord', "
          "'Python', 'Visual Studio Code'. The user is asked to confirm. Runs in the background.", {"name": _S}),
    _spec("uninstall_app", "Uninstall an app. The user is asked to confirm.", {"name": _S}),
    _spec("update_apps", "Update all installed apps to their latest versions (background). The user is asked to confirm."),
    _spec("remember", "Save a fact about the user for later (name, city, email, job title, skills, preferences...). "
          "Use whenever the user tells you something worth remembering.", {"fact": _S}),
    _spec("set_reminder", "Remind the user about something after some minutes (spoken out loud).",
          {"minutes": {"type": "number"}, "text": _S}),
    _spec("start_mission", "Hand a long, multi-step job to a background agent so the user isn't kept waiting (research, comparing "
          "many options, writing a report, monitoring something once). The user is told when it's done.", {"task": _S}),
    _spec("list_missions", "See what background missions are running and how far along they are."),
    _spec("cancel_mission", "Stop background missions whose description matches (empty = all).", {"match": _S}),
    _spec("schedule_task", "Save a routine that runs by itself: daily_at='HH:MM' (24h) for a daily time, or every_minutes for a repeating "
          "check. watch=true for 'tell me when X happens' (it only speaks when X is true, then stops). Use '' / 0 for unused fields.",
          {"task": _S, "daily_at": _S, "every_minutes": {"type": "number"}, "weekdays_only": {"type": "boolean"}, "watch": {"type": "boolean"}}),
    _spec("list_routines", "List the user's saved routines and watchers."),
    _spec("cancel_routine", "Delete routines or watchers whose description matches.", {"match": _S}),
    _spec("write_report", "Save a detailed result (research, comparison, plan, summary) as a nicely formatted report and open it "
          "in the browser. Write the body in markdown: headings, bullet lists, tables, links to sources.", {"title": _S, "markdown": _S}),
    _spec("ask_user", "Ask the user a question out loud and wait for the answer. Required before purchases, bookings, submissions, "
          "sending messages, or deleting anything, and whenever you need information only the user has.", {"question": _S}),
    _spec("browser_open", "Open a URL in Ray's browser window and return the page text and its numbered interactive elements.", {"url": _S}),
    _spec("browser_read", "Read the current browser page again: text plus numbered interactive elements."),
    _spec("browser_click", "Click an element on the current page by its number.", {"element": _ELEMENT}),
    _spec("browser_type", "Type text into an input on the current page. Set submit to true to press Enter afterwards.",
          {"element": _ELEMENT, "text": _S, "submit": {"type": "boolean"}}),
    _spec("browser_select", "Choose an option in a dropdown by its visible text.", {"element": _ELEMENT, "option": _S}),
    _spec("browser_press", "Press a key in the browser, e.g. 'Enter', 'Escape', 'Tab', 'PageDown'.", {"key": _S}),
    _spec("browser_scroll", "Scroll the current page up or down.", {"direction": {"type": "string", "enum": ["up", "down"]}}),
    _spec("browser_back", "Go back to the previous page."),
]

LOCAL_WEB_SPECS: List[Dict[str, Any]] = [
    _spec("web_search", "Search the web and get the top results (title, link, snippet). Use for facts, news, prices, weather, anything current.",
          {"query": _S}),
    _spec("read_webpage", "Fetch a web page and return its readable text, to answer from a search result.", {"url": _S}),
]

STEP_LABELS = {
    "web_search": "Searching the web", "read_webpage": "Reading", "quick_command": "Running a command",
    "open_settings": "Opening Settings", "set_dark_mode": "Changing the theme", "set_brightness": "Adjusting brightness",
    "list_windows": "Checking open windows", "focus_window": "Switching to", "type_text": "Typing", "press_keys": "Pressing",
    "find_files": "Looking for", "read_file": "Reading a file", "write_file": "Writing a file", "open_path": "Opening",
    "run_powershell": "Running a command", "claude_code": "Handing off to Claude Code", "claude_code_status": "Checking on Claude Code",
    "github_publish": "Publishing to GitHub", "install_app": "Finding", "uninstall_app": "Removing",
    "update_apps": "Checking for updates", "remember": "Remembering", "set_reminder": "Setting a reminder",
    "start_mission": "Starting a background mission", "list_missions": "Checking missions", "cancel_mission": "Stopping a mission",
    "schedule_task": "Saving a routine", "list_routines": "Checking routines", "cancel_routine": "Removing a routine",
    "write_report": "Writing the report", "set_plan": "Planning", "complete_step": "Step done", "notify_user": "Telling you", "ask_user": "Waiting for you",
    "browser_open": "Opening", "browser_read": "Reading the page", "browser_click": "Clicking", "browser_type": "Typing",
    "screen_read": "Looking at", "screen_click": "Clicking", "screen_type": "Typing", "screen_scroll": "Scrolling",
    "look_at_screen": "Looking at the screen", "browser_select": "Choosing an option", "browser_press": "Pressing a key", "browser_scroll": "Scrolling", "browser_back": "Going back",
}


def step_label(name: str, args: Dict[str, Any]) -> str:
    label = STEP_LABELS.get(name, "Working")
    detail = args.get("url") or args.get("query") or args.get("title") or args.get("window") or args.get("name") or args.get("keys") or ""
    if name in ("browser_open", "read_webpage"):
        detail = re.sub(r"^https?://(www\.)?", "", str(detail)).split("/")[0]
    return f"{label} {detail}".strip() + "…"


# --------------------------------------------------------------------- web
class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def _fetch(url: str, data: bytes | None = None, timeout: float = 10) -> str:
    request = urllib.request.Request(url, data=data, headers={"User-Agent": _UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def parse_search_results(page: str, limit: int = 6) -> List[Dict[str, str]]:
    results = []
    blocks = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)', page, re.S)
    for href, title, rest in blocks:
        link = href
        target = re.search(r"uddg=([^&]+)", href)
        if target:
            link = urllib.parse.unquote(target.group(1))
        if "duckduckgo.com/y.js" in link:  # ads
            continue
        snippet = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
        clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
        results.append({"title": clean(title), "url": link, "snippet": clean(snippet.group(1)) if snippet else ""})
        if len(results) >= limit:
            break
    return results


def web_search(query: str) -> str:
    try:
        page = _fetch("https://html.duckduckgo.com/html/", data=urllib.parse.urlencode({"q": query}).encode())
    except Exception as exc:
        return f"Error: search failed ({exc}). Try browser_open with https://www.google.com/search?q=..."
    results = parse_search_results(page)
    if not results:
        return "No results. Try different words, or browser_open a Google search."
    return "\n\n".join(f"{i + 1}. {r['title']}\n{r['url']}\n{r['snippet']}" for i, r in enumerate(results))


def read_webpage(url: str, limit: int = 6000) -> str:
    if not url.startswith("http"):
        url = "https://" + url
    try:
        page = _fetch(url, timeout=12)
    except Exception as exc:
        return f"Error: could not load the page ({exc}). Try browser_open instead."
    extractor = _TextExtractor()
    extractor.feed(page)
    text = " ".join(extractor.parts)
    return text[:limit] + (" ...[truncated]" if len(text) > limit else "")


# ------------------------------------------------------------------- toolbox
class ToolBox:
    def __init__(self, system: System, quick_command: Callable[[str], str], browser: Browser, ask: Callable[[str], str],
                 screen: Screen | None = None) -> None:
        self.screen = screen or Screen()
        self.on_notify: Callable[[str], None] = lambda text: None  # set by the UI: show + speak
        self.coding = CodingWorkspace(on_notify=lambda text: self.on_notify(text))
        self.apps = AppInstaller(on_notify=lambda text: self.on_notify(text))
        self.missions = None  # MissionManager, attached by the CommandEngine
        self.routines = None  # RoutineStore
        self.system = system
        self.quick_command = quick_command
        self.browser = browser
        self.ask = ask

    def confirm(self, question: str) -> bool:
        return bool(YES_RE.search(self.ask(question)))

    def run(self, name: str, args: Dict[str, Any]) -> str:
        s = self.system
        if name == "quick_command":
            return self.quick_command(args["command"])
        if name == "web_search":
            return web_search(args["query"])
        if name == "read_webpage":
            return read_webpage(args["url"])
        if name == "open_settings":
            return "Opened Settings." if s.open_settings(args["page"]) else "Could not open Settings."
        if name == "set_dark_mode":
            return ("Dark" if args["dark"] else "Light") + " mode is on." if s.set_dark_mode(bool(args["dark"])) else "Could not change the theme."
        if name == "set_brightness":
            return f"Brightness set to {args['percent']}%." if s.set_brightness(args["percent"]) else "This screen doesn't support brightness control."
        if name == "list_windows":
            return "\n".join(s.list_windows()) or "No app windows are open."
        if name == "focus_window":
            return f"'{args['title']}' is in front." if s.focus_window(args["title"]) else f"No open window matches '{args['title']}'."
        if name == "type_text":
            return "Typed it." if s.send_keys(args["text"]) else "Could not type."
        if name == "press_keys":
            return f"Pressed {args['keys']}." if s.hotkey(args["keys"]) else f"Could not press {args['keys']}."
        if name == "find_files":
            return "\n".join(s.find_files(args["name"])) or "No files found with that name."
        if name == "read_file":
            return self._read_file(args["path"])
        if name == "write_file":
            return self._write_file(args["path"], args["content"])
        if name == "open_path":
            return self._open_path(args["path"])
        if name == "run_powershell":
            if not self.confirm(f"Can I run this command? {args['reason']}"):
                return "The user declined. Do not run it."
            return s.powershell(args["command"])
        if name == "claude_code":
            return self.start_claude_code(args["task"], args["folder"], args.get("new_project", True))
        if name == "claude_code_status":
            return self.coding.status()
        if name == "github_publish":
            return self.publish(args["repo_name"], args.get("private", True), args.get("description", ""))
        if name == "ask_user":
            return self.ask(args["question"])
        if name == "install_app":
            return self.install_app(args["name"])
        if name == "uninstall_app":
            return self.uninstall_app(args["name"])
        if name == "update_apps":
            return self.update_apps()
        if name == "remember":
            return self.remember(args["fact"])
        if name == "set_reminder":
            return self.set_reminder(float(args["minutes"]), args["text"])
        if name in ("start_mission", "list_missions", "cancel_mission", "schedule_task", "list_routines", "cancel_routine"):
            return self._autonomy(name, args)
        if name == "write_report":
            return self.write_report(args["title"], args["markdown"])
        if name.startswith("browser_"):
            return self._browser(name, args)
        if name.startswith("screen_") or name == "look_at_screen":
            return self._screen(name, args)
        return f"Error: unknown tool {name}"

    def _screen(self, name: str, args: Dict[str, Any]) -> str:
        sc = self.screen
        try:
            if name == "screen_read":
                return sc.read(args["window"])
            if name == "screen_click":
                return sc.click(args["element"], args.get("double", False))
            if name == "screen_type":
                return sc.type(args["element"], args["text"], args.get("submit", False))
            if name == "screen_scroll":
                return sc.scroll(args["direction"])
            if name == "look_at_screen":
                return sc.look(args["question"])
        except ScreenError as exc:
            return f"Error: {exc}"
        return f"Error: unknown tool {name}"

    def _browser(self, name: str, args: Dict[str, Any]) -> str:
        b = self.browser
        if not b.available():
            return "Browser control isn't installed. Tell the user to run: pip install playwright"
        try:
            if name == "browser_open":
                return b.open(args["url"])
            if name == "browser_read":
                return b.read()
            if name == "browser_click":
                return b.click(args["element"])
            if name == "browser_type":
                return b.type(args["element"], args["text"], args["submit"])
            if name == "browser_select":
                return b.select(args["element"], args["option"])
            if name == "browser_press":
                return b.press(args["key"])
            if name == "browser_scroll":
                return b.scroll(args["direction"])
            if name == "browser_back":
                return b.back()
        except BrowserError as exc:
            return f"Error: {exc}"
        return f"Error: unknown tool {name}"

    def resolve(self, path: str) -> Path:
        p = Path(os.path.expandvars(path)).expanduser()
        return p if p.is_absolute() else PROJECTS_DIR / p

    def _read_file(self, path: str) -> str:
        target = self.resolve(path)
        if not target.is_file():
            return f"Error: {target} doesn't exist."
        text = target.read_text(encoding="utf-8", errors="replace")
        return text[:12000] + ("\n...[truncated]" if len(text) > 12000 else "")

    def _write_file(self, path: str, content: str) -> str:
        target = self.resolve(path)
        inside = PROJECTS_DIR.resolve() in target.resolve().parents
        if not inside and not self.confirm(f"Can I save a file at {target}?"):
            return "The user declined. Save it inside RayProjects instead."
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Saved {target}"

    def _open_path(self, path: str) -> str:
        target = self.resolve(path)
        code = shutil.which("code")
        if code and target.suffix.lower() in {".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".cpp", ".c", ".md", ".txt", ""}:
            subprocess.Popen([code, str(target)], shell=IS_WINDOWS)
            return f"Opened {target} in VS Code."
        return f"Opened {target}." if self.system._start(str(target)) else f"Could not open {target}."

    # ------------------------------------------------------- missions & routines
    def _autonomy(self, name: str, args: Dict[str, Any]) -> str:
        if self.missions is None or self.routines is None:
            return "Background missions aren't available here."
        if name == "start_mission":
            mission = self.missions.start(args["task"])
            return f"Started background mission {mission.id}: {mission.title}. The user will be told when it's done."
        if name == "list_missions":
            return self.missions.summary()
        if name == "cancel_mission":
            stopped = self.missions.cancel(args.get("match", ""))
            return f"Stopped {len(stopped)} mission(s)." if stopped else "No running mission matches."
        if name == "schedule_task":
            routine = self.routines.add(
                args["task"], (args.get("daily_at") or "").strip(), float(args.get("every_minutes") or 0),
                bool(args.get("weekdays_only")), bool(args.get("watch")),
            )
            return f"Saved. {routine.describe()}."
        if name == "list_routines":
            return self.routines.describe()
        if name == "cancel_routine":
            removed = self.routines.remove(args.get("match", ""))
            return f"Removed {len(removed)} routine(s)." if removed else "No routine matches."
        return f"Error: unknown tool {name}"

    def write_report(self, title: str, markdown: str) -> str:
        import webbrowser

        from .missions import save_report

        path = save_report(title, markdown, PROJECTS_DIR / "reports")
        webbrowser.open(path.as_uri())
        return f"Saved the report to {path} and opened it in the browser."

    # ------------------------------------------------------------ apps & memory
    def install_app(self, name: str, confirmed: bool = False) -> str:
        if not self.apps.available():
            return "winget isn't available. Install 'App Installer' from the Microsoft Store."
        package = self.apps.find(name)
        if package is None:
            return f"I couldn't find {name} in the app catalog. Try browser_open with its official download page."
        if not confirmed and not self.confirm(f"Install {package.name}?"):
            return "The user declined."
        return self.apps.install(package)

    def uninstall_app(self, name: str, confirmed: bool = False) -> str:
        package = self.apps.installed(name) if self.apps.available() else None
        if package is None:
            return f"I couldn't find {name} among your installed apps."
        if not confirmed and not self.confirm(f"Uninstall {package.name}?"):
            return "The user declined."
        return self.apps.uninstall(package)

    def update_apps(self, confirmed: bool = False) -> str:
        if not self.apps.available():
            return "winget isn't available. Install 'App Installer' from the Microsoft Store."
        pending = self.apps.updates_available()
        if not pending:
            return "All your apps are already up to date."
        names = ", ".join(p.name for p in pending[:5]) + (f" and {len(pending) - 5} more" if len(pending) > 5 else "")
        if not confirmed and not self.confirm(f"{len(pending)} apps have updates: {names}. Update them all?"):
            return "The user declined."
        return self.apps.upgrade_all()

    def remember(self, fact: str) -> str:
        NOTES_PATH.parent.mkdir(parents=True, exist_ok=True)
        with NOTES_PATH.open("a", encoding="utf-8") as fh:
            fh.write(fact.strip() + "\n")
        return "Saved."

    def set_reminder(self, minutes: float, text: str) -> str:
        import threading

        timer = threading.Timer(max(0.0, minutes) * 60, lambda: self.on_notify(f"Reminder: {text}"))
        timer.daemon = True
        timer.start()
        when = f"{minutes:g} minute{'s' if minutes != 1 else ''}"
        return f"Okay, I'll remind you in {when}."

    def start_claude_code(self, task: str, folder: str = "", new_project: bool = True, confirmed: bool = False) -> str:
        target = self.coding.folder_for(task, folder, new_project)
        if target != self.coding.project and not confirmed and not self.confirm(
            f"Claude Code will build this on its own in RayProjects, folder {target.name}, running commands there without asking. Go ahead?"
        ):
            return "The user declined."
        return self.coding.start(task, target)

    def publish(self, repo_name: str = "", private: bool = True, description: str = "", confirmed: bool = False) -> str:
        project = self.coding.project
        if project is None:
            return "There's no project to publish yet. Ask Claude to build something first."
        kind = "private" if private else "public"
        if not confirmed and not self.confirm(f"Put {project.name} on GitHub as a {kind} repo?"):
            return "The user declined."
        return self.coding.publish(repo_name, private, description)
