import json
import os
import stat
import sys
import threading
import time

import pytest

from ray import claude_code
from ray.claude_code import CodingWorkspace, slug

from test_agent import RecordingAgent
from test_ray import FakeBrain, FakeSystem

FAKE_CLAUDE = r'''#!{python}
import json, sys, os
task = sys.stdin.read()
with open(os.path.join(os.environ["RAY_TEST_LOG"]), "a") as f:
    f.write(json.dumps({{"args": sys.argv[1:], "task": task, "cwd": os.getcwd()}}) + "\n")
open("index.html", "w").write("<h1>todo</h1>")
print(json.dumps({{"type": "system", "subtype": "init"}}))
print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "name": "Write", "input": {{"file_path": os.path.abspath("index.html")}}}}]}}}}))
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": "Built a to-do app in index.html. Open it in a browser."}}))
'''

FAKE_GH = r'''#!{python}
import json, sys, os
with open(os.environ["RAY_TEST_GH"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1:3] == ["repo", "create"]:
    print("https://github.com/me/" + sys.argv[3])
'''


@pytest.fixture
def tools(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("claude", FAKE_CLAUDE), ("gh", FAKE_GH)):
        path = bin_dir / name
        path.write_text(body.format(python=sys.executable))
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("RAY_TEST_LOG", str(tmp_path / "claude.log"))
    monkeypatch.setenv("RAY_TEST_GH", str(tmp_path / "gh.log"))
    monkeypatch.setenv("RAY_OPEN_EDITOR", "0")
    for key, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(claude_code, "PROJECTS_DIR", tmp_path / "RayProjects")
    monkeypatch.setattr("webbrowser.open", lambda url: True)
    return tmp_path


def wait_done(workspace):
    for _ in range(100):
        if workspace.job and workspace.job.finished:
            return
        time.sleep(0.05)
    raise AssertionError("Claude Code job never finished")


def runs(tmp_path):
    return [json.loads(line) for line in (tmp_path / "claude.log").read_text().splitlines()]


def test_slug():
    assert slug("make me a to-do app with dark mode") == "todo-app-dark-mode"


def test_build_then_follow_up_then_publish(tools):
    notes = []
    ws = CodingWorkspace(on_notify=notes.append)
    folder = ws.folder_for("make a todo app")
    assert "building it" in ws.start("make a todo app", folder)
    wait_done(ws)
    assert ws.job.success and ws.job.files == ["index.html"]
    assert notes and "finished todo-app" in notes[0] and "push it to GitHub" in notes[0]
    first = runs(tools)[0]
    assert first["task"] == "make a todo app" and "-p" in first["args"] and "--continue" not in first["args"]

    # follow-up continues the same project and conversation
    assert ws.folder_for("add dark mode", new_project=False) == folder
    assert "continuing" in ws.start("add dark mode", folder)
    wait_done(ws)
    assert "--continue" in runs(tools)[1]["args"]

    result = ws.publish("", private=True)
    assert "Created the private repo todo-app" in result
    gh_calls = [json.loads(line) for line in (tools / "gh.log").read_text().splitlines()]
    create = next(c for c in gh_calls if c[:2] == ["repo", "create"])
    assert create[2] == "todo-app" and "--private" in create and "--push" in create
    assert (folder / ".git").exists()


def test_publish_without_project(tools):
    assert "no project" in CodingWorkspace().publish()


def engine(tools):
    from ray.commands import CommandEngine

    return CommandEngine(system=FakeSystem(), brain=FakeBrain(), search_youtube=lambda q: [], agent=RecordingAgent())


def test_voice_flow(tools):
    e = engine(tools)
    started = []
    e.tools.start_claude_code = lambda task, folder="", new_project=True, confirmed=False: started.append((task, confirmed)) or "started"
    reply = e.handle("Hey Ray, tell Claude to make a to-do app")
    assert reply.text.startswith("Claude Code will build this") and started == []
    assert e.handle("yes").text == "started"
    assert started == [("make a to-do app", True)]
    assert e.agent.asked == []  # handled instantly, no AI model needed


def test_publish_voice_flow(tools):
    e = engine(tools)
    e.tools.coding.project = tools / "RayProjects" / "todo-app"
    published = []
    e.tools.publish = lambda name="", private=True, description="", confirmed=False: published.append((name, private)) or "done"
    assert e.handle("push it to github").text == "Put todo-app on GitHub as a private repo?"
    e.handle("yes")
    e.handle("create a public repo called my todo")
    e.handle("yes")
    assert published == [("", True), ("my todo", False)]


def test_status_and_stop(tools):
    e = engine(tools)
    assert "hasn't been asked" in e.handle("is claude done").text
    assert "isn't running" in e.handle("tell claude to stop").text
