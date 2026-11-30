import datetime as dt
import threading
import time

import pytest

from ray.agent_core import AgentCore
from ray.commands import CommandEngine
from ray.missions import MissionManager, RoutineStore, Scheduler, markdown_to_html, save_report

from test_ray import FakeBrain, FakeSystem


class ScriptedAgent(AgentCore):
    """Pretends to be an agent: makes a plan, does steps, optionally notifies."""

    instances = []

    def __init__(self, system=None, quick_command=None, toolbox=None, notify_text=None, result="All done."):
        self.toolbox = toolbox or type("TB", (), {"on_notify": staticmethod(lambda t: None), "run": lambda *a: "ok"})()
        self._init_core()
        self.on_step = lambda t: None
        self.on_start = lambda: None
        self.ask_user = lambda q: "yes"
        self.notify_text = notify_text
        self.result = result
        self.prompts = []
        self.cancelled = False
        ScriptedAgent.instances.append(self)

    def cancel(self):
        self.cancelled = True

    def run(self, prompt):
        self._reset_task()
        self.prompts.append(prompt)
        self.run_tool("set_plan", {"steps": ["Search", "Compare", "Write report"]})
        self.on_step("Searching the web…")
        for n in (1, 2, 3):
            self.run_tool("complete_step", {"step": n})
        if self.notify_text:
            self.run_tool("notify_user", {"text": self.notify_text})
        return self.result


def wait(predicate, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def test_mission_runs_in_background_and_announces():
    notes = []
    manager = MissionManager(lambda: ScriptedAgent(result="The Lenovo Legion is the best pick."), on_notify=notes.append)
    mission = manager.start("research the best gaming laptops under 80k")
    wait(lambda: mission.status == "done")
    assert mission.plan == ["Search", "Compare", "Write report"] and mission.done == {1, 2, 3}
    assert "background mission" in mission.agent.prompts[0]
    assert notes == ["Mission done: research the best gaming laptops under…. The Lenovo Legion is the best pick."]
    assert "not working on anything" in manager.summary()


def test_cancel_mission():
    gate = threading.Event()

    class Slow(ScriptedAgent):
        def run(self, prompt):
            gate.wait(2)
            return "late"

    notes = []
    manager = MissionManager(lambda: Slow(), on_notify=notes.append)
    mission = manager.start("compare phones")
    assert "compare phones" in manager.summary()
    assert manager.cancel("phones") == [mission] and mission.agent.cancelled
    gate.set()
    time.sleep(0.1)
    assert notes == []  # cancelled missions stay quiet


def test_daily_routine_schedule(tmp_path):
    store = RoutineStore(tmp_path / "r.json")
    routine = store.add("give me a briefing", daily_at="9:00")
    morning = dt.datetime.now().replace(hour=9, minute=0, second=30)
    routine.last_run = (morning - dt.timedelta(days=1)).timestamp()
    assert store.due(morning) == [routine]
    assert store.due(morning + dt.timedelta(minutes=5)) == []  # once per day
    assert RoutineStore(tmp_path / "r.json").routines[0].task == "give me a briefing"  # saved to disk


def test_watcher_speaks_only_when_true_then_stops(tmp_path):
    notes = []
    store = RoutineStore(tmp_path / "r.json")
    outcomes = iter([None, "The iPhone is now 58,999 on Amazon!"])
    manager = MissionManager(lambda: ScriptedAgent(notify_text=next(outcomes), result="not yet"), on_notify=notes.append)
    manager.on_notify = notes.append
    scheduler = Scheduler(store, manager)
    store.add("tell me when the iPhone 16 drops below 60000 on Amazon", every_minutes=30, watch=True)

    first = scheduler.tick()[0]
    wait(lambda: first.status == "done")
    assert notes == [] and len(store.routines) == 1  # not yet: stays quiet, keeps watching
    assert "do not call notify_user" in first.agent.prompts[0]

    store.routines[0].last_run = 0
    second = scheduler.tick()[0]
    wait(lambda: second.status == "done" and not store.routines)
    assert store.routines == []  # condition met: watcher removed


def test_core_notify_goes_to_toolbox():
    told = []
    agent = ScriptedAgent(toolbox=type("TB", (), {"on_notify": staticmethod(told.append), "run": lambda *a: "ok"})(), notify_text="Hi!")
    agent.run("x")
    assert told == ["Hi!"] and agent.notified


def test_report_html(tmp_path):
    html = markdown_to_html("## Top picks\n- **Legion 5**: great [review](https://example.com/r)\n\n| Model | Price |\n|---|---|\n| Legion | 79k |")
    assert "<h3>Top picks</h3>" in html and "<strong>Legion 5</strong>" in html
    assert '<a href="https://example.com/r">review</a>' in html and "<td>79k</td>" in html
    path = save_report("Best laptops", "Hello", tmp_path)
    assert path.read_text().count("Best laptops") >= 2


@pytest.fixture
def engine():
    from ray.browser import Browser
    from ray.tools import ToolBox

    toolbox = ToolBox(FakeSystem(), lambda c: c, Browser(), lambda q: "yes")
    return CommandEngine(system=FakeSystem(), brain=FakeBrain(), search_youtube=lambda q: [], agent=ScriptedAgent(toolbox=toolbox))


def test_voice_rules(engine):
    reply = engine.handle("Hey Ray, research the best budget earbuds in the background")
    assert reply.text.startswith("On it in the background: research the best budget earbuds")
    wait(lambda: not engine.missions.running())

    assert "every day at 9 AM" in engine.handle("every morning at 9 give me the weather and top news").text
    assert "every weekday at 6 PM" in engine.handle("every weekday at 6 pm, summarize my unread emails").text
    assert "every 2 hours" in engine.handle("every 2 hours check if my website is up").text
    reply = engine.handle("tell me when bitcoin goes above 100000 dollars")
    assert "check every 30 minutes" in reply.text and engine.routines.routines[-1].watch
    assert "I'll tell you automatically" in engine.handle("let me know when claude is done").text

    listing = engine.handle("show my routines").text
    assert "bitcoin" in listing and "website" in listing
    assert engine.handle("stop the bitcoin watcher").text == "Removed 1 routine."
    assert "briefing" in engine.handle("set up my morning briefing").text
