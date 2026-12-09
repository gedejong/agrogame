#!/bin/bash
# AgroGame playtest: run the backend and the Godot client from a clean worktree,
# never from the main checkout.
#   .claude/tools/play.sh up         latest origin/main
#   .claude/tools/play.sh up 626     the head of PR #626 (unmerged work)
#   .claude/tools/play.sh down       stop both
#   .claude/tools/play.sh status     what is running, from which commit
set -uo pipefail
ROOT=/Users/edejong/src/agrogame
WT=$ROOT/.worktrees/play-main
LOG=$ROOT/.worktrees/play-logs
PY="$(poetry -C "$ROOT" env info -p)/bin/python"
PORT=8010   # agents use 8000; the play build gets its own port
mkdir -p "$LOG"

stop() {
  for f in api game; do
    [ -f "$LOG/$f.pid" ] && kill "$(cat "$LOG/$f.pid")" 2>/dev/null && echo "stopped $f"
    rm -f "$LOG/$f.pid"
  done
}

status() {
  echo "build: $(git -C "$WT" log -1 --format='%h %s' 2>/dev/null || echo none)"
  for f in api game; do
    if [ -f "$LOG/$f.pid" ] && kill -0 "$(cat "$LOG/$f.pid")" 2>/dev/null; then echo "$f: running (pid $(cat "$LOG/$f.pid"))"; else echo "$f: stopped"; fi
  done
  echo "logs: $LOG/api.log  $LOG/game.log"
}

case "${1:-}" in
  down) stop; exit 0 ;;
  status) status; exit 0 ;;
  up) ;;
  *) sed -n '2,8p' "$0"; exit 1 ;;
esac

stop
git -C "$ROOT" fetch -q origin
if [ -n "${2:-}" ]; then
  git -C "$ROOT" fetch -q origin "pull/$2/head:refs/remotes/origin/pr/$2" || { echo "no PR #$2"; exit 1; }
  REF="origin/pr/$2"
else
  REF=origin/main
fi
if [ -d "$WT" ]; then git -C "$WT" checkout -q -f --detach "$REF"; else git -C "$ROOT" worktree add -q --detach "$WT" "$REF"; fi
echo "build: $(git -C "$WT" log -1 --format='%h %s')"

OWNER=$(lsof -nP -iTCP:$PORT -sTCP:LISTEN -t 2>/dev/null | head -1)
if [ -n "$OWNER" ]; then
  echo "port $PORT is held by pid $OWNER ($(lsof -p "$OWNER" -a -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')); stop it first."
  exit 1
fi

# Local, never-committed settings: scenario menu, no auto-play demo, own port.
printf '[agrogame]\n\ndebug/skip_menu=false\ndebug/auto_soil_view=false\n' > "$WT/game/override.cfg"
sed -i '' "s#localhost:8000#localhost:$PORT#" "$WT/game/scripts/api_client.gd"

(cd "$WT" && nohup "$PY" -m uvicorn agrogame.api.app:create_app --factory --host 127.0.0.1 --port $PORT > "$LOG/api.log" 2>&1 & echo $! > "$LOG/api.pid")
for _ in $(seq 1 30); do curl -sf -m 1 http://localhost:$PORT/openapi.json >/dev/null && break; sleep 1; done
curl -sf -m 1 http://localhost:$PORT/openapi.json >/dev/null || { echo "backend did not start; see $LOG/api.log"; exit 1; }
echo "backend up on :$PORT (API docs: http://localhost:$PORT/docs)"

echo "importing Godot assets (first run takes a while)..."
godot --path "$WT/game" --headless --import > "$LOG/import.log" 2>&1
nohup godot --path "$WT/game" > "$LOG/game.log" 2>&1 & echo $! > "$LOG/game.pid"
echo "client started"
status
