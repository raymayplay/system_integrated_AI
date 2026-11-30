#!/bin/bash
# Double-click this in Finder to start Ray on a Mac.
cd "$(dirname "$0")"
SAVED=""
[ -f "$HOME/.ray/python.txt" ] && SAVED="$(cat "$HOME/.ray/python.txt")"
for PY in "$SAVED" "$PWD/.venv/bin/python" \
          "$HOME/miniconda3/envs/ray/bin/python" "$HOME/anaconda3/envs/ray/bin/python" \
          "/opt/homebrew/Caskroom/miniconda/base/envs/ray/bin/python" \
          "/opt/miniconda3/envs/ray/bin/python" "/opt/anaconda3/envs/ray/bin/python"; do
  if [ -n "$PY" ] && [ -x "$PY" ]; then
    exec "$PY" pew.py "$@"
  fi
done
echo "Couldn't find Ray's Python environment. Run ./setup_mac.sh in Terminal first."
read -n 1 -s -r -p "Press any key to close."
