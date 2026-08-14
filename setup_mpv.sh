#!/bin/bash
# Resumable download + extract + wrapper for a no-sudo mpv (AppImage),
# bypassing AppImageLauncher. Logs everything; safe to re-run.
set -u
URL="https://github.com/pkgforge-dev/mpv-AppImage/releases/download/v0.41.0%402026-06-01_1780331443/mpv-v0.41.0-anylinux-x86_64.AppImage"
BIN="$HOME/.local/bin"
DEST="$BIN/mpv.AppImage"
WANT=49482420
mkdir -p "$BIN"

echo "### phase 1: download (resume until $WANT bytes)"
for i in $(seq 1 30); do
  cur=$(stat -c %s "$DEST" 2>/dev/null || echo 0)
  if [ "$cur" -ge "$WANT" ]; then echo "have full file ($cur bytes)"; break; fi
  echo "attempt $i: have $cur / $WANT bytes, resuming..."
  curl -sL -C - --max-time 120 "$URL" -o "$DEST"
done
cur=$(stat -c %s "$DEST" 2>/dev/null || echo 0)
if [ "$cur" -lt "$WANT" ]; then echo "FAILED: incomplete ($cur/$WANT)"; exit 1; fi
echo "download OK: $cur bytes"

echo "### phase 2: extract (bypassing AppImageLauncher)"
chmod +x "$DEST"
cd "$BIN" || exit 1
rm -rf squashfs-root
APPIMAGELAUNCHER_DISABLE=1 "$DEST" --appimage-extract >/tmp/mpv_extract.log 2>&1
if [ ! -x "$BIN/squashfs-root/AppRun" ]; then
  echo "runtime extract failed; trying offset+unsquashfs"
  off=$(APPIMAGELAUNCHER_DISABLE=1 "$DEST" --appimage-offset 2>/dev/null)
  if [ -n "$off" ] && command -v unsquashfs >/dev/null; then
    unsquashfs -o "$off" -d "$BIN/squashfs-root" "$DEST" >>/tmp/mpv_extract.log 2>&1
  fi
fi
if [ ! -x "$BIN/squashfs-root/AppRun" ]; then echo "FAILED: extraction"; tail -5 /tmp/mpv_extract.log; exit 1; fi
echo "extracted -> $BIN/squashfs-root/AppRun"

echo "### phase 3: install mpv wrapper"
cat > "$BIN/mpv" <<'WRAP'
#!/bin/sh
# no-sudo mpv: run the extracted AppImage payload directly
exec "$HOME/.local/bin/squashfs-root/AppRun" "$@"
WRAP
chmod +x "$BIN/mpv"

echo "### phase 4: test"
"$BIN/mpv" --version 2>&1 | head -3
echo "### ALL DONE"
