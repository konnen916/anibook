# anibook

Search anime and books, play the files you already own, remember where you stopped.

Four frontends, one Python data layer, zero dependencies outside the standard library.
Yes, one of them is Electron. Use `anibook-web` if that offends you, it is the same
interface without the 300 MB.

```
anibook-app  ->  Electron window, shows up in your app menu
anibook-web  ->  same UI in your browser, no node, no bloat
anibook-gui  ->  curses, for when you are already in the terminal
anibook      ->  plain numbered menu, for when curses is too much
```

## What it actually does

- **Finds things.** Anime metadata from AniList, books from Open Library. No account, no
  API key, no telemetry, nothing to sign up for.
- **Plays your own files.** Point it at a folder and get a browsable library with episodes
  sorted the way a human sorts them, so `ep2` comes before `ep10` instead of after it.
- **Remembers.** Continue watching works across all four frontends because they share one
  state file, not four.
- **Opens books.** Straight to a free readable copy on archive.org or Open Library.

## Install

Needs Python 3. That is the whole list for three of the four frontends.

```bash
git clone https://github.com/konnen916/anibook.git
cd anibook
python3 anibook_web.py
```

Debian and derivatives, if you want it on your PATH properly:

```bash
sudo dpkg -i anibook_0.1.0_all.deb
```

Only if you want the Electron window:

```bash
cd anibook-app && npm install && npm run build
cd .. && ./anibook-app.sh
```

## Your library

`~/.local/share/anibook/config.json` has `local_dir`. Defaults to `~/Videos/Anime`.

```
~/Videos/Anime/
  Cowboy Bebop/
    Season 1/
      episode 1.mkv
      episode 2.mkv
  Mushishi/
    01.mp4
```

One folder per title. Files can sit anywhere inside it, season subfolders and all. Loose
files at the top of a folder get grouped as `(loose files)`.

`play_local()` refuses any path that resolves outside `local_dir`, so naming a series
`../../.ssh` gets you a shrug and nothing else.

## Optional playback backends

anibook can hand a title to an external command line player if you have one installed. It
does not bundle, download or ship any of them, and it does not fetch video itself. With
nothing configured, the local library and everything else still work fine.

Set the source in `config.json`. The handoff is a subprocess call that returns a job id,
so look at `start_play_job()` if you want to point it somewhere else.

## License

MIT. Do whatever you want with it.
