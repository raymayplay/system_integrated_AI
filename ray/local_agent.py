"""Ray's local agent: an Ollama model on your own GPU that controls your PC and browser.

No API key, no cost, nothing leaves your PC except the web pages it visits.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from .browser import Browser
from .system import System
from .agent_core import CORE_SPECS, AgentCore
from .tools import LOCAL_WEB_SPECS, PROJECTS_DIR, TOOL_SPECS, ToolBox, known_facts, step_label

MAX_STEPS = 25
KEEP_ALIVE = os.getenv("RAY_KEEP_ALIVE", "60m")  # keep the model loaded on the GPU between commands
CONTEXT_BY_TIER = {16: 32768, 8: 16384, 0: 8192}  # bigger working memory when the GPU can hold it

# Best models for tool use, in order, for how much GPU memory you have.
# A model that fits fully in VRAM answers several times faster than one spilling into RAM.
PREFERRED = {
    16: ["gpt-oss:20b", "qwen3:14b", "qwen3:30b", "mistral-small3.2", "qwen2.5:14b", "qwen3:8b", "llama3.1:8b", "qwen2.5:7b", "qwen3:4b", "qwen2.5:3b", "llama3.2"],
    8: ["qwen3:8b", "qwen3:30b", "gpt-oss:20b", "llama3.1:8b", "qwen2.5:7b", "qwen3:14b", "qwen3:4b", "qwen2.5:3b", "llama3.2"],
    0: ["qwen3:4b", "qwen3:8b", "qwen2.5:3b", "llama3.2", "qwen2.5:7b"],
}
RECOMMENDED = {16: "qwen3:14b", 8: "qwen3:8b", 0: "qwen3:4b"}

OS_LABEL = "Mac" if sys.platform == "darwin" else "Windows PC"
OS_NOTE = ("\nThis is a Mac: apps live in /Applications, settings are in System Settings, run_powershell runs zsh, "
           "and shortcuts use cmd (press_keys maps ctrl to cmd)." if sys.platform == "darwin" else "")

SYSTEM_PROMPT = f"""You are Ray, a capable assistant that works on the user's {OS_LABEL} for them. You get things done by calling tools, one step at a time, like a careful human assistant sitting at the computer.

How to work:
1. Understand the goal. For tasks with 3 or more steps, call set_plan first (the user sees it as a live checklist), and complete_step after each step.
2. Act with tools. Never claim you did something you didn't do with a tool.
3. After each action, check the result (read the page or screen again) before the next step.
4. When the goal is done, give the final answer.

Which tool for what:
- Simple actions (open or close apps and websites, play YouTube, volume, pause, folders): quick_command.
- Installing, removing or updating apps: install_app, uninstall_app, update_apps.
- Facts, news, prices, weather, anything current: web_search, then read_webpage on the best result if the snippets aren't enough. Answer from what you read, not from memory.
- Tasks on websites (booking, shopping, job applications, forms, accounts): browser_open, then browser_click / browser_type by element [number]. The browser keeps the user's logins.
- Any app on the screen (Settings, File Explorer, Spotify, WhatsApp, Word...): open it, screen_read, then screen_click / screen_type by [number]; screen_read again after each change. press_keys for shortcuts. look_at_screen only for pictures or when screen_read finds nothing.
- Small scripts: write_file (relative paths go in {PROJECTS_DIR}), then open_path.
- Apps, websites, games and real projects: claude_code (works in the background; new_project=false for follow-up changes). Put it on GitHub with github_publish.
- When the user tells you something about themselves (name, city, email, skills, preferences), save it with remember.
- Reminders: set_reminder.
- Long jobs the user doesn't need to watch (deep research, comparing many options, reports): start_mission, then tell the user you're on it in the background.
- Things that should happen on a schedule ("every morning...", "every hour check...") or "tell me when X happens": schedule_task (watch=true for "tell me when").
- Detailed results (research, comparisons, plans): write_report with markdown and sources, then give a one-sentence summary.

Rules:
- Your final answer is spoken aloud: one or two short, natural sentences. No markdown, lists, links or emoji.
- Before paying, booking, submitting, sending a message or deleting anything: ask_user and wait for yes.
- Use the facts below instead of asking again. Never invent personal details; ask with ask_user if they're missing, then remember the answer.
- If a site needs a password, captcha or card details, ask the user to do it in the browser window, then continue.
- Privacy: never upload, attach, send, post or paste the user's personal files or details (documents, photos, IDs, notes, passwords, addresses, phone numbers, emails) anywhere unless the user asked for exactly that; when in doubt, ask_user first. Never put personal data or secrets into code, commits, reports or public posts.
- If something fails twice, try a different approach once (another site, the browser instead of search, screen_read instead of guessing); if that fails too, stop and explain."""
SYSTEM_PROMPT += OS_NOTE

THINKING_FAMILIES = {"qwen3": False, "deepseek-r1": False, "gpt-oss": "low", "magistral": False}


def gpu_memory_gb() -> Optional[float]:
    """Total memory of the biggest NVIDIA GPU (or usable shared memory on Apple Silicon), or None."""
    if sys.platform == "darwin":
        from .macos import apple_silicon_gpu_gb

        return apple_silicon_gpu_gb()
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        return max(float(v) for v in out.split()) / 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _tier(vram: Optional[float]) -> int:
    if vram is None:
        return 0
    return 16 if vram >= 15 else 8 if vram >= 7 else 0


def _matches(installed: str, wanted: str) -> bool:
    name, _, tag = installed.partition(":")
    w_name, _, w_tag = wanted.partition(":")
    return name == w_name and (not w_tag or tag.startswith(w_tag))


def pick_best_model(installed: List[str], vram: Optional[float]) -> Optional[str]:
    for wanted in PREFERRED[_tier(vram)]:
        for name in installed:
            if _matches(name, wanted):
                return name
    return installed[0] if installed else None


def recommended_model(vram: Optional[float]) -> str:
    return RECOMMENDED[_tier(vram)]


def _to_ollama(spec: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "function", "function": {"name": spec["name"], "description": spec["description"], "parameters": spec["input_schema"]}}


OLLAMA_TOOLS = [_to_ollama(s) for s in CORE_SPECS + TOOL_SPECS + LOCAL_WEB_SPECS]
TOOL_NAMES = {t["function"]["name"] for t in OLLAMA_TOOLS}


class OllamaError(RuntimeError):
    pass


class LocalAgent(AgentCore):
    def __init__(
        self,
        system: Optional[System] = None,
        quick_command: Callable[[str], str] = lambda command: "Quick commands are unavailable.",
        browser: Optional[Browser] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        toolbox: Optional[ToolBox] = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.model = model or os.getenv("OLLAMA_MODEL") or None
        self.vram = gpu_memory_gb()
        self.num_ctx = int(os.getenv("RAY_CONTEXT", "0")) or CONTEXT_BY_TIER[_tier(self.vram)]
        self._think = False
        self.messages: List[Dict[str, Any]] = []
        self._cancel = threading.Event()
        self._tools_supported = True
        self.ask_user: Callable[[str], str] = lambda question: "(no user available to answer)"
        self.on_step: Callable[[str], None] = lambda text: None
        self.on_start: Callable[[], None] = lambda: None
        self.toolbox = toolbox or ToolBox(system or System(), quick_command, browser or Browser(), lambda q: self.ask_user(q))
        self._init_core()

    label = "Local AI"

    # ------------------------------------------------------------------ models
    def list_models(self) -> List[str]:
        data = self._request("/api/tags", None, timeout=4)
        return [m["name"] for m in data.get("models", []) if isinstance(m, dict) and isinstance(m.get("name"), str)]

    def choose_model(self) -> Optional[str]:
        """Use OLLAMA_MODEL if set, otherwise the best installed model for this GPU."""
        installed = self.list_models()
        if self.model and any(self.model == m or _matches(m, self.model) for m in installed):
            return self.model
        self.model = pick_best_model(installed, self.vram)
        return self.model

    def set_model(self, name: str) -> None:
        self.model = name
        self._tools_supported = True
        self.messages = []
        self.warm_up()

    def warm_up(self) -> None:
        """Load the model onto the GPU now, so the first command is fast."""
        if not self.model:
            return
        model = self.model

        def load() -> None:
            try:
                self._request("/api/generate", {"model": model, "keep_alive": KEEP_ALIVE}, timeout=180)
            except Exception:
                pass

        threading.Thread(target=load, daemon=True).start()

    # -------------------------------------------------------------------- loop
    def cancel(self) -> None:
        self._cancel.set()

    def run(self, request: str) -> str:
        self._cancel.clear()
        self.on_start()
        try:
            if not self.model and not self.choose_model():
                return "No local AI model is installed. Run: ollama pull " + recommended_model(self.vram)
        except OllamaError:
            return "I can't reach Ollama. Please start Ollama and try again."
        if len(self.messages) > 40:
            self.messages = []
        self._reset_task()
        self._think = _is_complex(request)  # think before acting on bigger tasks, answer instantly on small ones
        now = datetime.datetime.now().strftime("%A %d %B %Y, %I:%M %p")
        self.messages.append({"role": "user", "content": f"[{now}] {request}"})

        for _ in range(MAX_STEPS):
            try:
                message = self._chat()
            except OllamaError as exc:
                self.messages = []
                return str(exc)

            calls = message.get("tool_calls") or _calls_from_text(message.get("content", ""))
            self.messages.append({"role": "assistant", "content": message.get("content", ""), **({"tool_calls": calls} if calls else {})})
            if not calls:
                return _clean(message.get("content", "")) or "Done."

            for call in calls:
                function = call.get("function", {})
                name = function.get("name", "")
                args = function.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                if self._cancel.is_set():
                    output = "Cancelled by the user."
                else:
                    self.on_step(step_label(name, args))
                    try:
                        output = self.run_tool(name, args)
                    except KeyError as exc:
                        output = f"Error: missing argument {exc} for {name}."
                    except Exception as exc:
                        output = f"Error: {exc}"
                self.messages.append({"role": "tool", "tool_name": name, "content": output})
            self._trim_old_pages()
            if self._cancel.is_set():
                return "Okay, I stopped."
        return "That was taking too many steps, so I stopped. Tell me how to continue."

    def system_prompt(self) -> str:
        facts = known_facts()
        return SYSTEM_PROMPT + (f"\n\nWhat you know about the user:\n{facts}" if facts else "")

    def _trim_old_pages(self) -> None:
        """Keep only the two newest page reads in full: faster replies, and the context stays small."""
        tool_messages = [m for m in self.messages if m["role"] == "tool" and len(m["content"]) > 800]
        for message in tool_messages[:-2]:
            message["content"] = message["content"][:400] + " ...[older page content removed]"

    def _chat(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": self.system_prompt()}, *self.messages],
            "stream": False,
            "keep_alive": KEEP_ALIVE,
            "options": {"temperature": 0.2, "num_ctx": self.num_ctx},
        }
        if self._tools_supported:
            payload["tools"] = OLLAMA_TOOLS
        family = (self.model or "").split(":")[0]
        if family in THINKING_FAMILIES:
            think = {"1": True, "0": False}.get(os.getenv("RAY_THINK", "auto"), self._think)
            if family == "gpt-oss":
                payload["think"] = "medium" if think else "low"
            else:
                payload["think"] = bool(think)
        try:
            data = self._request("/api/chat", payload, timeout=300)
        except OllamaError as exc:
            text = str(exc).lower()
            if "does not support tools" in text and self._tools_supported:
                self._tools_supported = False  # chat-only model: answer without tools
                return self._chat()
            if "think" in text and "think" in payload:
                THINKING_FAMILIES.pop(family, None)
                return self._chat()
            raise
        return data.get("message", {})

    def _request(self, path: str, payload: Optional[Dict[str, Any]], timeout: float) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            self.base_url + path, data=data, headers={"Content-Type": "application/json"}, method="POST" if data else "GET"
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code == 404 and "not found" in detail:
                raise OllamaError(f"The model {self.model} isn't installed. Run: ollama pull {self.model}") from exc
            raise OllamaError(f"Ollama error: {detail[:200]}") from exc
        except (OSError, ValueError) as exc:
            raise OllamaError("I can't reach Ollama. Please start Ollama and try again.") from exc


COMPLEX_RE = re.compile(
    r"\b(book|reserve|buy|order|apply|application|fill|form|compare|research|best|cheapest|plan|find|search|and then|"
    r"after that|summari[sz]e|write|create|build|figure out|why|how do|fix|organi[sz]e|clean up|schedule|email|message)\b",
    re.I,
)


def _is_complex(request: str) -> bool:
    return len(request.split()) > 14 or bool(COMPLEX_RE.search(request))


def _clean(text: str) -> str:
    text = re.sub(r"(?s)<think>.*?</think>", "", text)
    text = re.sub(r"[*_`#]+", "", text)
    return text.strip()


def _calls_from_text(text: str) -> List[Dict[str, Any]]:
    """Some small models write the tool call as JSON text instead of using the tool API."""
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return []
    if isinstance(data, dict) and data.get("name") in TOOL_NAMES:
        return [{"function": {"name": data["name"], "arguments": data.get("arguments") or data.get("parameters") or {}}}]
    return []
