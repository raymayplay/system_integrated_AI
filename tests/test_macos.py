import pytest

from ray import apps, macos, screen
from ray.apps import parse_brew_search
from ray.macos import MacSystem, parse_mac_combo, settings_url

BREW_SEARCH = """==> Formulae
spotify-player
spotifyd

==> Casks
spotify
spotmenu
"""


def test_brew_search_prefers_the_app():
    packages = parse_brew_search(BREW_SEARCH)
    assert [(p.id, p.source) for p in packages] == [
        ("spotify-player", "formula"), ("spotifyd", "formula"), ("spotify", "cask"), ("spotmenu", "cask")]
    assert apps.best_match("spotify", packages).id == "spotify"


def test_uninstall_needs_a_close_match():
    packages = [apps.Package("google chrome", "google-chrome", source="cask")]
    assert apps.best_match("zoom", packages, minimum=0.75) is None
    assert apps.best_match("google chrome", packages, minimum=0.75).id == "google-chrome"


def test_settings_panes():
    assert settings_url("bluetooth") == "x-apple.systempreferences:com.apple.BluetoothSettings"
    assert settings_url("wi-fi") == "x-apple.systempreferences:com.apple.wifi-settings-extension"
    assert settings_url("") == "x-apple.systempreferences:"


def test_windows_shortcuts_become_mac_shortcuts():
    assert parse_mac_combo("ctrl+s") == (1, 0x100000)  # cmd+s
    assert parse_mac_combo("cmd+shift+t") == (17, 0x100000 | 0x20000)
    assert parse_mac_combo("alt+f4") == (12, 0x100000)  # quit the app: cmd+q
    assert parse_mac_combo("control+c") == (8, 0x40000)  # the real Control key
    with pytest.raises(ValueError):
        parse_mac_combo("hyper+x")


class Calls:
    def __init__(self, monkeypatch, running=True):
        self.commands, self.scripts = [], []
        monkeypatch.setattr(macos.subprocess, "call", lambda cmd, **k: self.commands.append(cmd) or 0)
        monkeypatch.setattr(macos, "osascript", lambda script, **k: self.scripts.append(script) or (0, "true" if running else "false"))


def test_open_and_close_apps(monkeypatch):
    calls = Calls(monkeypatch)
    mac = MacSystem()
    assert mac.open_app("chrome")
    assert calls.commands[-1] == ["open", "-a", "Google Chrome"]
    assert mac.close_app("vs code")
    assert calls.scripts[-1] == 'quit app "Visual Studio Code"'
    mac.open_settings("bluetooth")
    assert calls.commands[-1] == ["open", "x-apple.systempreferences:com.apple.BluetoothSettings"]


def test_close_app_not_running(monkeypatch):
    Calls(monkeypatch, running=False)
    assert MacSystem().close_app("spotify") is False


def test_settings_and_power_use_applescript(monkeypatch):
    calls = Calls(monkeypatch)
    mac = MacSystem()
    mac.set_dark_mode(True)
    mac.power("restart")
    assert "set dark mode to true" in calls.scripts[0] and calls.scripts[1].endswith("to restart")


def test_volume_falls_back_to_applescript(monkeypatch):
    calls = Calls(monkeypatch)
    monkeypatch.setattr(macos, "post_media_key", lambda action, repeat=1: False)  # no pyobjc
    MacSystem().media("volume_up", repeat=2)
    assert len(calls.scripts) == 2 and "output volume" in calls.scripts[0]


def test_screen_read_on_mac(monkeypatch):
    items = [
        ("AXStaticText", "", "", "Bluetooth", 10, 10, 80, 20),
        ("AXCheckBox", "Bluetooth", "", "1", 300, 40, 40, 20),
        ("AXButton", "", "Back", "", 5, 5, 20, 20),
        ("AXTextField", "Search", "", "blue", 50, 5, 200, 22),
        ("AXButton", "tiny", "", "", 0, 0, 1, 1),
    ]
    monkeypatch.setattr(screen.sys, "platform", "darwin")
    monkeypatch.setattr(macos, "read_screen", lambda window: ("System Settings", items))
    sc = screen.Screen()
    text = sc.read("settings")
    assert "WINDOW: System Settings" in text and "Bluetooth" in text.split("ELEMENTS")[0]
    assert '[1] CheckBox "Bluetooth" = "1"' in text and '[2] Button "Back"' in text
    assert '[3] TextField "Search" = "blue"' in text and "tiny" not in text
    assert sc._targets[1][:2] == (320, 50)  # click the centre of the switch
