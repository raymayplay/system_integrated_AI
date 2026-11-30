"""macOS versions of everything that touches the operating system.

Ray uses these automatically on a Mac:
- apps open with `open -a` and quit through AppleScript
- System Settings panes open with x-apple.systempreferences: links
- media/volume keys, typing, shortcuts, clicks and scrolling go through Quartz
  events (pyobjc), with AppleScript fallbacks
- screen_read reads the Accessibility tree of the front app (System Events)
- speech uses the built-in `say` voices, chimes play with `afplay`

macOS asks once for Microphone, Accessibility and Screen Recording permission
for the app Ray runs from (Terminal). See the README.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
from difflib import get_close_matches
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .system import System as _BaseSystem

IS_MAC = platform.system() == "Darwin"

# Spoken name -> macOS app name
MAC_APPS: Dict[str, str] = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome", "firefox": "Firefox", "safari": "Safari",
    "edge": "Microsoft Edge", "microsoft edge": "Microsoft Edge", "brave": "Brave Browser", "arc": "Arc",
    "notepad": "TextEdit", "textedit": "TextEdit", "notes": "Notes", "calculator": "Calculator", "paint": "Preview",
    "preview": "Preview", "file explorer": "Finder", "explorer": "Finder", "files": "Finder", "finder": "Finder",
    "task manager": "Activity Monitor", "activity monitor": "Activity Monitor", "settings": "System Settings",
    "system settings": "System Settings", "control panel": "System Settings", "terminal": "Terminal",
    "command prompt": "Terminal", "cmd": "Terminal", "powershell": "Terminal", "iterm": "iTerm",
    "vs code": "Visual Studio Code", "vscode": "Visual Studio Code", "visual studio code": "Visual Studio Code",
    "cursor": "Cursor", "xcode": "Xcode", "spotify": "Spotify", "music": "Music", "apple music": "Music",
    "discord": "Discord", "steam": "Steam", "whatsapp": "WhatsApp", "telegram": "Telegram", "slack": "Slack",
    "teams": "Microsoft Teams", "zoom": "zoom.us", "vlc": "VLC", "word": "Microsoft Word", "excel": "Microsoft Excel",
    "powerpoint": "Microsoft PowerPoint", "outlook": "Microsoft Outlook", "mail": "Mail", "calendar": "Calendar",
    "messages": "Messages", "facetime": "FaceTime", "photos": "Photos", "camera": "Photo Booth", "store": "App Store",
    "app store": "App Store", "maps": "Maps", "reminders": "Reminders", "pages": "Pages", "numbers": "Numbers",
    "keynote": "Keynote", "claude": "Claude", "chatgpt": "ChatGPT", "obsidian": "Obsidian", "notion": "Notion",
}

# "open bluetooth settings" -> System Settings pane
MAC_SETTINGS = {
    "wifi": "com.apple.wifi-settings-extension", "wi-fi": "com.apple.wifi-settings-extension",
    "network": "com.apple.Network-Settings.extension", "internet": "com.apple.Network-Settings.extension",
    "vpn": "com.apple.NetworkExtensionSettingsUI.NESettingsUIExtension",
    "bluetooth": "com.apple.BluetoothSettings", "devices": "com.apple.BluetoothSettings",
    "display": "com.apple.Displays-Settings.extension", "displays": "com.apple.Displays-Settings.extension",
    "screen": "com.apple.Displays-Settings.extension", "brightness": "com.apple.Displays-Settings.extension",
    "night light": "com.apple.Displays-Settings.extension", "night shift": "com.apple.Displays-Settings.extension",
    "sound": "com.apple.Sound-Settings.extension", "audio": "com.apple.Sound-Settings.extension",
    "volume": "com.apple.Sound-Settings.extension", "battery": "com.apple.Battery-Settings.extension",
    "power": "com.apple.Battery-Settings.extension", "sleep": "com.apple.Lock-Screen-Settings.extension",
    "notifications": "com.apple.Notifications-Settings.extension", "focus": "com.apple.Focus-Settings.extension",
    "do not disturb": "com.apple.Focus-Settings.extension", "storage": "com.apple.settings.Storage",
    "apps": "com.apple.LoginItems-Settings.extension", "startup apps": "com.apple.LoginItems-Settings.extension",
    "startup": "com.apple.LoginItems-Settings.extension", "login items": "com.apple.LoginItems-Settings.extension",
    "update": "com.apple.Software-Update-Settings.extension", "updates": "com.apple.Software-Update-Settings.extension",
    "software update": "com.apple.Software-Update-Settings.extension",
    "windows update": "com.apple.Software-Update-Settings.extension",
    "privacy": "com.apple.settings.PrivacySecurity.extension", "security": "com.apple.settings.PrivacySecurity.extension",
    "camera": "com.apple.settings.PrivacySecurity.extension", "microphone": "com.apple.settings.PrivacySecurity.extension",
    "location": "com.apple.settings.PrivacySecurity.extension",
    "accessibility": "com.apple.Accessibility-Settings.extension",
    "appearance": "com.apple.Appearance-Settings.extension", "dark mode": "com.apple.Appearance-Settings.extension",
    "theme": "com.apple.Appearance-Settings.extension", "colors": "com.apple.Appearance-Settings.extension",
    "personalization": "com.apple.Appearance-Settings.extension",
    "wallpaper": "com.apple.Wallpaper-Settings.extension", "background": "com.apple.Wallpaper-Settings.extension",
    "desktop": "com.apple.Desktop-Settings.extension", "dock": "com.apple.Desktop-Settings.extension",
    "taskbar": "com.apple.Desktop-Settings.extension", "lock screen": "com.apple.Lock-Screen-Settings.extension",
    "keyboard": "com.apple.Keyboard-Settings.extension", "mouse": "com.apple.Mouse-Settings.extension",
    "trackpad": "com.apple.Trackpad-Settings.extension", "touchpad": "com.apple.Trackpad-Settings.extension",
    "printer": "com.apple.Print-Scan-Settings.extension", "printers": "com.apple.Print-Scan-Settings.extension",
    "language": "com.apple.Localization-Settings.extension", "time": "com.apple.Date-Time-Settings.extension",
    "date": "com.apple.Date-Time-Settings.extension", "accounts": "com.apple.Users-Groups-Settings.extension",
    "users": "com.apple.Users-Groups-Settings.extension", "password": "com.apple.Touch-ID-Settings.extension",
    "touch id": "com.apple.Touch-ID-Settings.extension", "sign in": "com.apple.Touch-ID-Settings.extension",
    "about": "com.apple.SystemProfiler.AboutExtension", "general": "com.apple.systempreferences.GeneralSettings",
    "system": "com.apple.systempreferences.GeneralSettings", "sharing": "com.apple.Sharing-Settings.extension",
    "hotspot": "com.apple.Sharing-Settings.extension", "airdrop": "com.apple.AirDrop-Handoff-Settings.extension",
    "screen time": "com.apple.Screen-Time-Settings.extension", "siri": "com.apple.Siri-Settings.extension",
    "control center": "com.apple.ControlCenter-Settings.extension", "time machine": "com.apple.Time-Machine-Settings.extension",
}

MAC_FOLDERS = {"documents": "Documents", "downloads": "Downloads", "desktop": "Desktop", "pictures": "Pictures",
               "photos": "Pictures", "music": "Music", "videos": "Movies", "movies": "Movies", "applications": "Applications"}

# HID system keys (NX_KEYTYPE_*) for media and volume
_MEDIA_KEYS = {"volume_up": 0, "volume_down": 1, "mute": 7, "play_pause": 16, "next": 17, "previous": 18}


def osascript(script: str, timeout: float = 15, language: str = "AppleScript", args: Optional[List[str]] = None) -> Tuple[int, str]:
    cmd = ["osascript", "-l", language, "-e", script, *(args or [])]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return result.returncode, (result.stdout or result.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def _q(text: str) -> str:
    """Quote a string for AppleScript."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def settings_url(page: str) -> str:
    key = page.lower().strip()
    pane = MAC_SETTINGS.get(key)
    if pane is None and key:
        match = get_close_matches(key, list(MAC_SETTINGS), n=1, cutoff=0.75)
        pane = MAC_SETTINGS[match[0]] if match else None
    return f"x-apple.systempreferences:{pane}" if pane else "x-apple.systempreferences:"


def apple_silicon_gpu_gb() -> Optional[float]:
    """Apple Silicon shares RAM with the GPU; Ollama can use roughly two thirds of it."""
    if not IS_MAC or platform.machine() != "arm64":
        return None
    try:
        total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=3).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return total / 1024 ** 3 * 0.66


class MacSystem(_BaseSystem):
    APP_DIRS = [Path("/Applications"), Path("/System/Applications"), Path("/System/Applications/Utilities"),
                Path.home() / "Applications", Path("/Applications/Utilities")]

    # ----- apps ---------------------------------------------------------------
    def _start(self, target: str) -> bool:
        return subprocess.call(["open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0

    def _start_menu_apps(self) -> Dict[str, Path]:
        if self._start_menu is not None:
            return self._start_menu
        apps: Dict[str, Path] = {}
        for folder in self.APP_DIRS:
            if folder.is_dir():
                for app in folder.glob("*.app"):
                    apps.setdefault(re.sub(r"[^a-z0-9]+", "", app.stem.lower()), app)
        self._start_menu = apps
        return apps

    def app_name(self, name: str) -> str:
        name = name.lower().strip()
        if name in MAC_APPS:
            return MAC_APPS[name]
        found = self.find_app(name)
        return Path(found).stem if found else name.title()

    def open_app(self, name: str) -> bool:
        app = MAC_APPS.get(name.lower().strip())
        if app and subprocess.call(["open", "-a", app], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
            return True
        found = self.find_app(name)
        return self._start(found) if found else False

    def close_app(self, name: str) -> bool:
        app = self.app_name(name)
        code, out = osascript(f"application {_q(app)} is running")
        if out.strip() != "true":
            return False
        return osascript(f"quit app {_q(app)}")[0] == 0

    def open_folder(self, name: str) -> bool:
        folder = MAC_FOLDERS.get(name.lower().strip())
        return self._start(str(Path.home() / folder)) if folder else False

    # ----- media --------------------------------------------------------------
    def media(self, action: str, repeat: int = 1) -> bool:
        if post_media_key(action, repeat):
            return True
        volume = {
            "volume_up": "set volume output volume ((output volume of (get volume settings)) + 6)",
            "volume_down": "set volume output volume ((output volume of (get volume settings)) - 6)",
            "mute": "set volume output muted (not (output muted of (get volume settings)))",
        }
        if action in volume:
            for _ in range(repeat):
                osascript(volume[action])
            return True
        player = {"play_pause": "playpause", "next": "next track", "previous": "previous track", "stop": "pause"}.get(action)
        if player:  # no pyobjc: control Spotify or Music directly
            for app in ("Spotify", "Music"):
                if osascript(f"application {_q(app)} is running")[1] == "true":
                    return osascript(f"tell application {_q(app)} to {player}")[0] == 0
        return False

    # ----- settings -----------------------------------------------------------
    def open_settings(self, page: str = "") -> bool:
        return self._start(settings_url(page))

    def set_dark_mode(self, dark: bool) -> bool:
        script = f"tell application \"System Events\" to tell appearance preferences to set dark mode to {'true' if dark else 'false'}"
        return osascript(script)[0] == 0

    def get_brightness(self) -> Optional[int]:
        if shutil.which("brightness"):  # brew install brightness
            out = subprocess.run(["brightness", "-l"], capture_output=True, text=True).stdout
            match = re.search(r"brightness ([0-9.]+)", out)
            if match:
                return round(float(match.group(1)) * 100)
        return 50  # unknown: assume the middle, steps still work

    def set_brightness(self, percent: int) -> bool:
        percent = max(0, min(100, int(percent)))
        if shutil.which("brightness"):
            return subprocess.call(["brightness", f"{percent / 100:.2f}"]) == 0
        # Press the brightness keys: all the way down, then up to the level (16 steps).
        steps = round(percent / 100 * 16)
        script = ("tell application \"System Events\"\nrepeat 16 times\nkey code 145\nend repeat\n"
                  f"repeat {steps} times\nkey code 144\nend repeat\nend tell")
        return osascript(script)[0] == 0

    def power(self, action: str) -> bool:
        verb = {"shutdown": "shut down", "restart": "restart", "sleep": "sleep", "sign out": "log out"}.get(action)
        return bool(verb) and osascript(f"tell application \"System Events\" to {verb}")[0] == 0

    def screenshot(self) -> bool:
        path = Path.home() / "Desktop" / f"Screenshot {time.strftime('%Y-%m-%d at %H.%M.%S')}.png"
        subprocess.Popen(["screencapture", "-i", str(path)])
        return True

    def powershell(self, command: str, timeout: int = 60) -> str:
        """On a Mac, 'PowerShell' commands run in zsh."""
        try:
            result = subprocess.run(["zsh", "-lc", command], capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return "Error: the command timed out."
        output = (result.stdout + ("\n" + result.stderr if result.stderr else "")).strip()
        return output[:4000] or f"(finished with exit code {result.returncode})"

    def lock(self) -> bool:
        return subprocess.call(["pmset", "displaysleepnow"]) == 0

    # ----- windows & keyboard -----------------------------------------------
    def list_windows(self) -> List[str]:
        code, out = osascript('tell application "System Events" to get name of every process whose background only is false')
        return [name.strip() for name in out.split(",") if name.strip()] if code == 0 else []

    def focus_window(self, title: str) -> bool:
        running = self.list_windows()
        match = next((w for w in running if title.lower() in w.lower()), None) or self.app_name(title)
        return osascript(f"tell application {_q(match)} to activate")[0] == 0

    def send_keys(self, text: str) -> bool:
        return type_text(text)

    def hotkey(self, combo: str) -> bool:
        try:
            return press_combo(combo)
        except ValueError:
            return False

    def find_files(self, name: str, limit: int = 30) -> List[str]:
        found = super().find_files(name, limit)
        if found or not shutil.which("mdfind"):
            return found
        out = subprocess.run(["mdfind", "-onlyin", str(Path.home()), "-name", name], capture_output=True, text=True, timeout=10).stdout
        return [line for line in out.splitlines() if "/Library/" not in line][:limit]


# ------------------------------------------------------- keyboard & mouse
KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14,
    "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27,
    "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41,
    "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "`": 50,
    "enter": 36, "return": 36, "tab": 48, "space": 49, "backspace": 51, "delete": 117, "del": 117, "esc": 53,
    "escape": 53, "left": 123, "right": 124, "down": 125, "up": 126, "home": 115, "end": 119, "pageup": 116,
    "pagedown": 121, "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
    "f10": 109, "f11": 103, "f12": 111,
}
# Windows-style shortcuts mean the same thing on a Mac: ctrl+c -> cmd+c. Say "control" for the real Control key.
MODIFIERS = {"cmd": 0x100000, "command": 0x100000, "win": 0x100000, "windows": 0x100000, "ctrl": 0x100000,
             "control": 0x40000, "alt": 0x80000, "option": 0x80000, "opt": 0x80000, "shift": 0x20000}
_SPECIAL = {"alt+tab": "cmd+tab", "alt+f4": "cmd+q", "win+d": "cmd+f3", "ctrl+alt+delete": "cmd+alt+esc"}


def parse_mac_combo(combo: str) -> Tuple[int, int]:
    """'ctrl+shift+t' -> (keycode of T, Cmd|Shift flags)."""
    combo = _SPECIAL.get(combo.lower().replace(" ", ""), combo.lower().replace(" ", ""))
    parts = [p for p in combo.split("+") if p]
    flags = 0
    for part in parts[:-1]:
        if part not in MODIFIERS:
            raise ValueError(f"Unknown modifier: {part}")
        flags |= MODIFIERS[part]
    key = parts[-1] if parts else ""
    if key not in KEYCODES:
        raise ValueError(f"Unknown key: {key}")
    return KEYCODES[key], flags


def _quartz():
    try:
        import Quartz  # type: ignore  (pyobjc-framework-Quartz)

        return Quartz
    except ImportError:
        return None


def post_media_key(action: str, repeat: int = 1) -> bool:
    if action not in _MEDIA_KEYS:
        return False
    try:
        import AppKit  # type: ignore  (pyobjc-framework-Cocoa)
        import Quartz  # type: ignore
    except ImportError:
        return False
    key = _MEDIA_KEYS[action]
    for _ in range(repeat):
        for down in (True, False):
            event = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                14, (0, 0), 0xA00 if down else 0xB00, 0, 0, 0, 8, (key << 16) | ((0xA if down else 0xB) << 8), -1
            )
            Quartz.CGEventPost(0, event.CGEvent())
    return True


def press_combo(combo: str) -> bool:
    code, flags = parse_mac_combo(combo)
    q = _quartz()
    if q is None:
        names = {0x100000: "command down", 0x40000: "control down", 0x80000: "option down", 0x20000: "shift down"}
        using = ", ".join(v for k, v in names.items() if flags & k)
        return osascript(f"tell application \"System Events\" to key code {code}" + (f" using {{{using}}}" if using else ""))[0] == 0
    for down in (True, False):
        event = q.CGEventCreateKeyboardEvent(None, code, down)
        q.CGEventSetFlags(event, flags)
        q.CGEventPost(q.kCGHIDEventTap, event)
    return True


def type_text(text: str) -> bool:
    q = _quartz()
    if q is None:
        for n, line in enumerate(text.split("\n")):
            if n:
                press_combo("enter")
            if line and osascript(f"tell application \"System Events\" to keystroke {_q(line)}")[0] != 0:
                return False
        return True
    for n, line in enumerate(text.split("\n")):
        if n:
            press_combo("enter")
        for i in range(0, len(line), 16):  # Quartz accepts short strings per event
            chunk = line[i:i + 16]
            for down in (True, False):
                event = q.CGEventCreateKeyboardEvent(None, 0, down)
                q.CGEventKeyboardSetUnicodeString(event, len(chunk), chunk)
                q.CGEventPost(q.kCGHIDEventTap, event)
            time.sleep(0.005)
    return True


def move_mouse(x: int, y: int) -> None:
    q = _quartz()
    if q is not None:
        q.CGEventPost(q.kCGHIDEventTap, q.CGEventCreateMouseEvent(None, q.kCGEventMouseMoved, (x, y), q.kCGMouseButtonLeft))


def mouse_click(x: int, y: int, double: bool = False, right: bool = False) -> bool:
    q = _quartz()
    if q is None:
        return False
    down_type, up_type, button = (
        (q.kCGEventRightMouseDown, q.kCGEventRightMouseUp, q.kCGMouseButtonRight) if right
        else (q.kCGEventLeftMouseDown, q.kCGEventLeftMouseUp, q.kCGMouseButtonLeft)
    )
    move_mouse(x, y)
    for click in range(1, 3 if double else 2):
        for kind in (down_type, up_type):
            event = q.CGEventCreateMouseEvent(None, kind, (x, y), button)
            q.CGEventSetIntegerValueField(event, q.kCGMouseEventClickState, click)
            q.CGEventPost(q.kCGHIDEventTap, event)
    return True


def scroll_wheel(notches: int) -> None:
    q = _quartz()
    if q is not None:
        q.CGEventPost(q.kCGHIDEventTap, q.CGEventCreateScrollWheelEvent(None, q.kCGScrollEventUnitLine, 1, int(notches) * 3))
    else:
        press_combo("pagedown" if notches < 0 else "pageup")


# ------------------------------------------------------- screen reading
INTERACTIVE_ROLES = {
    "AXButton", "AXTextField", "AXTextArea", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXComboBox",
    "AXMenuItem", "AXMenuButton", "AXLink", "AXRow", "AXCell", "AXSlider", "AXIncrementor", "AXDisclosureTriangle",
    "AXSearchField", "AXTab", "AXSwitch", "AXToggle",
}
_READ_JXA = r"""
function run(argv) {
  const se = Application('System Events');
  let procs = se.processes.whose({name: argv[0]})();
  if (!procs.length) procs = se.processes.whose({displayedName: argv[0]})();
  if (!procs.length) return JSON.stringify({error: 'not running'});
  const proc = procs[0];
  proc.frontmost = true;
  delay(0.3);
  const wins = proc.windows();
  if (!wins.length) return JSON.stringify({window: proc.name(), items: []});
  const win = wins[0];
  const items = [];
  const els = win.entireContents();
  for (let i = 0; i < els.length && items.length < 400; i++) {
    const e = els[i];
    try {
      const role = e.role();
      let name = '', desc = '', val = '';
      try { name = e.name() || ''; } catch (x) {}
      try { desc = e.description() || ''; } catch (x) {}
      try { const v = e.value(); if (typeof v === 'string' || typeof v === 'number') val = String(v); } catch (x) {}
      const p = e.position(), s = e.size();
      items.push([role, name, desc, val, p[0], p[1], s[0], s[1]]);
    } catch (x) {}
  }
  let title = '';
  try { title = win.name() || proc.name(); } catch (x) { title = proc.name(); }
  return JSON.stringify({window: title, items: items});
}
"""


class FrontmostTracker:
    """Remembers the last app in front that isn't Ray, so 'screen_read' knows which app you mean."""

    IGNORE = {"python", "python3", "ray", "python3.12", "python3.11"}

    def __init__(self) -> None:
        self.last: Optional[str] = None
        self._started = False

    def current(self) -> Optional[str]:
        try:
            import AppKit  # type: ignore

            app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
            return str(app.localizedName()) if app else None
        except ImportError:
            code, out = osascript('tell application "System Events" to get name of first process whose frontmost is true', timeout=3)
            return out if code == 0 else None

    def start(self) -> None:
        if self._started or not IS_MAC:
            return
        self._started = True

        def loop() -> None:
            while True:
                name = self.current()
                if name and name.lower() not in self.IGNORE:
                    self.last = name
                time.sleep(1)

        threading.Thread(target=loop, daemon=True, name="ray-frontmost").start()


TRACKER = FrontmostTracker()


def read_screen(window: str = "") -> Tuple[str, List[Tuple[str, str, str, str, int, int, int, int]]]:
    """Returns (window title, raw elements) of the named app, or the last app you used."""
    TRACKER.start()
    app = window.strip()
    if app:
        running = MacSystem().list_windows()
        app = next((r for r in running if app.lower() in r.lower()), None) or MAC_APPS.get(app.lower(), app)
    else:
        app = TRACKER.last or TRACKER.current() or "Finder"
    code, out = osascript(_READ_JXA, timeout=30, language="JavaScript", args=[app])
    if code != 0:
        if "assistive" in out.lower() or "not allowed" in out.lower() or "-1719" in out or "-25211" in out:
            raise PermissionError("Ray needs Accessibility permission: System Settings > Privacy & Security > Accessibility, turn on Terminal.")
        raise RuntimeError(out[:200] or "Could not read the screen.")
    data = json.loads(out or "{}")
    if data.get("error"):
        raise RuntimeError(f"{app} isn't open.")
    return data.get("window", app), [tuple(item) for item in data.get("items", [])]


# ------------------------------------------------------- sound & speech
def play_wav(wav_bytes: bytes) -> None:
    if not shutil.which("afplay"):
        return
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fh:
        fh.write(wav_bytes)
        path = fh.name
    try:
        subprocess.run(["afplay", path], timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def say_voice() -> Optional[str]:
    """RAY_VOICE if installed, else Samantha, else the system default."""
    wanted = os.getenv("RAY_VOICE", "Samantha")
    try:
        voices = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in voices.splitlines():
        if line.lower().startswith(wanted.lower()):
            return line.split("  ")[0].strip()
    return None
