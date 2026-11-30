# Ray: an AI agent for your PC and Mac

[![Platform: Windows | macOS](https://img.shields.io/badge/platform-Windows%20%7C%20macOS-blue.svg)](#requirements)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Runs locally](https://img.shields.io/badge/AI-runs%20on%20your%20GPU-6f42c1.svg)](#choosing-a-local-model)

Ray is a voice-first assistant with a futuristic, Siri-style interface that actually does things on
your Windows PC or Mac. Say **"Hey Ray"**, it chimes, listens and answers out loud, then gets to work: it opens and
controls apps, drives your browser like an AI browser agent, installs software, runs background
missions and routines, and has Claude Code build apps and publish them to GitHub.

The AI runs on your own GPU through [Ollama](https://ollama.com). It's free, private, and needs no
API key.

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Install on Windows](#install-on-windows)
- [Install on Mac](#install-on-mac)
- [Update](#update)
- [Choosing a local model](#choosing-a-local-model)
- [What you can say](#what-you-can-say)
- [Privacy and safety](#privacy-and-safety)
- [Settings](#settings)
- [Troubleshooting](#troubleshooting)
- [Project layout](#project-layout)
- [Development](#development)

## Features

- **Voice like a smart speaker.** Always-on "Hey Ray" wake word with a chime, spoken replies, and
  fast, accurate speech recognition (Whisper on your GPU). Ctrl+Alt+Space talks to Ray from any app.
- **Instant PC commands.** Open and close apps, websites and folders, play YouTube ("play that
  video", "play the second one"), media and volume keys, Windows settings, dark mode, brightness,
  screenshots, reminders, notes.
- **Agent mode on your GPU.** A local model that plans, uses tools, and checks its own work:
  - **Browser agent:** books, shops, fills in forms and job applications in a real Chrome/Edge
    window that keeps your logins, asking before anything is submitted or paid.
  - **Screen control:** reads the buttons and fields of any app (Settings, Spotify, File Explorer...)
    and clicks and types in it.
  - **Web research:** searches and reads pages, Perplexity-style, and writes formatted reports.
- **Autopilot.** Background missions ("...in the background"), daily routines ("every morning at
  9..."), and watchers ("tell me when the price drops below...") with a live plan checklist.
- **Hands-free coding.** "Tell Claude to make a to-do app" runs Claude Code in the background,
  "push it to GitHub" creates the repo, with a privacy check before anything is published.
- **App installs.** "Install Spotify", "update all my apps" via Windows' official package catalog.

## Requirements

- **Windows 10 or 11**, or **macOS 13 (Ventura) or newer**
- [Ollama](https://ollama.com/download) for the AI
- Windows: [Anaconda or Miniconda](https://www.anaconda.com/download) (Python 3.12 is installed for you)
- Mac: nothing else; the setup script installs what's needed (Homebrew, Python 3.12, PortAudio)
- Recommended: an NVIDIA GPU (8 GB or more) on Windows, or an Apple Silicon Mac (M1 or newer, 16 GB
  or more), and a microphone
- Optional: [Claude Code](https://claude.com/claude-code) and the
  [GitHub CLI](https://cli.github.com/) for hands-free coding

## Install on Windows

Open **Anaconda Prompt** and run these one at a time:

```bash
cd $HOME\Documents
```

```bash
git clone https://github.com/raymayplay/system_integrated_AI.git
```

```bash
cd system_integrated_AI
```

```bash
conda create -n ray python=3.12 -y
```

```bash
conda activate ray
```

```bash
pip install -r requirements.txt
```

Download a model (see [Choosing a local model](#choosing-a-local-model)):

```bash
ollama pull qwen3:8b
```

Start Ray:

```bash
python pew.py
```

After the first run you can just double-click **`launch_ray.cmd`**. It remembers which Python to use.

To start Ray automatically when you sign in to Windows (needed for routines to keep running):

```bash
python pew.py --install-startup
```

## Install on Mac

Open **Terminal** and run these one at a time:

```bash
cd ~/Documents
```

```bash
git clone https://github.com/raymayplay/system_integrated_AI.git
```

```bash
cd system_integrated_AI
```

```bash
./setup_mac.sh
```

The setup script installs Homebrew (if needed), PortAudio for the microphone, a Python 3.12
environment (your conda `ray` environment if you use Anaconda, otherwise a `.venv`), and Ray's
packages. Then install [Ollama](https://ollama.com/download), open it, and download a model:

```bash
ollama pull qwen3:8b
```

Start Ray by double-clicking **`launch_ray.command`** in Finder (the first time, right-click it and
choose **Open**).

**Permissions:** the first time, macOS asks to let **Terminal** use the **Microphone** (voice),
**Accessibility** (controlling apps, typing, clicking) and **Screen Recording** ("what's on my
screen"). Allow them, or turn them on later in System Settings > Privacy & Security, then restart Ray.

To start Ray when you log in:

```bash
./launch_ray.command --install-startup
```

**How the Mac version differs:**

- Shortcuts: Windows-style shortcuts are translated, so "press ctrl+s" presses Cmd+S. Say "control"
  for the real Control key.
- App installs use Homebrew instead of winget ("install Spotify" runs `brew install --cask spotify`).
- Ray speaks with the built-in macOS voices (Samantha by default, change with `RAY_VOICE`).
- Talk without the wake word with Ctrl+Space while Ray's window is focused (there's no system-wide
  hotkey on Mac yet).
- Speech recognition runs on the CPU; on Apple Silicon it's still fast.

## Update

On Windows (Anaconda Prompt):

```bash
cd $HOME\Documents\system_integrated_AI
```

```bash
git pull
```

```bash
conda activate ray
```

```bash
pip install -r requirements.txt
```

On Mac (Terminal), `setup_mac.sh` is safe to run again and installs any new packages:

```bash
cd ~/Documents/system_integrated_AI
```

```bash
git pull
```

```bash
./setup_mac.sh
```

Your notes, routines and browser logins live in `~/.ray`, outside the project folder, so updating
never touches them.

## Choosing a local model

Ray checks your GPU and picks the best model you've installed. It shows the model and your GPU
memory at the top left; click it to switch.

| Your computer | Best pick | Install it |
| --- | --- | --- |
| NVIDIA GPU with 16 GB, or a Mac with 32 GB or more | `gpt-oss:20b` (smartest) or `qwen3:14b` (faster) | `ollama pull gpt-oss:20b` |
| NVIDIA GPU with 8 GB, or a Mac with 16 GB | `qwen3:8b` | `ollama pull qwen3:8b` |
| No GPU, or a Mac with 8 GB | `qwen3:4b` | `ollama pull qwen3:4b` |

On Windows, run `nvidia-smi` to see your GPU memory. Apple Silicon Macs share memory between the
CPU and GPU, so Ray counts about two thirds of your RAM. For "what's on my screen?" also install a
vision model: `ollama pull qwen2.5vl:7b`.

Ray loads the model onto the GPU at startup and keeps it there, thinks before acting only on
bigger tasks, and answers simple ones instantly.

**Claude instead (optional):** set `RAY_AGENT=claude` and `ANTHROPIC_API_KEY` to use Claude as the
agent. It handles the hardest tasks better, but every task costs API credits and your requests
(including what Ray remembers about you) are sent to Anthropic.

## What you can say

Start with **"Hey Ray"**, or type in the box at the bottom.

### Everyday

| Say | What happens |
| --- | --- |
| "Open Spotify" / "Close Chrome" / "Open Downloads" | Apps, websites and folders |
| "Play lofi music" | Plays the top YouTube result |
| "Search YouTube for pasta recipes" → "Play the second one" | Results as cards, then pick one |
| "Pause" / "Next" / "Volume up" / "Mute" | Media and volume |
| "Open Bluetooth settings" / "Turn on dark mode" / "Brightness 40" | Windows settings |
| "What time is it?" / "Lock my PC" / "Take a screenshot" | Quick actions |
| "Remind me in 20 minutes to call mom" | Spoken reminder |
| "Remember that my email is ..." / "What do you remember?" | Notes Ray uses for forms |
| "Install VLC" / "Uninstall Zoom" / "Update all my apps" | App installs (asks first) |
| "Restart my PC" | Asks "Are you sure?" first |
| "Open Notepad and then play some jazz" | Several commands at once |

### Agent mode

| Say | What happens |
| --- | --- |
| "What's the weather in Mumbai this weekend?" | Searches the web and answers |
| "Find Python developer jobs in Pune on LinkedIn and apply to the best one" | Browser agent; asks before submitting |
| "Book a table for two at an Italian place near me tonight" | Browser agent; asks before booking |
| "Turn on Bluetooth" / "In Spotify, search for lo-fi and play the first song" | Controls apps on screen |
| "Open Notepad and write a shopping list: milk, eggs, bread" | Types into any app |
| "Find my resume and open it" | Searches your folders |
| "What's on my screen?" | Describes the screen (needs a vision model) |
| "Write a Python script that renames my photos by date" | Saves it in `~/RayProjects` and opens it |

### Autopilot

| Say | What happens |
| --- | --- |
| "Research the best gaming laptops under 80k **in the background**" | A background mission; Ray stays free, then reads you the result and opens a report |
| "What are you working on?" / "Stop the laptop mission" | Mission status / cancel |
| "**Every morning at 9**, give me the weather and top news" | Daily routine |
| "**Every weekday at 6 pm**, summarize what's new on Hacker News" | Weekday routine |
| "**Every 2 hours** check if my website is up" | Repeating check |
| "**Tell me when** bitcoin goes above 100,000 dollars" | Watcher: quiet until it's true, then tells you and stops |
| "Set up my morning briefing" / "Show my routines" / "Stop the bitcoin watcher" | Manage routines |

For multi-step tasks the agent shows its plan as a live checklist that ticks off as it works.

### Hands-free coding

One-time setup: install [Claude Code](https://claude.com/claude-code) and run `claude` once to sign
in, then install and sign in to the GitHub CLI:

```bash
winget install GitHub.cli
```

```bash
gh auth login
```

| Say | What happens |
| --- | --- |
| "Tell Claude to make a to-do app" | Asks once, then Claude Code builds it in `~/RayProjects/todo-app` in the background; VS Code opens so you can watch |
| *(when it's done)* | Ray tells you, with a short summary |
| "Tell Claude to add dark mode" | Continues the same project |
| "Is Claude done?" / "Tell Claude to stop" | Status / stop |
| "Push it to GitHub" / "Create a public repo called my-todo" | Privacy check, then commit, create the repo (private unless you say public), push, open it |

### Shortcuts

| Key | Action |
| --- | --- |
| Ctrl+Alt+Space | Talk to Ray from any app (Windows) |
| Ctrl+Space or F2 | Talk (when Ray's window is focused) |
| Enter | Send a typed command |
| Esc | Stop Ray talking, or stop the current task |

## Privacy and safety

**What stays on your PC.** With the local model (the default), your voice, commands, notes and
screen contents are processed on your own machine. Ray only goes online to load web pages, search,
and (if Whisper isn't installed) recognize speech with Google.

**Where your data lives.** Everything personal is in your user folder, never in this project, and
is listed in `.gitignore` so it can't be committed by accident:

| Path | What's in it |
| --- | --- |
| `~/.ray/notes.txt` | Facts you asked Ray to remember |
| `~/.ray/routines.json` | Your routines and watchers |
| `~/.ray/browser/` | The agent browser's logins and cookies |
| `~/.ray/ray.log` | What Ray heard and did (for troubleshooting) |
| `~/RayProjects/` | Code Ray or Claude Code wrote, and research reports |

Delete any of these at any time. Ray creates them again, empty, when needed.

**Before anything goes to GitHub,** Ray adds a protective `.gitignore` (`.env` files, keys,
credentials, logs, its own notes) and scans every file that would be published for API keys,
private keys, and your own email addresses and phone numbers. If it finds any, it doesn't publish
and tells you which files to fix.

**Ray always asks first** before it pays for anything, books, submits a form or application, sends
a message, deletes files, installs or removes apps, runs a PowerShell command, starts Claude Code on
a new project, publishes to GitHub, or restarts or shuts down your PC. You enter passwords,
captchas and card details yourself. The agent is told never to upload or share your personal
files or details unless you asked for exactly that.

**When sharing this project:** never commit `~/.ray`, API keys or `.env` files. If you use Claude
agent mode, keep `ANTHROPIC_API_KEY` in an environment variable, not in a file in the repo.

## Settings

On Windows, set these with `setx NAME value` and reopen the terminal. On Mac, add
`export NAME=value` to `~/.zshrc`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `OLLAMA_MODEL` | best for your GPU | Force a specific local model |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Where Ollama runs |
| `RAY_THINK` | `auto` | `auto` thinks only on bigger tasks; `1` always (smarter, slower); `0` never (fastest) |
| `RAY_CONTEXT` | by GPU (32k on 16 GB) | How much the local model keeps in mind (more uses more VRAM) |
| `RAY_KEEP_ALIVE` | `60m` | How long the model stays loaded on the GPU |
| `RAY_VISION_MODEL` | first installed | Vision model for "what's on my screen" |
| `RAY_AGENT` | `local` | `claude` uses Claude (needs `ANTHROPIC_API_KEY`) |
| `RAY_CLAUDE_MODEL` | `claude-opus-5-5` | Claude model when `RAY_AGENT=claude` |
| `RAY_EFFORT` | `medium` | Claude only: `low` is faster and cheaper, `high` more careful |
| `RAY_WAKE_WORD` | `1` | `0` starts with the wake word off |
| `RAY_MIC` | Windows default | Microphone number from `--voice-test` |
| `RAY_STT` | `auto` | `auto` uses Whisper if installed, else Google; or `whisper` / `google` |
| `RAY_WHISPER_MODEL` | `small.en` | `base.en` is faster, `medium.en` more accurate |
| `RAY_WHISPER_DEVICE` | `auto` | `cpu` keeps speech recognition off the GPU |
| `RAY_VOICE` | `zira` / `Samantha` | The voice Ray speaks with (Windows / Mac) |
| `RAY_BROWSER_PATH` | your Chrome/Edge | Another Chromium browser (e.g. Brave) for the agent |
| `RAY_OPEN_EDITOR` | `1` | `0` stops VS Code opening when Claude Code starts |

## Troubleshooting

**Voice doesn't respond.** Run the voice test. It checks each step and says what to fix:

```bash
python pew.py --voice-test
```

It lists your microphones; if Ray uses the wrong one, set `RAY_MIC` to its number. While Ray runs,
the caption briefly shows "Heard: ..." for everything it hears. The top right shows **VOICE OFF**
(click it to see why) or **MIC PROBLEM** if something's wrong.

**`launch_ray.cmd` does nothing (Windows).** Run `python pew.py` once from the `ray` environment;
the launcher then knows which Python to use.

**Mac: "Ray needs Accessibility permission" or clicks do nothing.** System Settings > Privacy &
Security > Accessibility: turn on Terminal, then restart Ray. For "what's on my screen", also allow
Screen Recording.

**Mac: `launch_ray.command` won't open.** Right-click it and choose Open the first time, or run
`./setup_mac.sh` again.

**Mac: an app install fails asking for a password.** Some apps need your Mac password: run the
`brew install` command Ray tells you in Terminal.

**"Ollama offline".** Start Ollama from the Start menu, then click the model label to retry.

**"No model".** Install one: `ollama pull qwen3:8b`.

**Installs fail (Windows).** Install **App Installer** from the Microsoft Store (it provides `winget`). If
Windows asks for permission during an install, click Yes.

**Anything else.** Check `~/.ray/ray.log`.

## Project layout

```
pew.py              entry point (python pew.py)
launch_ray.cmd      double-click launcher (Windows)
launch_ray.command  double-click launcher (Mac)
setup_mac.sh        one-step Mac setup
ray/
  app.py            command line: --voice-test, --install-startup, one-off commands
  ui.py             the animated interface
  voice.py          wake word, Whisper speech recognition, chimes, text-to-speech
  commands.py       instant commands, and routing bigger tasks to the agent
  local_agent.py    agent on your GPU (Ollama), picks the best model
  agent.py          agent with Claude (optional)
  agent_core.py     live plans and notify_user, shared by both agents
  tools.py          everything the agents can do
  browser.py        the browser window the agent drives
  screen.py         reads and controls any app on screen
  missions.py       background missions, routines, watchers, reports
  claude_code.py    runs Claude Code in the background, publishes to GitHub
  privacy.py        keeps secrets and personal data out of published code
  apps.py           installs, updates and removes apps (winget / Homebrew)
  system.py         apps, settings, media keys, windows, files (Windows)
  macos.py          the Mac versions: apps, System Settings, keys, screen reading, speech
  youtube.py        live YouTube search
  brain.py          plain Ollama chat (fallback)
tests/              pytest suite
```

## Development

Run the tests (they use fakes, so nothing on your PC is touched):

```bash
pip install pytest
```

```bash
python -m pytest tests -q
```

Run one command without the UI:

```bash
python pew.py play lofi music
```
