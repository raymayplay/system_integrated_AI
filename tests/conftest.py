import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture(autouse=True)
def private_files(tmp_path, monkeypatch):
    """Keep notes, routines and projects out of the real home folder during tests."""
    from ray import claude_code, missions, tools

    monkeypatch.setattr(tools, "NOTES_PATH", tmp_path / "notes.txt")
    monkeypatch.setattr(tools, "PROJECTS_DIR", tmp_path / "RayProjects")
    monkeypatch.setattr(missions, "ROUTINES_PATH", tmp_path / "routines.json")
    monkeypatch.setattr(claude_code, "PROJECTS_DIR", tmp_path / "RayProjects")
