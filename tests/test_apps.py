import pytest

from ray import local_agent, tools
from ray.apps import Package, best_match, parse_table
from ray.commands import CommandEngine

from test_agent import RecordingAgent
from test_ray import FakeBrain, FakeSystem

SEARCH_OUTPUT = """\r   - \r                                                                   \r
Name               Id                       Version      Match            Source
-------------------------------------------------------------------------------------
Spotify - Music    9NCBCSZSJRSB             Unknown                       msstore
Spotify            Spotify.Spotify          1.2.50.335   Moniker: spotify winget
Spotify Tray       Shadow.SpotifyTray       1.3                           winget
"""


def test_parse_winget_table():
    packages = parse_table(SEARCH_OUTPUT)
    assert [p.id for p in packages] == ["9NCBCSZSJRSB", "Spotify.Spotify", "Shadow.SpotifyTray"]
    assert packages[1].version == "1.2.50.335" and packages[1].source == "winget"
    assert best_match("spotify", packages).id == "Spotify.Spotify"


class FakeApps:
    def __init__(self):
        self.installed_ = []
        self.removed = []

    def available(self):
        return True

    def find(self, name):
        return None if name == "nonsense thing" else Package(name.title(), f"{name.title()}.{name.title()}", source="winget")

    def installed(self, name):
        return Package(name.title(), f"{name}.id")

    def install(self, package):
        self.installed_.append(package.id)
        return "installing"

    def uninstall(self, package):
        self.removed.append(package.id)
        return "removing"

    def upgrade_all(self):
        return "updating"

    def updates_available(self):
        return [Package("VLC", "VideoLAN.VLC")]


@pytest.fixture
def engine():
    e = CommandEngine(system=FakeSystem(), brain=FakeBrain(), search_youtube=lambda q: [], agent=RecordingAgent())
    e.tools.apps = FakeApps()
    return e


def test_install_by_voice(engine):
    assert engine.handle("Hey Ray, install spotify").text == "Install Spotify?"
    assert engine.tools.apps.installed_ == []
    assert engine.handle("yes").text == "installing"
    assert engine.tools.apps.installed_ == ["Spotify.Spotify"]
    assert engine.agent.asked == []


def test_uninstall_and_update(engine):
    engine.handle("uninstall zoom")
    engine.handle("yes")
    assert engine.tools.apps.removed == ["zoom.id"]
    assert engine.handle("update all my apps").text.startswith("Update all")
    assert engine.handle("yes").text == "updating"


def test_not_apps_go_to_agent(engine):
    engine.handle("download this youtube video for me")
    assert engine.agent.asked == ["download this youtube video for me"]


def test_unknown_app(engine):
    assert "couldn't find" in engine.handle("install nonsense thing").text


@pytest.mark.parametrize("said, minutes, text", [
    ("remind me in 10 minutes to call mom", 10, "call mom"),
    ("remind me to drink water in half an hour", 30, "drink water"),
    ("remind me in 2 hours that the pizza is ready", 120, "the pizza is ready"),
])
def test_reminders(engine, said, minutes, text):
    calls = []
    engine.tools.set_reminder = lambda m, t: calls.append((m, t)) or "ok"
    engine.handle(said)
    assert calls == [(minutes, text)]


def test_reminder_fires(monkeypatch):
    notes = []
    box = CommandEngine(system=FakeSystem(), brain=FakeBrain(), search_youtube=lambda q: [], agent=None).tools
    box.on_notify = notes.append
    box.set_reminder(0, "stretch")
    import time

    time.sleep(0.2)
    assert notes == ["Reminder: stretch"]


def test_memory_reaches_the_local_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "NOTES_PATH", tmp_path / "notes.txt")
    monkeypatch.setattr(local_agent, "gpu_memory_gb", lambda: 16.0)
    agent = local_agent.LocalAgent(system=FakeSystem())
    agent.toolbox.remember("My name is Moksh and I live in Pune")
    assert "Moksh" in agent.system_prompt()
    assert agent.num_ctx == 32768  # 16 GB GPU gets the bigger context


def test_thinking_only_for_complex_tasks():
    assert local_agent._is_complex("find the cheapest flight to goa next friday and book it")
    assert not local_agent._is_complex("what's 2 plus 2")
