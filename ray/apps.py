"""Installing, updating and removing apps.

Windows: winget (Windows Package Manager), built into Windows 10/11.
macOS:   Homebrew (brew.sh): apps come from casks, tools from formulae.
No hunting for download pages, no setup wizards.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Callable, List, Optional

IS_MAC = sys.platform == "darwin"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
COMMON = ["--accept-source-agreements", "--disable-interactivity"]


@dataclass
class Package:
    name: str
    id: str
    version: str = ""
    source: str = ""


def parse_table(output: str) -> List[Package]:
    """Parse winget's table output (Name / Id / Version / ... / Source)."""
    lines = [line.rstrip() for line in output.replace("\r", "\n").splitlines()]
    header_index = next((i for i, line in enumerate(lines) if re.match(r"^\s*Name\s+Id\s+Version", line)), None)
    if header_index is None:
        return []
    header = lines[header_index]
    columns = [m.start() for m in re.finditer(r"\S+", header)]
    names = header.split()
    packages = []
    for line in lines[header_index + 1:]:
        if not line.strip() or set(line.strip()) <= {"-", " "}:
            continue
        cells = {}
        for n, start in enumerate(columns):
            end = columns[n + 1] if n + 1 < len(columns) else None
            cells[names[n]] = line[start:end].strip()
        if cells.get("Id"):
            packages.append(Package(cells.get("Name", ""), cells["Id"], cells.get("Version", ""), cells.get("Source", "")))
    return packages


def parse_brew_search(output: str) -> List[Package]:
    """`brew search` prints '==> Formulae' and '==> Casks' sections, one name per line."""
    packages, source = [], "formula"
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("==>"):
            source = "cask" if "cask" in line.lower() else "formula"
            continue
        for token in line.split():
            if re.fullmatch(r"[\w@.+-]+", token):
                packages.append(Package(token.replace("-", " "), token, source=source))
    return packages


def brew_path() -> Optional[str]:
    """Finds brew even when Ray was started from Finder (with a short PATH)."""
    for candidate in (shutil.which("brew"), "/opt/homebrew/bin/brew", "/usr/local/bin/brew"):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def best_match(query: str, packages: List[Package], minimum: float = 0.0) -> Optional[Package]:
    if not packages:
        return None
    q = query.lower().strip()

    def score(p: Package) -> float:
        name = p.name.lower()
        s = SequenceMatcher(None, q, name).ratio()
        if name == q:
            s += 2
        elif name.startswith(q):
            s += 1
        if p.source in ("winget", "cask"):
            s += 0.3  # prefer the community catalog over the Store, and apps (casks) over command-line tools
        return s

    best = max(packages, key=score)
    return best if score(best) >= minimum else None


class AppInstaller:
    def __init__(self, on_notify: Callable[[str], None] = lambda text: None) -> None:
        self.on_notify = on_notify
        self.running: Optional[str] = None

    @staticmethod
    def available() -> bool:
        return (brew_path() if IS_MAC else shutil.which("winget")) is not None

    @staticmethod
    def missing() -> str:
        if IS_MAC:
            return "App installs need Homebrew. Install it from brew.sh, then try again."
        return "winget isn't available. Install App Installer from the Microsoft Store."

    def _run(self, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
        tool = brew_path() if IS_MAC else "winget"
        return subprocess.run(
            [tool or "brew", *args], capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
            text=True, encoding="utf-8", errors="replace",
            env={**__import__("os").environ, "HOMEBREW_NO_AUTO_UPDATE": "1"} if IS_MAC else None,
        )

    def search(self, query: str) -> List[Package]:
        if not self.available():
            return []
        try:
            if IS_MAC:
                return parse_brew_search(self._run("search", query).stdout)
            return parse_table(self._run("search", query, *COMMON).stdout)
        except subprocess.TimeoutExpired:
            return []

    def find(self, query: str) -> Optional[Package]:
        return best_match(query, self.search(query))

    def installed(self, query: str) -> Optional[Package]:
        """Only a close name match: never uninstall the wrong app."""
        try:
            if IS_MAC:
                casks = [Package(n.replace("-", " "), n, source="cask") for n in self._run("list", "--cask", "-1").stdout.split()]
                formulae = [Package(n.replace("-", " "), n, source="formula") for n in self._run("list", "--formula", "-1").stdout.split()]
                return best_match(query, casks + formulae, minimum=0.75)
            return best_match(query, parse_table(self._run("list", query, *COMMON).stdout), minimum=0.75)
        except subprocess.TimeoutExpired:
            return None

    def _background(self, label: str, args: List[str], done: str, failed: str) -> str:
        if self.running:
            return f"I'm still busy with {self.running}. I'll be free in a moment."
        self.running = label

        def work() -> None:
            try:
                result = self._run(*args, timeout=1800)
                ok = result.returncode == 0 or "successfully installed" in result.stdout.lower()
                tail = " ".join((result.stdout + result.stderr).strip().splitlines()[-2:])[:200]
                if not ok and IS_MAC and "sudo" in (result.stdout + result.stderr):
                    tail = f"It needs your Mac password: run  brew {' '.join(args)}  in Terminal."
                self.on_notify(done if ok else f"{failed} {tail}")
            except subprocess.TimeoutExpired:
                self.on_notify(f"{failed} It took too long.")
            finally:
                self.running = None

        threading.Thread(target=work, daemon=True, name="ray-winget").start()
        ask = "" if IS_MAC else "If Windows asks for permission, click Yes."
        return f"{label.capitalize()} now. {ask + ' ' if ask else ''}I'll tell you when it's done."

    def install(self, package: Package) -> str:
        if IS_MAC:
            args = ["install", *(["--cask"] if package.source == "cask" else []), package.id]
            return self._background(f"installing {package.name}", args, f"{package.name} is installed.", f"Installing {package.name} failed.")
        args = ["install", "--id", package.id, "--exact", "--silent", "--accept-package-agreements", *COMMON]
        if package.source:
            args += ["--source", package.source]
        return self._background(f"installing {package.name}", args, f"{package.name} is installed.", f"Installing {package.name} failed.")

    def uninstall(self, package: Package) -> str:
        if IS_MAC:
            args = ["uninstall", *(["--cask"] if package.source == "cask" else []), package.id]
        else:
            args = ["uninstall", "--id", package.id, "--exact", "--silent", *COMMON]
        return self._background(f"removing {package.name}", args, f"{package.name} is uninstalled.", f"Removing {package.name} failed.")

    def upgrade_all(self) -> str:
        args = ["upgrade"] if IS_MAC else ["upgrade", "--all", "--silent", "--accept-package-agreements", "--include-unknown", *COMMON]
        return self._background("updating your apps", args, "All your apps are up to date.", "Some updates failed.")

    def updates_available(self) -> List[Package]:
        try:
            if IS_MAC:
                return [Package(n, n) for n in self._run("outdated", "--quiet").stdout.split()]
            return parse_table(self._run("upgrade", *COMMON).stdout)
        except subprocess.TimeoutExpired:
            return []
