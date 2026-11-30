import json

import pytest

from ray import local_agent
from ray.local_agent import LocalAgent, pick_best_model, recommended_model
from ray.screen import parse_combo
from ray.tools import parse_search_results

from test_agent import FakeBrowser
from test_ray import FakeSystem


class FakeOllama:
    """Stands in for the Ollama HTTP API."""

    def __init__(self, replies, models=("qwen3:8b", "qwen3:14b")):
        self.replies = list(replies)
        self.models = list(models)
        self.chats = []

    def __call__(self, request, timeout):
        path = request.full_url.split("11434")[1]
        if path == "/api/tags":
            body = {"models": [{"name": m} for m in self.models]}
        elif path == "/api/generate":
            body = {}
        else:
            self.chats.append(json.loads(request.data))
            body = {"message": self.replies.pop(0)}
        return FakeResponse(body)


class FakeResponse:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self.body


def call(name, **args):
    return {"function": {"name": name, "arguments": args}}


@pytest.fixture
def make(monkeypatch):
    def factory(*replies, models=("qwen3:8b", "qwen3:14b"), vram=16.0):
        fake = FakeOllama(replies, models)
        monkeypatch.setattr(local_agent.urllib.request, "urlopen", fake)
        monkeypatch.setattr(local_agent, "gpu_memory_gb", lambda: vram)
        monkeypatch.delenv("OLLAMA_MODEL", raising=False)
        commands = []
        agent = LocalAgent(system=FakeSystem(), quick_command=lambda c: commands.append(c) or f"did {c}", browser=FakeBrowser())
        agent.commands, agent.fake = commands, fake
        return agent

    return factory


def test_picks_best_model_for_gpu():
    installed = ["llama3.2:3b", "qwen3:8b", "qwen3:14b-q4_K_M", "gpt-oss:20b"]
    assert pick_best_model(installed, 16.0) == "gpt-oss:20b"
    assert pick_best_model(installed, 8.0) == "qwen3:8b"
    assert pick_best_model(["llama3.2:3b"], 8.0) == "llama3.2:3b"
    assert recommended_model(16.0) == "qwen3:14b" and recommended_model(8.0) == "qwen3:8b"


def test_local_agent_uses_tools_and_answers(make):
    agent = make(
        {"content": "", "tool_calls": [call("quick_command", command="open spotify")]},
        {"content": "<think></think>Spotify is open."},
    )
    assert agent.run("open spotify and get ready") == "Spotify is open."
    assert agent.commands == ["open spotify"]
    first = agent.fake.chats[0]
    assert first["model"] == "qwen3:14b"  # best installed model for a 16 GB GPU
    assert first["think"] is False and first["keep_alive"] and first["tools"]
    assert agent.fake.chats[1]["messages"][-1] == {"role": "tool", "tool_name": "quick_command", "content": "did open spotify"}


def test_local_agent_reads_tool_calls_written_as_text(make):
    agent = make(
        {"content": '{"name": "browser_open", "arguments": {"url": "linkedin.com/jobs"}}'},
        {"content": "Opened LinkedIn jobs."},
    )
    agent.run("show me jobs")
    assert agent.toolbox.browser.opened == "linkedin.com/jobs"


def test_local_agent_falls_back_when_model_has_no_tools(make, monkeypatch):
    agent = make({"content": "Hello!"}, models=("phi3:mini",))
    calls = []
    original = agent._request

    def request(path, payload, timeout):
        if path == "/api/chat" and payload.get("tools"):
            calls.append("tools")
            raise local_agent.OllamaError("Ollama error: phi3 does not support tools")
        return original(path, payload, timeout)

    monkeypatch.setattr(agent, "_request", request)
    assert agent.run("hi there friend") == "Hello!"
    assert calls == ["tools"]


def test_no_models_installed(make):
    agent = make(models=())
    assert "ollama pull qwen3:14b" in agent.run("hello")


def test_old_pages_are_trimmed(make):
    agent = make()
    agent.messages = [{"role": "tool", "tool_name": "browser_read", "content": "x" * 5000} for _ in range(4)]
    agent._trim_old_pages()
    assert [len(m["content"]) < 1000 for m in agent.messages] == [True, True, False, False]


def test_parse_duckduckgo_results():
    page = (
        '<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fweather.com%2Fmumbai&amp;rut=x">Mumbai <b>Weather</b></a>'
        '<a class="result__snippet" href="#">Sunny, 31&deg;C today</a>'
    )
    assert parse_search_results(page) == [{"title": "Mumbai Weather", "url": "https://weather.com/mumbai", "snippet": "Sunny, 31°C today"}]


def test_parse_key_combos():
    assert parse_combo("ctrl+shift+t") == [0x11, 0x10, ord("T")]
    assert parse_combo("alt+f4") == [0x12, 0x73]
    assert parse_combo("win+d") == [0x5B, ord("D")]


class FakeScreen:
    def read(self, window):
        self.window = window
        return "WINDOW: Settings\nELEMENTS:\n[1] Button \"Bluetooth & devices\""

    def click(self, element, double=False):
        self.clicked = (element, double)
        return "Clicked"

    def type(self, element, text, submit=False):
        self.typed = (element, text, submit)
        return "Typed"

    def scroll(self, direction):
        return "Scrolled"

    def look(self, question):
        return "A settings window"


def test_screen_tools(make):
    agent = make(
        {"content": "", "tool_calls": [call("screen_read", window="Settings")]},
        {"content": "", "tool_calls": [call("screen_click", element=1, double=False)]},
        {"content": "", "tool_calls": [call("screen_type", element=2, text="hello", submit=True)]},
        {"content": "Done."},
    )
    agent.toolbox.screen = FakeScreen()
    assert agent.run("open bluetooth in the settings app and type hello") == "Done."
    screen = agent.toolbox.screen
    assert screen.window == "Settings" and screen.clicked == (1, False) and screen.typed == (2, "hello", True)
    assert "Bluetooth" in agent.fake.chats[1]["messages"][-1]["content"]


@pytest.mark.parametrize("heard, command", [
    ("Hey Ray, open Notepad.", "open Notepad"),
    ("Hay Ray open chrome", "open chrome"),
    ("Hairy, open spotify", "open spotify"),
    ("Okay. Hey Ray play music", "play music"),
    ("Ray, what time is it", "what time is it"),
])
def test_wake_word_spellings(heard, command):
    from ray.commands import find_wake_word

    assert find_wake_word(heard, strict=True) == (True, command)


@pytest.mark.parametrize("heard", ["play ray charles", "I told Ray yesterday"])
def test_name_mid_sentence_is_not_a_wake_word(heard):
    from ray.commands import find_wake_word

    assert find_wake_word(heard, strict=True)[0] is False
