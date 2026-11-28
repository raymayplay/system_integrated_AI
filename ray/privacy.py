"""Keeps secrets and personal data out of anything Ray publishes.

Before a project goes to GitHub, Ray:
1. adds a .gitignore block for files that should never be shared (.env, keys,
   credentials, Ray's own logs and notes), and
2. scans every file that would be committed for API keys, private keys, and the
   user's own email addresses and phone numbers (taken from Ray's notes).
If anything is found, publishing stops and the user is told which files.
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path
from typing import Iterable, List, Optional

GITIGNORE_MARKER = "# --- added by Ray: never publish these ---"
NEVER_PUBLISH = [
    ".env", ".env.*", "*.env", "*.pem", "*.key", "*.p12", "*.pfx", "*.kdbx", "id_rsa*", "id_ed25519*",
    "credentials*.json", "client_secret*.json", "token*.json", "*service-account*.json", "secrets.*",
    ".ray-claude.log", ".ray-task.txt", "notes.txt", "routines.json", "*.log",
    "node_modules/", ".venv/", "venv/", "__pycache__/", ".DS_Store", "Thumbs.db",
]
SECRET_PATTERNS = {
    "an Anthropic API key": r"sk-ant-[A-Za-z0-9_\-]{20,}",
    "an OpenAI-style API key": r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}",
    "a GitHub token": r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}",
    "an AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "a Google API key": r"\bAIza[0-9A-Za-z_\-]{35}\b",
    "a Slack token": r"\bxox[baprs]-[A-Za-z0-9\-]{10,}",
    "a private key": r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY",
}
TEXT_SUFFIXES = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".html", ".css", ".md", ".txt", ".yml", ".yaml", ".toml", ".ini",
    ".cfg", ".env", ".sh", ".ps1", ".cmd", ".bat", ".java", ".kt", ".go", ".rs", ".rb", ".php", ".cs", ".cpp", ".c",
    ".h", ".swift", ".sql", ".xml", ".csv", ".vue", ".svelte", "",
}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s-]{8,14}\d)(?!\d)")


def personal_identifiers(notes_text: str) -> List[str]:
    """The user's own emails and phone numbers, from what they told Ray to remember."""
    found = set(EMAIL_RE.findall(notes_text))
    for phone in PHONE_RE.findall(notes_text):
        digits = re.sub(r"\D", "", phone)
        if 10 <= len(digits) <= 13:
            found.add(digits)
    return sorted(found)


def ensure_gitignore(folder: Path) -> None:
    path = folder / ".gitignore"
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if GITIGNORE_MARKER in existing:
        return
    block = "\n".join([GITIGNORE_MARKER, *NEVER_PUBLISH]) + "\n"
    path.write_text((existing.rstrip() + "\n\n" if existing.strip() else "") + block, encoding="utf-8")


def files_to_publish(folder: Path) -> List[Path]:
    """Exactly the files git would commit (tracked + new, minus .gitignore)."""
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=folder, capture_output=True, text=True,
        creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
    )
    return [folder / line for line in result.stdout.splitlines() if line.strip()]


def scan(files: Iterable[Path], root: Path, identifiers: Optional[List[str]] = None) -> List[str]:
    """Return human-readable problems, e.g. 'config.js contains an Anthropic API key'."""
    identifiers = identifiers or []
    problems: List[str] = []
    for path in files:
        rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
        name = path.name
        if any(fnmatch.fnmatch(name, pattern.rstrip("/")) for pattern in NEVER_PUBLISH if not pattern.endswith("/")):
            problems.append(f"{rel} is a private file type")
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES or not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pattern in SECRET_PATTERNS.items():
            if re.search(pattern, text):
                problems.append(f"{rel} contains {label}")
                break
        else:
            phones = {re.sub(r"\D", "", p) for p in PHONE_RE.findall(text)} if any(i.isdigit() for i in identifiers) else set()
            for ident in identifiers:
                hit = any(p.endswith(ident[-10:]) for p in phones) if ident.isdigit() else ident.lower() in text.lower()
                if hit:
                    problems.append(f"{rel} contains your personal {'phone number' if ident.isdigit() else 'email'}")
                    break
    return problems


def check_before_publish(folder: Path, notes_path: Optional[Path] = None) -> List[str]:
    ensure_gitignore(folder)
    notes = ""
    if notes_path and notes_path.exists():
        notes = notes_path.read_text(encoding="utf-8", errors="ignore")
    return scan(files_to_publish(folder), folder, personal_identifiers(notes))
