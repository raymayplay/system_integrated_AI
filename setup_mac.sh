#!/bin/bash
# One-step setup for Ray on macOS. Run it from Terminal:  ./setup_mac.sh
set -e
cd "$(dirname "$0")"
echo "=== Setting up Ray for macOS ==="

# 1. Homebrew (package manager): also used by Ray to install apps for you
if ! command -v brew >/dev/null 2>&1; then
  echo "Installing Homebrew (it may ask for your Mac password)..."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
fi
if [ -x /opt/homebrew/bin/brew ]; then eval "$(/opt/homebrew/bin/brew shellenv)"; elif [ -x /usr/local/bin/brew ]; then eval "$(/usr/local/bin/brew shellenv)"; fi

# 2. PortAudio: needed for the microphone
brew list portaudio >/dev/null 2>&1 || brew install portaudio

# 3. Python 3.12: a conda environment called "ray" if you use Anaconda/Miniconda, otherwise a .venv
if command -v conda >/dev/null 2>&1; then
  if ! conda env list | grep -qE '^ray[[:space:]]'; then
    conda create -n ray python=3.12 -y
  fi
  PY="$(conda run -n ray python -c 'import sys; print(sys.executable)')"
else
  brew list python@3.12 >/dev/null 2>&1 || brew install python@3.12
  brew list python-tk@3.12 >/dev/null 2>&1 || brew install python-tk@3.12
  [ -x .venv/bin/python ] || "$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
  PY="$PWD/.venv/bin/python"
fi
echo "Using Python: $PY"

# 4. Ray's packages
"$PY" -m pip install --upgrade pip
"$PY" -m pip install -r requirements.txt

# 5. A browser for agent mode: your Chrome or Edge, or Playwright's Chromium if you have neither
if [ ! -d "/Applications/Google Chrome.app" ] && [ ! -d "/Applications/Microsoft Edge.app" ]; then
  "$PY" -m playwright install chromium
fi

# 6. Remember this Python so launch_ray.command can start Ray with a double-click
mkdir -p "$HOME/.ray"
echo "$PY" > "$HOME/.ray/python.txt"
chmod +x launch_ray.command

# 7. Local AI
if command -v ollama >/dev/null 2>&1; then
  echo "Ollama found. Download a model with:  ollama pull qwen3:8b"
else
  echo "Next: install Ollama from https://ollama.com/download, open it, then run:  ollama pull qwen3:8b"
fi

echo ""
echo "Done! Start Ray by double-clicking launch_ray.command (or: $PY pew.py)."
echo "The first time, allow Terminal to use the Microphone, Accessibility and Screen Recording when macOS asks."
