"""Command-line entry point."""

from __future__ import annotations

import argparse
import array
import logging
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_FILE = Path.home() / ".ray" / "ray.log"


def remember_python() -> None:
    """Save which Python runs Ray, so the launchers start the same one (with all the packages)."""
    if sys.platform == "darwin":
        try:
            (LOG_FILE.parent / "python.txt").write_text(sys.executable, encoding="utf-8")
        except OSError:
            pass
        return
    if os.name != "nt":
        return
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    try:
        (LOG_FILE.parent / "pythonw.txt").write_text(str(pythonw if pythonw.exists() else exe), encoding="utf-8")
    except OSError:
        pass


def setup_logging() -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_FILE, level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def voice_test() -> int:
    """Checks every piece of the voice pipeline and prints what's wrong, step by step."""
    from .commands import find_wake_word
    from .voice import Listener, _enable_cuda

    print("\n=== Ray voice test ===\n")
    try:
        import speech_recognition as sr
        print(f"[ok]   SpeechRecognition {sr.__version__}")
    except ImportError:
        print("[FAIL] SpeechRecognition is missing.  Fix:  pip install SpeechRecognition")
        return 1
    try:
        import pyaudio  # noqa: F401
        print("[ok]   PyAudio")
    except ImportError:
        print("[FAIL] PyAudio is missing.  Fix:  conda install -c conda-forge pyaudio")
        return 1
    try:
        import faster_whisper  # noqa: F401
        gpu = _enable_cuda()
        print(f"[ok]   Whisper speech recognition ({'NVIDIA GPU' if gpu else 'CPU'})")
    except ImportError:
        print("[warn] Whisper isn't installed, using Google speech (less accurate).  Fix:  pip install faster-whisper")

    names = sr.Microphone.list_microphone_names()
    print("\nAudio devices (set RAY_MIC=<number> to choose one):")
    for index, name in enumerate(names):
        print(f"  {index:>2}: {name}")
    mic = os.getenv("RAY_MIC")
    print(f"Using: {'device ' + mic if mic else 'the Windows default microphone'}")

    listener = Listener(on_command=lambda t: None, on_state=lambda s: None, on_error=print)
    recognizer = sr.Recognizer()
    try:
        with sr.Microphone(device_index=int(mic) if mic and mic.isdigit() else None) as source:
            print("\nMeasuring background noise, stay quiet for 2 seconds...")
            recognizer.adjust_for_ambient_noise(source, duration=2)
            print(f"Noise level: {recognizer.energy_threshold:.0f} (normal is 50-1000; above 3000 means a very noisy room or wrong mic)")
            for attempt in range(1, 4):
                print(f"\n[{attempt}/3] Say: \"Hey Ray, open Notepad\"")
                try:
                    audio = recognizer.listen(source, timeout=8, phrase_time_limit=8)
                except sr.WaitTimeoutError:
                    print("[FAIL] Heard nothing. The mic may be muted, too quiet, or the wrong device (see the list above).")
                    continue
                samples = array.array("h", audio.get_raw_data(convert_width=2))
                rms = math.sqrt(sum(x * x for x in samples) / max(1, len(samples)))
                start = time.time()
                text = listener._recognize(recognizer, audio, sr)
                took = time.time() - start
                print(f"  volume: {rms:.0f}{'  (very quiet: move closer or raise the mic level)' if rms < 300 else ''}")
                print(f"  heard:  \"{text}\"  ({listener.last_engine or 'nothing'}, {took:.1f}s)")
                heard, rest = find_wake_word(text, strict=True)
                print(f"  [ok]   Wake word detected, command: \"{rest}\"" if heard else "  [FAIL] No \"Hey Ray\" detected in that.")
    except Exception as exc:
        print(f"[FAIL] Could not open the microphone: {exc}")
        return 1
    return live_listening_test()


def live_listening_test() -> int:
    """Runs the exact always-on listener the app uses."""
    import threading

    from .voice import Listener

    print("\n=== Always-on listening test (exactly like the app) ===")
    print("Say \"Hey Ray\", wait for the chime, then say \"open Notepad\". (Or say it all in one go.) You have 30 seconds.\n")
    received = threading.Event()

    def on_command(text: str) -> None:
        print(f"  [ok]   Command received: \"{text}\"")
        received.set()

    listener = Listener(
        on_command=on_command,
        on_state=lambda state: print(f"  state: {state}"),
        on_error=lambda message: print(f"  [FAIL] {message}"),
        on_heard=lambda text: print(f"  heard: \"{text}\""),
    )
    listener.wake_enabled = True
    listener.start()
    if received.wait(30):
        print(f"\nVoice works. Details are logged in {LOG_FILE}")
        return 0
    print("\n[FAIL] No command came through in 30 seconds. Paste this whole output to get it fixed.")
    print(f"Details are logged in {LOG_FILE}")
    return 1


def install_startup() -> str:
    if sys.platform == "darwin":
        return install_mac_login_agent()
    if os.name != "nt":
        return "Starting at login is supported on Windows and macOS."
    startup = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup"
    startup.mkdir(parents=True, exist_ok=True)
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    script = startup / "Ray Assistant.cmd"
    script.write_text(f'@echo off\r\nstart "" "{exe}" "{ROOT / "pew.py"}"\r\n', encoding="utf-8")
    return f"Ray will now start when you sign in ({script})."


def install_mac_login_agent() -> str:
    """A LaunchAgent starts Ray when you log in to your Mac."""
    import plistlib

    agents = Path.home() / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    plist = agents / "com.ray.assistant.plist"
    with plist.open("wb") as fh:
        plistlib.dump({
            "Label": "com.ray.assistant",
            "ProgramArguments": [sys.executable, str(ROOT / "pew.py")],
            "WorkingDirectory": str(ROOT),
            "RunAtLoad": True,
            "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
            "StandardErrorPath": str(LOG_FILE.parent / "launchd.log"),
        }, fh)
    return f"Ray will now start when you log in ({plist}). To undo: launchctl unload {plist} and delete that file."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ray, your desktop voice assistant")
    parser.add_argument("command", nargs="*", help="run one command without the UI, e.g. play lofi music")
    parser.add_argument("--install-startup", action="store_true", help="start Ray when you sign in to Windows")
    parser.add_argument("--voice-test", action="store_true", help="check the microphone and speech recognition")
    args = parser.parse_args(argv)
    setup_logging()
    remember_python()

    if args.voice_test:
        return voice_test()

    if args.install_startup:
        print(install_startup())
        return 0

    if args.command:
        from .commands import CommandEngine

        print(CommandEngine().handle(" ".join(args.command)).text)
        return 0

    from .ui import RayApp

    RayApp().run()
    return 0
