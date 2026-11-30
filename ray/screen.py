"""Seeing and controlling any app on the screen, not just the browser.

screen_read lists the buttons, menus, text boxes and links of the app in front
(using Windows UI Automation, the accessibility layer screen readers use) and
numbers them, the same way the browser tools number page elements. The agent
then clicks or types by number. look_at_screen sends a screenshot to a local
vision model for things UI Automation can't describe (images, games, videos).
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import sys
import time
import urllib.request
from typing import Dict, List, Optional, Tuple

IS_WINDOWS = os.name == "nt"
INTERACTIVE = {
    "ButtonControl", "SplitButtonControl", "EditControl", "HyperlinkControl", "MenuItemControl", "ListItemControl",
    "TabItemControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl", "TreeItemControl", "DataItemControl",
    "DocumentControl", "SliderControl", "SpinnerControl",
}
VISION_MODELS = ["qwen2.5vl", "qwen3-vl", "gemma3", "llama3.2-vision", "minicpm-v", "llava"]
MAX_ELEMENTS = 150


class ScreenError(RuntimeError):
    pass


class Screen:
    def __init__(self, ollama_url: Optional[str] = None, own_title: str = "Ray") -> None:
        self.ollama_url = (ollama_url or os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.own_title = own_title
        self._targets: Dict[int, Tuple[int, int, str, str]] = {}  # number -> (x, y, kind, name)
        self._window = ""

    @staticmethod
    def available() -> bool:
        if sys.platform == "darwin":
            return shutil.which("osascript") is not None
        if not IS_WINDOWS:
            return False
        try:
            import uiautomation  # noqa: F401
            return True
        except ImportError:
            return False

    # ----------------------------------------------------------------- read
    def read(self, window: str = "") -> str:
        """Bring the window to the front and list what's on it."""
        if sys.platform == "darwin":
            return self._read_mac(window)
        if not self.available():
            raise ScreenError("Screen control needs Windows and the uiautomation package (pip install uiautomation).")
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread():
            target = self._find_window(auto, window)
            if target is None:
                raise ScreenError(f"No open window matches '{window}'." if window else "No app window is open.")
            try:
                target.SetActive()
            except Exception:
                pass
            time.sleep(0.25)
            self._window = target.Name
            self._targets = {}
            elements: List[str] = []
            texts: List[str] = []
            for control, _depth in auto.WalkControl(target, maxDepth=30):
                if len(self._targets) >= MAX_ELEMENTS:
                    break
                try:
                    if control.IsOffscreen:
                        continue
                    rect = control.BoundingRectangle
                    if rect.right - rect.left < 3 or rect.bottom - rect.top < 3:
                        continue
                    kind_full = control.ControlTypeName
                    name = " ".join((control.Name or "").split())
                except Exception:
                    continue
                kind = kind_full.replace("Control", "")
                if kind_full in INTERACTIVE:
                    number = len(self._targets) + 1
                    self._targets[number] = ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2, kind, name)
                    value = ""
                    if kind_full in ("EditControl", "ComboBoxControl", "DocumentControl"):
                        try:
                            value = " ".join(control.GetValuePattern().Value.split())[:80]
                        except Exception:
                            value = ""
                    elements.append(f'[{number}] {kind} "{name[:80]}"' + (f' = "{value}"' if value else ""))
                elif kind_full == "TextControl" and name and len(texts) < 80:
                    texts.append(name[:150])
        text = " | ".join(texts) or "(no text found)"
        listing = "\n".join(elements) or "(no clickable elements found; try look_at_screen)"
        return f"WINDOW: {self._window}\n\nTEXT ON SCREEN:\n{text}\n\nELEMENTS:\n{listing}"

    def _read_mac(self, window: str) -> str:
        from .macos import INTERACTIVE_ROLES, read_screen

        try:
            title, items = read_screen(window)
        except (PermissionError, RuntimeError, ValueError) as exc:
            raise ScreenError(str(exc)) from exc
        self._window, self._targets = title, {}
        elements: List[str] = []
        texts: List[str] = []
        valued = {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField", "AXCheckBox", "AXRadioButton", "AXSlider", "AXSwitch"}
        for role, name, desc, value, x, y, w, h in items:
            if w < 3 or h < 3:
                continue
            label = " ".join(str(name or desc or "").split())
            value = " ".join(str(value or "").split())
            if role in INTERACTIVE_ROLES and len(self._targets) < MAX_ELEMENTS:
                number = len(self._targets) + 1
                kind = role[2:]
                self._targets[number] = (int(x + w / 2), int(y + h / 2), kind, label or value[:40])
                elements.append(f'[{number}] {kind} "{label[:80]}"' + (f' = "{value[:80]}"' if value and role in valued else ""))
            elif role == "AXStaticText" and (value or label) and len(texts) < 80:
                texts.append((value or label)[:150])
        text = " | ".join(texts) or "(no text found)"
        listing = "\n".join(elements) or "(no clickable elements found; try look_at_screen)"
        return f"WINDOW: {self._window}\n\nTEXT ON SCREEN:\n{text}\n\nELEMENTS:\n{listing}"

    def _find_window(self, auto, title: str):
        """The window matching `title`, or the front-most app window that isn't Ray."""
        wanted = title.lower().strip()
        for window in auto.GetRootControl().GetChildren():  # top-level windows, front-most first
            try:
                name = window.Name or ""
                if not name or window.IsOffscreen or name == self.own_title or name in ("Program Manager", "Taskbar"):
                    continue
                if window.ControlTypeName not in ("WindowControl", "PaneControl"):
                    continue
            except Exception:
                continue
            if not wanted or wanted in name.lower():
                return window
        return None

    # -------------------------------------------------------------- actions
    def _target(self, number: int) -> Tuple[int, int, str, str]:
        if int(number) not in self._targets:
            raise ScreenError(f"Element [{number}] isn't on the last screen read. Call screen_read again.")
        return self._targets[int(number)]

    def click(self, number: int, double: bool = False) -> str:
        x, y, kind, name = self._target(number)
        mouse_click(x, y, double=double)
        time.sleep(0.4)
        return f'Clicked {kind} "{name}". Call screen_read to see the result.'

    def type(self, number: int, text: str, submit: bool = False) -> str:
        x, y, kind, name = self._target(number)
        mouse_click(x, y)
        time.sleep(0.15)
        press_combo("ctrl+a")  # replace what's already in the box
        type_text(text)
        if submit:
            press_combo("enter")
        time.sleep(0.3)
        return f'Typed into {kind} "{name}".'

    def scroll(self, direction: str = "down", number: int = 0) -> str:
        if number:
            x, y, _kind, _name = self._target(number)
            move_mouse(x, y)
        scroll_wheel(-5 if direction == "down" else 5)
        time.sleep(0.3)
        return "Scrolled. Call screen_read to see what's there now."

    # --------------------------------------------------------------- vision
    def vision_model(self) -> Optional[str]:
        try:
            with urllib.request.urlopen(f"{self.ollama_url}/api/tags", timeout=4) as response:
                names = [m["name"] for m in json.loads(response.read()).get("models", [])]
        except Exception:
            return None
        preferred = os.getenv("RAY_VISION_MODEL")
        if preferred:
            return preferred
        for family in VISION_MODELS:
            for name in names:
                if name.split(":")[0] == family:
                    return name
        return None

    def look(self, question: str) -> str:
        model = self.vision_model()
        if model is None:
            return "No vision model is installed. Use screen_read instead, or tell the user to run: ollama pull qwen2.5vl:7b"
        try:
            from PIL import ImageGrab  # type: ignore
        except ImportError:
            return "Taking screenshots needs Pillow (pip install pillow)."
        image = ImageGrab.grab(all_screens=False)
        image.thumbnail((1600, 1600))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        payload = {
            "model": model,
            "prompt": question or "Describe what is on this screen: the app, the main content, and the buttons a user could click.",
            "images": [base64.b64encode(buffer.getvalue()).decode()],
            "stream": False,
            "keep_alive": "10m",
        }
        request = urllib.request.Request(f"{self.ollama_url}/api/generate", data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return json.loads(response.read()).get("response", "").strip() or "The vision model returned nothing."
        except Exception as exc:
            return f"Error: the vision model failed ({exc})."


# ------------------------------------------------------- mouse and keyboard
# Native Windows input (SendInput): instant, no console windows, works in any app.
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _UNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _UNION)]

KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C, "capslock": 0x14,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}


def parse_combo(combo: str) -> List[int]:
    """'ctrl+shift+t' -> [VK_CONTROL, VK_SHIFT, 'T'] virtual-key codes."""
    codes = []
    for part in [p for p in combo.lower().replace(" ", "").split("+") if p]:
        if part in VK:
            codes.append(VK[part])
        elif len(part) == 1 and part.isalnum():
            codes.append(ord(part.upper()))
        else:
            raise ValueError(f"Unknown key: {part}")
    return codes


def _send(inputs) -> None:
    array = (_INPUT * len(inputs))(*inputs)
    ctypes.windll.user32.SendInput(len(inputs), array, ctypes.sizeof(_INPUT))


def _key(vk: int = 0, scan: int = 0, flags: int = 0):
    return _INPUT(type=1, u=_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)))


def press_combo(combo: str) -> bool:
    if not IS_WINDOWS:
        return False
    codes = parse_combo(combo)
    _send([_key(vk) for vk in codes] + [_key(vk, flags=KEYEVENTF_KEYUP) for vk in reversed(codes)])
    return True


def type_text(text: str) -> bool:
    if not IS_WINDOWS:
        return False
    for ch in text:
        if ch == "\n":
            press_combo("enter")
            continue
        code = ord(ch)
        _send([_key(scan=code, flags=KEYEVENTF_UNICODE), _key(scan=code, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)])
    return True


def move_mouse(x: int, y: int) -> None:
    if IS_WINDOWS:
        ctypes.windll.user32.SetCursorPos(int(x), int(y))


def mouse_click(x: int, y: int, double: bool = False, right: bool = False) -> bool:
    if not IS_WINDOWS:
        return False
    move_mouse(x, y)
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    for _ in range(2 if double else 1):
        ctypes.windll.user32.mouse_event(down, 0, 0, 0, 0)
        ctypes.windll.user32.mouse_event(up, 0, 0, 0, 0)
    return True


def scroll_wheel(notches: int) -> None:
    if IS_WINDOWS:
        ctypes.windll.user32.mouse_event(0x0800, 0, 0, int(notches) * 120, 0)


if sys.platform == "darwin":  # Quartz events instead of SendInput
    from .macos import move_mouse, mouse_click, press_combo, scroll_wheel, type_text  # noqa: E402,F811
