"""Ray's agent mode: Claude with tools for your PC, your browser and the web.

Handles anything the quick built-in commands can't: multi-step browser tasks
(booking, job applications, forms), web research, writing code, settings, and
handing coding tasks to Claude Code. Risky steps always ask you first.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .browser import Browser
from .system import System
from .agent_core import CORE_SPECS, AgentCore
from .tools import PROJECTS_DIR, TOOL_SPECS, ToolBox, known_facts, step_label

MODEL = os.getenv("RAY_CLAUDE_MODEL", "claude-opus-5-5")
EFFORT = os.getenv("RAY_EFFORT", "medium")
MAX_STEPS = 40

SYSTEM_PROMPT = f"""You are Ray, a voice assistant that runs on the user's {'Mac' if sys.platform == 'darwin' else 'Windows PC'} and can act on it, like Alexa combined with an AI browser agent.

How you talk:
- Your final reply is spoken aloud. Keep it to one to three short, natural sentences. No markdown, lists, URLs or emoji.
- Don't narrate every step. Act, then report the outcome.

How you act:
- Simple PC actions (open or close an app or website, play or search YouTube, pause, next, volume, mute, open a folder): use quick_command.
- Windows settings: open_settings, set_dark_mode, set_brightness.
- Questions about facts, news, prices, weather or anything current: use web_search and answer directly, like Perplexity.
- Tasks on websites (booking, shopping, job applications, filling forms, checking accounts): use the browser tools. browser_open a site, read the numbered elements, then click and type by element number. Read again after the page changes. The browser keeps the user's logins.
- Small scripts: write_file (relative paths go into {PROJECTS_DIR}), then open_path.
- Apps, websites, games and real projects: claude_code (runs in the background; new_project=false for follow-up changes). Publish with github_publish, check progress with claude_code_status.
- Controlling any app on the screen: open it, screen_read it, then screen_click / screen_type by [number]; screen_read again after each change. press_keys for shortcuts, look_at_screen for pictures or when screen_read finds nothing. Finding files: find_files, read_file.
- Installing, removing or updating apps: install_app, uninstall_app, update_apps. Reminders: set_reminder.
- When the user tells you something about themselves, save it with remember; use the saved facts instead of asking again.
- Tasks with 3 or more steps: set_plan first (shown as a live checklist), complete_step after each.
- Long jobs the user doesn't need to watch: start_mission. Schedules and "tell me when X": schedule_task. Detailed results: write_report.
- Anything else on the PC: run_powershell (the user approves each command).

Safety rules (always follow these):
- Before anything that spends money, books or reserves, submits an application or form, sends a message, email or post, deletes files, or changes accounts, call ask_user with a clear summary of exactly what will happen and wait for a yes.
- Never invent personal details (name, phone, address, resume answers, payment info). Ask the user with ask_user, or use what they already told you.
- If a site needs a login, a password, a captcha or a payment card, ask the user to do that part themselves in the browser window, then continue.
- Privacy: never upload, attach, send, post or paste the user's personal files or details (documents, photos, IDs, notes, passwords, addresses, phone numbers, emails) anywhere unless the user asked for exactly that; when in doubt, ask_user first. Never put personal data or secrets into code, commits, reports or public posts.
- If something fails twice, stop and tell the user what went wrong instead of looping."""


TOOLS: List[Dict[str, Any]] = [
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 5},
    *({**spec, "strict": True} for spec in CORE_SPECS + TOOL_SPECS),
]


def configured() -> bool:
    """True when the anthropic package is installed and credentials are set up."""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return bool(
        os.getenv("ANTHROPIC_API_KEY")
        or os.getenv("ANTHROPIC_AUTH_TOKEN")
        or (Path.home() / ".config" / "anthropic").exists()
    )


class Agent(AgentCore):
    label = "Claude agent"

    def __init__(
        self,
        system: Optional[System] = None,
        quick_command: Callable[[str], str] = lambda command: "Quick commands are unavailable.",
        browser: Optional[Browser] = None,
        client: Any = None,
        toolbox: Optional[ToolBox] = None,
    ) -> None:
        self._client = client
        self.messages: List[Dict[str, Any]] = []
        self._cancel = threading.Event()
        # Set by the UI. ask_user must block until the user answers.
        self.ask_user: Callable[[str], str] = lambda question: "(no user available to answer)"
        self.on_step: Callable[[str], None] = lambda text: None
        self.on_start: Callable[[], None] = lambda: None
        self.toolbox = toolbox or ToolBox(system or System(), quick_command, browser or Browser(), lambda q: self.ask_user(q))
        self._init_core()

    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    def cancel(self) -> None:
        self._cancel.set()

    def run(self, request: str) -> str:
        import anthropic

        self._cancel.clear()
        self._reset_task()
        self.on_start()
        if len(self.messages) > 60:  # start a fresh conversation instead of growing forever
            self.messages = []
        self.messages.append({"role": "user", "content": request})
        facts = known_facts()

        for _ in range(MAX_STEPS):
            try:
                response = self.client.beta.messages.create(
                    model=MODEL,
                    max_tokens=16000,
                    system=SYSTEM_PROMPT + (f"\n\nWhat you know about the user:\n{facts}" if facts else ""),
                    tools=TOOLS,
                    messages=self.messages,
                    output_config={"effort": EFFORT},
                    cache_control={"type": "ephemeral"},
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )
            except anthropic.AuthenticationError:
                self.messages = []
                return "My Claude API key isn't working. Please check ANTHROPIC_API_KEY."
            except anthropic.RateLimitError:
                self.messages = []
                return "I'm being rate limited by Claude right now. Try again in a minute."
            except anthropic.APIConnectionError:
                self.messages = []
                return "I can't reach Claude. Please check your internet connection."
            except anthropic.APIStatusError as exc:
                self.messages = []
                return f"Claude returned an error: {exc.status_code}."

            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                self.messages = []
                return "Sorry, I can't help with that one."
            if response.stop_reason == "pause_turn":
                continue
            tool_uses = [block for block in response.content if block.type == "tool_use"]
            if response.stop_reason != "tool_use" or not tool_uses:
                return _final_text(response.content) or "Done."

            results = []
            for block in tool_uses:
                if self._cancel.is_set():
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": "Cancelled by the user.", "is_error": True})
                    continue
                self.on_step(step_label(block.name, block.input))
                try:
                    output = self.run_tool(block.name, block.input)
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
                except Exception as exc:
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {exc}", "is_error": True})
            self.messages.append({"role": "user", "content": results})
            if self._cancel.is_set():
                return "Okay, I stopped."

        return "That was taking too many steps, so I stopped. Tell me how you'd like to continue."


def _final_text(content) -> str:
    return " ".join(block.text for block in content if getattr(block, "type", "") == "text").strip()
