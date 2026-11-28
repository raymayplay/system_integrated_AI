# Ray: your desktop voice assistant

Ray is a voice-first assistant for your Windows PC with a futuristic, Siri-style interface.
Say **"Hey Ray"** and it chimes, listens and answers out loud, like Alexa. Then it actually does
what you asked: opens apps, plays YouTube, changes settings, and with **agent mode** (a local AI
model on your GPU) it can drive your browser like Comet: book things, fill in job applications, research with
live web search like Perplexity, and write code or hand it to Claude Code.

## Quick start

```bash
conda create -n ray python=3.12 -y
conda activate ray
pip install -r requirements.txt
```

Then double-click **`launch_ray.cmd`** (or run `python pew.py` with the `ray` environment active).

The UI works without any packages. `requirements.txt` adds the microphone ("Hey Ray") and
spoken replies. If `pyaudio` fails to install, try `pip install pipwin && pipwin install pyaudio`,
or use Python 3.12, which has prebuilt wheels.

### Agent mode (runs on your GPU)

Ray's agent runs on a local AI model through [Ollama](https://ollama.com). It's free, private and
fast on an NVIDIA GPU. Ray checks your GPU memory and picks the best model you have installed:

| Your GPU | Best pick (fast, fits in VRAM) | Install it |
| --- | --- | --- |
| 16 GB (e.g. RTX 4060 Ti 16 GB) | `qwen3:14b`, or `gpt-oss:20b` for harder tasks | `ollama pull qwen3:14b` |
| 8 GB (e.g. RTX 4060 Ti 8 GB) | `qwen3:8b` | `ollama pull qwen3:8b` |
| No GPU | `qwen3:4b` | `ollama pull qwen3:4b` |

The model name and your GPU memory appear at the top left. Click it to switch models. Ray
loads the model onto the GPU when it starts and keeps it there for an hour, so commands don't
wait for a reload. Check `nvidia-smi` in a terminal to see your exact GPU memory.

The first time Ray uses the browser it opens its own Chrome (or Edge) window. Sign in to the
sites you want it to use (LinkedIn, Gmail, booking sites); it remembers those logins.

**Claude instead (optional):** for the hardest tasks, set `RAY_AGENT=claude` and
`ANTHROPIC_API_KEY` to use Claude. It's more capable, but every task costs API credits.


## Talking to Ray

| Say | What happens |
| --- | --- |
| "Hey Ray" ... *chime* ... "open Spotify" | Opens any installed app, or sites like YouTube, Gmail, Netflix |
| "Hey Ray, play lofi hip hop" | Finds it on YouTube and plays the top video |
| "Search YouTube for pasta recipes" | Shows the top results as cards and asks "Want me to play it?" |
| "Play that video" / "Play the second one" / "Yes" | Plays a result from the last search |
| "Next video" / "Pause" / "Resume" | Controls playback |
| "Volume up" / "Volume down" / "Mute" | Controls system volume |
| "Close Chrome" | Closes an app |
| "Search for weather in Tokyo" | Google search |
| "Open Downloads" | Opens a folder |
| "Remember my locker code is 4312" / "What do you remember?" | Local notes (`~/.ray/notes.txt`) |
| "What time is it?" / "Lock my PC" | Time, date, lock screen |
| "Open Notepad and then play some jazz" | Several commands at once |
| "Open Bluetooth settings" / "Close settings" | Any Windows Settings page |
| "Turn on dark mode" / "Brightness 40" / "Take a screenshot" | System controls |
| "Restart my PC" | Asks "Are you sure?" first |
| "Install Spotify" / "Download VLC" | Finds it in the Windows app catalog (winget), asks, installs in the background, tells you when done |
| "Uninstall Zoom" / "Update all my apps" | Same, for removing and updating |
| "Remind me in 20 minutes to call mom" | Says the reminder out loud when it's time |
| "Remember that my email is ..." | Saved in `~/.ray/notes.txt`; the agent uses it for forms and applications |

### Agent mode examples

| Say | What happens |
| --- | --- |
| "What's the weather in Mumbai this weekend?" | Live web search, spoken answer |
| "Find Python developer jobs in Pune on LinkedIn and apply to the best one" | Opens LinkedIn in Ray's browser, fills the form, **asks before submitting** |
| "Book a table for two at an Italian place near me tonight" | Searches, picks options, **asks before booking** |
| "Write a Python script that renames my photos by date" | Writes it to `~/RayProjects` and opens it in VS Code |
| "Find out why my PC is slow" | Runs PowerShell commands, **each one approved by you** |
| "Open Notepad and write a shopping list: milk, eggs, bread" | Focuses the app and types into it |
| "In Spotify, search for Arijit Singh and play the first song" | Reads Spotify's buttons and boxes on screen, clicks and types |
| "Turn on Bluetooth" (with the agent) | Opens Settings and flips the switch itself |
| "What's on my screen?" | Describes the screen (needs a vision model: `ollama pull qwen2.5vl:7b`) |
| "Find my resume and open it" | Searches your folders and opens the file |

Ray always asks before spending money, booking, submitting, sending messages or deleting
anything, and you sign in, solve captchas and enter card details yourself. Press **Esc** to stop
the agent at any time.

You can also type in the box at the bottom, click the mic or press **Ctrl+Alt+Space** (works from
any app) to talk without the wake word, click a video card to play it, and press **Esc** to stop Ray talking.
Click **HEY RAY: ON** to turn the always-on wake word off, and **VOICE REPLIES** to mute spoken answers.

## Settings (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Where Ollama runs |
| `RAY_WAKE_WORD` | `1` | `0` starts with the wake word off |
| `RAY_STT` | `auto` | `auto` uses Whisper if installed, else Google; or force `whisper` / `google` |
| `RAY_WHISPER_MODEL` | `small.en` | `base.en` is faster on slow PCs, `medium.en` is more accurate |
| `OLLAMA_MODEL` | best for your GPU | Force a specific local model |
| `RAY_THINK` | `auto` | `auto` thinks only on bigger tasks; `1` always (smarter, slower); `0` never (fastest) |
| `RAY_CONTEXT` | by GPU (32k on 16 GB) | How much the local model can keep in mind (bigger uses more VRAM) |
| `RAY_KEEP_ALIVE` | `60m` | How long the model stays loaded on the GPU |
| `RAY_AGENT` | `local` | `claude` uses Claude (needs `ANTHROPIC_API_KEY`) |
| `RAY_WHISPER_DEVICE` | `auto` | `cpu` keeps speech recognition off the GPU |
| `RAY_MIC` | Windows default | Microphone number from `--voice-test` |
| `RAY_VISION_MODEL` | first installed | Vision model for "what's on my screen" |
| `RAY_CLAUDE_MODEL` | `claude-opus-5-5` | Claude model for agent mode |
| `RAY_EFFORT` | `medium` | `low` is faster and cheaper, `high` is more careful |
| `RAY_BROWSER_PATH` | | Use another Chromium browser (e.g. Brave) for agent mode |
| `RAY_VOICE` | `zira` | Part of the name of the Windows voice Ray speaks with |

Speech recognition uses Whisper on your NVIDIA GPU (on the CPU if there's no GPU), which is fast
and handles accents and app names well.
The first time, it downloads its model (about 500 MB). If Whisper isn't installed, Ray uses
Google's free web recognizer instead. The wake word only counts at the start of a sentence, so
talking about Ray in the room won't trigger it.

## Autopilot: missions, routines and watchers

Ray doesn't just answer; it works on its own.

| Say | What happens |
| --- | --- |
| "Research the best gaming laptops under 80k **in the background**" | A separate agent takes it on. Ray stays free, the mission shows above the input box with its progress, and when it's done Ray reads you the result and opens a formatted report |
| "Compare the best mechanical keyboards **on your own**" | Same; several missions can run at once |
| "What are you working on?" / "Stop the laptop mission" | Status / cancel |
| "**Every morning at 9**, give me the weather and top news" | A saved routine that runs by itself every day |
| "**Every weekday at 6 pm**, summarize what's new on Hacker News" | Weekdays only |
| "**Every 2 hours** check if my website is up" | Repeating check |
| "**Tell me when** the iPhone 16 drops below 60,000 on Amazon" | A watcher: checks every 30 minutes, stays quiet until it's true, tells you, then stops |
| "Set up my morning briefing" | Daily 9 AM briefing: weather, headlines, your notes |
| "Show my routines" / "Stop the bitcoin watcher" | Manage them |

For bigger tasks, the agent writes a plan first and shows it as a **live checklist** under its
reply, ticking off each step as it goes. Reports are saved in `~/RayProjects/reports`, and
routines in `~/.ray/routines.json`. Routines run while Ray is open: add it to Windows startup
(below) to keep them going.

## Hands-free coding with Claude Code

| Say | What happens |
| --- | --- |
| "Tell Claude to make a to-do app" | Asks once, then Claude Code builds it in `~/RayProjects/todo-app` in the background. VS Code opens so you can watch the files appear, and Ray's caption shows what Claude is doing |
| *(when it's finished)* | Ray says "Claude Code finished todo-app..." with a short summary |
| "Tell Claude to add dark mode" | Continues the same project and conversation |
| "Is Claude done?" | Progress report |
| "Push it to GitHub" / "Create a public repo called my-todo" | Asks to confirm, then commits, creates the repo, pushes, and opens it in your browser |
| "Tell Claude to stop" | Stops Claude Code |

One-time setup:

1. Install [Claude Code](https://claude.com/claude-code) and run `claude` once in a terminal to sign in.
2. Install the GitHub CLI and sign in:

```bash
winget install GitHub.cli
```

```bash
gh auth login
```

Claude Code runs without stopping for permission prompts, but only inside the project's own
folder in `RayProjects`, and Ray asks you before it starts a new project and before anything
goes to GitHub.

## Voice not working?

Run the voice test. It checks each piece and tells you what's wrong:

```bash
python pew.py --voice-test
```

It lists your microphones; if Ray is using the wrong one, set `RAY_MIC` to its number
(`setx RAY_MIC 2`, then reopen the terminal). While Ray runs, the caption briefly shows
"Heard: ..." for everything it hears, and `~/.ray/ray.log` records it.

## Start with Windows

```bash
.\.venv\Scripts\python.exe pew.py --install-startup
```

## Command line and tests

```bash
python pew.py play lofi music
python -m pytest tests -q
```

## Project layout

```
pew.py            entry point
ray/commands.py   understands what you say and decides what to do
ray/system.py     opens/closes apps, websites, media and volume keys
ray/youtube.py    live YouTube search (no API key)
ray/local_agent.py agent mode on your GPU (Ollama), picks the best model
ray/agent.py      agent mode with Claude (optional)
ray/tools.py      everything the agents can do: apps, windows, keys, files, web, browser
ray/browser.py    the browser window the agent drives (keeps your logins)
ray/screen.py     reads and controls any app on screen (UI Automation, mouse, keyboard)
ray/claude_code.py runs Claude Code in the background and publishes projects to GitHub
ray/apps.py       installs, updates and removes apps with winget
ray/missions.py   background missions, routines, watchers and reports
ray/agent_core.py live plans and notify_user, shared by both agents
ray/brain.py      local Ollama conversation (offline fallback)
ray/voice.py      "Hey Ray" wake word, chime, text-to-speech
ray/ui.py         the animated interface
```
