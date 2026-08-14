#!/bin/bash
# Update the tools anibook depends on.
#
# ani-cli goes stale the moment the sites it scrapes change, and a stale copy
# reports "no valid sources" for every episode, which looks exactly like the app
# being broken. This keeps it current.
#
#   ./update.sh          update if the last check was over a day ago
#   ./update.sh --force  update now
#   ./update.sh --check  only report versions, change nothing
export PATH="$HOME/.local/bin:$PATH"
BIN="$HOME/.local/bin"
STATE="$HOME/.local/share/anibook"
STAMP="$STATE/last_update"
LOG="$STATE/update.log"
MAX_AGE=86400          # once a day
mkdir -p "$STATE"

say() {
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M')" "$*" \
        | sed -E 's/\x1b\[[0-9;]*[a-zA-Z]//g' | tee -a "$LOG"
}

if [ "$1" = "--check" ]; then
    printf 'ani-cli   %s\n' "$(ani-cli --version 2>/dev/null || echo 'not installed')"
    printf 'anipy-cli %s\n' "$(anipy-cli -v 2>/dev/null | head -1 || echo 'not installed')"
    [ -f "$STAMP" ] && printf 'last update check: %s\n' "$(date -r "$STAMP" '+%Y-%m-%d %H:%M')"
    exit 0
fi

if [ "$1" != "--force" ] && [ -f "$STAMP" ]; then
    age=$(( $(date +%s) - $(date -r "$STAMP" +%s) ))
    [ "$age" -lt "$MAX_AGE" ] && exit 0
fi
touch "$STAMP"        # stamp first, so a failing network does not retry in a loop

# ---- ani-cli: self-update, roll back if the new copy will not run ----------
if [ -x "$BIN/ani-cli" ]; then
    before=$(ani-cli --version 2>/dev/null)
    cp "$BIN/ani-cli" "$BIN/.ani-cli.prev"
    out=$(ani-cli -U 2>&1)
    after=$(ani-cli --version 2>/dev/null)
    if [ -z "$after" ]; then
        mv "$BIN/.ani-cli.prev" "$BIN/ani-cli"; chmod +x "$BIN/ani-cli"
        if ani-cli --version >/dev/null 2>&1; then
            say "ani-cli update failed, rolled back to ${before:-previous copy}"
        else
            # neither the new nor the old copy runs: pull a clean one
            say "ani-cli broken after update, re-downloading"
            if curl -sL --max-time 60 \
                "https://raw.githubusercontent.com/pystardust/ani-cli/master/ani-cli" \
                -o "$BIN/.ani-cli.new" && [ -s "$BIN/.ani-cli.new" ]; then
                mv "$BIN/.ani-cli.new" "$BIN/ani-cli"; chmod +x "$BIN/ani-cli"
                say "ani-cli reinstalled: $(ani-cli --version 2>/dev/null || echo 'still broken')"
            else
                rm -f "$BIN/.ani-cli.new"
                say "ani-cli re-download failed, fix it manually"
            fi
        fi
    elif [ "$before" != "$after" ]; then
        say "ani-cli $before -> $after"
        rm -f "$BIN/.ani-cli.prev"
    else
        rm -f "$BIN/.ani-cli.prev"
        # quiet when there was nothing to do; only log real trouble
        printf '%s\n' "$out" | grep -qiE "up to date|latest version" \
            || say "ani-cli: $(printf '%s' "$out" | tr '\n' ' ')"
    fi
fi

# ---- anipy-cli: uv handles it ---------------------------------------------
if command -v uv >/dev/null && command -v anipy-cli >/dev/null; then
    before=$(anipy-cli -v 2>/dev/null | head -1)
    uv tool upgrade anipy-cli >/dev/null 2>&1
    after=$(anipy-cli -v 2>/dev/null | head -1)
    [ "$before" != "$after" ] && say "anipy-cli $before -> $after"
fi

exit 0
