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

### Agent mode examples

| Say | What happens |
| --- | --- |
| "What's the weather in Mumbai this weekend?" | Live web search, spoken answer |
| "Find Python developer jobs in Pune on LinkedIn and apply to the best one" | Opens LinkedIn in Ray's browser, fills the form, **asks before submitting** |
| "Book a table for two at an Italian place near me tonight" | Searches, picks options, **asks before booking** |
| "Write a Python script that renames my photos by date" | Writes it to `~/RayProjects` and opens it in VS Code |
| "Ask Claude Code to build me a to-do app" | Opens Claude Code in a terminal with the task |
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
| `RAY_THINK` | `0` | `1` lets local models think before answering: smarter, slower |
| `RAY_CONTEXT` | `16384` | How much the local model can keep in mind (bigger uses more VRAM) |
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
ray/brain.py      local Ollama conversation (offline fallback)
ray/voice.py      "Hey Ray" wake word, chime, text-to-speech
ray/ui.py         the animated interface
```
