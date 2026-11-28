"""Installing, updating and removing apps with winget (Windows Package Manager).

winget comes with Windows 10/11 and installs apps from Microsoft's trusted
catalog: no hunting for download pages, no setup wizards.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Callable, List, Optional

NO_WINDOW = 0x08000000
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


def best_match(query: str, packages: List[Package]) -> Optional[Package]:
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
        if p.source == "winget":
            s += 0.3  # prefer the community catalog over the Store when both have it
        return s

    return max(packages, key=score)


class AppInstaller:
    def __init__(self, on_notify: Callable[[str], None] = lambda text: None) -> None:
        self.on_notify = on_notify
        self.running: Optional[str] = None

    @staticmethod
    def available() -> bool:
        return shutil.which("winget") is not None

    def _run(self, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["winget", *args], capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
            text=True, encoding="utf-8", errors="replace",
        )

    def search(self, query: str) -> List[Package]:
        if not self.available():
            return []
        try:
            return parse_table(self._run("search", query, *COMMON).stdout)
        except subprocess.TimeoutExpired:
            return []

    def find(self, query: str) -> Optional[Package]:
        return best_match(query, self.search(query))

    def installed(self, query: str) -> Optional[Package]:
        try:
            return best_match(query, parse_table(self._run("list", query, *COMMON).stdout))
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
                tail = " ".join(result.stdout.strip().splitlines()[-2:])[:200]
                self.on_notify(done if ok else f"{failed} {tail}")
            except subprocess.TimeoutExpired:
                self.on_notify(f"{failed} It took too long.")
            finally:
                self.running = None

        threading.Thread(target=work, daemon=True, name="ray-winget").start()
        return f"{label.capitalize()} now. If Windows asks for permission, click Yes. I'll tell you when it's done."

    def install(self, package: Package) -> str:
        args = ["install", "--id", package.id, "--exact", "--silent", "--accept-package-agreements", *COMMON]
        if package.source:
            args += ["--source", package.source]
        return self._background(f"installing {package.name}", args, f"{package.name} is installed.", f"Installing {package.name} failed.")

    def uninstall(self, package: Package) -> str:
        args = ["uninstall", "--id", package.id, "--exact", "--silent", *COMMON]
        return self._background(f"removing {package.name}", args, f"{package.name} is uninstalled.", f"Removing {package.name} failed.")

    def upgrade_all(self) -> str:
        args = ["upgrade", "--all", "--silent", "--accept-package-agreements", "--include-unknown", *COMMON]
        return self._background("updating your apps", args, "All your apps are up to date.", "Some updates failed.")

    def updates_available(self) -> List[Package]:
        try:
            return parse_table(self._run("upgrade", *COMMON).stdout)
        except subprocess.TimeoutExpired:
            return []
