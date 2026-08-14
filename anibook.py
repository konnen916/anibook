#!/usr/bin/env python3
"""
anibook - a terminal hub for anime to WATCH and books to READ.

Discovery is legal & API-based:
  Anime metadata : Jikan / MyAnimeList   (https://jikan.moe)
  Books          : Open Library          (https://openlibrary.org)
  "Where to watch": JustWatch search     (legal streaming availability)

Streaming handoff:
  Actual anime playback is delegated to *ani-cli* (https://github.com/pystardust/ani-cli),
  if it is installed. anibook does NOT scrape video sources itself - it shells out
  to the ani-cli you installed and lets that tool do the streaming.

Local data (watchlist / readlist / settings) lives in ~/.local/share/anibook/.

Usage:
  ./anibook.py                  # interactive hub
  ./anibook.py anime <query>    # jump straight to an anime search
  ./anibook.py book <query>     # jump straight to a book search
  ./anibook.py list             # show your watchlist / readlist
  ./anibook.py stream <query>   # hand off to ani-cli immediately
"""

import json
import os
import shutil
import subprocess
import sys
import textwrap
import urllib.parse
import urllib.request
import webbrowser

# ------------------------------------------------------------------ paths ----
DATA_DIR = os.path.expanduser("~/.local/share/anibook")
LIB_FILE = os.path.join(DATA_DIR, "library.json")
CFG_FILE = os.path.join(DATA_DIR, "config.json")
PROG_FILE = os.path.join(DATA_DIR, "progress.json")
LOCAL_BIN = os.path.expanduser("~/.local/bin")

DEFAULT_CFG = {"translation": "sub", "quality": "best", "player": "auto"}


# ----------------------------------------------------------------- colors ----
class C:
    R = "\033[0m"; B = "\033[1m"; DIM = "\033[2m"
    CYAN = "\033[36m"; MAG = "\033[35m"; YEL = "\033[33m"
    GRN = "\033[32m"; BLU = "\033[34m"; RED = "\033[31m"


if not sys.stdout.isatty():
    for _k in list(vars(C)):
        if not _k.startswith("_"):
            setattr(C, _k, "")


# -------------------------------------------------------------- persistence --
def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return json.loads(json.dumps(default))  # deep copy


def _save(path, obj):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2)


def load_library():
    lib = _load(LIB_FILE, {"anime": [], "books": []})
    lib.setdefault("anime", []); lib.setdefault("books", [])
    return lib


def load_cfg():
    cfg = _load(CFG_FILE, DEFAULT_CFG)
    for k, v in DEFAULT_CFG.items():
        cfg.setdefault(k, v)
    return cfg


# ------------------------------------------------------- continue-watching --
def load_progress():
    """{ key: {title, mal_id, episode, ts} } - most-recent-first when listed."""
    return _load(PROG_FILE, {})


def record_progress(title, episode, mal_id=None):
    import time
    prog = load_progress()
    key = str(mal_id) if mal_id else title.lower()
    prog[key] = {"title": title, "mal_id": mal_id,
                 "episode": int(episode) if str(episode).isdigit() else episode,
                 "ts": time.time()}
    _save(PROG_FILE, prog)


def continue_list():
    prog = load_progress()
    return sorted(prog.values(), key=lambda e: e.get("ts", 0), reverse=True)


# ------------------------------------------------------------- playlists --
PL_FILE = os.path.join(DATA_DIR, "playlists.json")


def load_playlists():
    pl = _load(PL_FILE, {})
    pl.setdefault("Watch Later", [])
    return pl


def playlist_add(name, item):
    pl = load_playlists()
    lst = pl.setdefault(name or "Watch Later", [])
    key = item.get("mal_id") or item.get("title")
    if not any((x.get("mal_id") or x.get("title")) == key for x in lst):
        lst.append(item)
        _save(PL_FILE, pl)


def playlist_remove(name, idx):
    pl = load_playlists()
    if name in pl and 0 <= idx < len(pl[name]):
        pl[name].pop(idx)
        _save(PL_FILE, pl)


def playlist_create(name):
    pl = load_playlists()
    name = (name or "").strip()
    if name and name not in pl:
        pl[name] = []
        _save(PL_FILE, pl)


def playlist_delete(name):
    pl = load_playlists()
    if name in pl and name != "Watch Later":
        del pl[name]
        _save(PL_FILE, pl)


# ------------------------------------------------------------------- http ----
def _get(url, tries=2):
    """GET JSON with a short retry - public APIs here 504 intermittently."""
    last = None
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "anibook/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.load(resp)
        except Exception as e:
            last = e
            if n + 1 < tries:
                import time
                time.sleep(1.0)
    raise last


def _post_json(url, payload, timeout=15):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": "anibook/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _wrap(text, indent="     ", lines=3):
    if not text:
        return f"{indent}{C.DIM}(no description){C.R}"
    out = textwrap.wrap(" ".join(text.split()), width=80 - len(indent))[:lines]
    return "\n".join(f"{indent}{C.DIM}{ln}{C.R}" for ln in out)


def ask(prompt):
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return "\x00"  # sentinel for "abort"


# --------------------------------------------------------------- ani-cli ----
def find_ani_cli():
    return shutil.which("ani-cli") or (
        os.path.join(LOCAL_BIN, "ani-cli")
        if os.path.exists(os.path.join(LOCAL_BIN, "ani-cli")) else None)


def ani_cli_cmd(title, cfg, episode=None, select_first=False, exit_after=False):
    """Build the ani-cli command list (or None if ani-cli is missing)."""
    ani = find_ani_cli()
    if not ani:
        return None
    cmd = [ani]
    player = cfg.get("player", "auto")
    # default player: prefer mpv, fall back to VLC if mpv is absent.
    if player == "vlc" or (player == "auto" and not shutil.which("mpv")):
        cmd.append("--vlc")
    if cfg.get("translation") == "dub":
        cmd.append("--dub")
    if cfg.get("quality") and cfg["quality"] != "best":
        cmd += ["-q", cfg["quality"]]
    if select_first:
        cmd += ["-S", "1"]            # auto-pick top match (non-interactive)
    if exit_after:
        cmd.append("--exit-after-play")
    if episode:
        cmd += ["-e", str(episode)]
    cmd.append(title)
    return cmd


def _ani_env():
    env = dict(os.environ)
    env["PATH"] = LOCAL_BIN + os.pathsep + env.get("PATH", "")
    return env


def stream_with_ani_cli(title, cfg, episode=None, mal_id=None, select_first=False):
    """Delegate playback to ani-cli, blocking (for the terminal hub/TUI).

    select_first=True auto-picks ani-cli's top match (skips its fzf show-picker)
    - used by the GUIs, which already know the exact title.
    """
    cmd = ani_cli_cmd(title, cfg, episode, select_first=select_first)
    if cmd is None:
        print(f"{C.RED}  ani-cli isn't installed.{C.R} Install it from "
              f"{C.BLU}https://github.com/pystardust/ani-cli{C.R}")
        print(f"  {C.DIM}(anibook only does the menu - ani-cli does the streaming){C.R}")
        return False
    print(f"\n{C.GRN}▶ handing off to ani-cli:{C.R} {C.DIM}{' '.join(cmd)}{C.R}\n")
    try:
        subprocess.run(cmd, env=_ani_env())
    except KeyboardInterrupt:
        print(f"\n{C.DIM}stopped.{C.R}")
    if episode:
        record_progress(title, episode, mal_id)
    return True


def stream_detached(title, cfg, episode=None, mal_id=None):
    """Fire-and-forget playback for the web GUI: auto-pick + exit-after-play."""
    cmd = ani_cli_cmd(title, cfg, episode, select_first=True, exit_after=True)
    if cmd is None:
        return False
    subprocess.Popen(cmd, env=_ani_env(),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL)
    if episode:
        record_progress(title, episode, mal_id)
    return True


# ----------------------------------------------------------- play jobs ----
# ani-cli takes a few seconds to find a source and hand the link to the player,
# and it can fail (dead episode, no sources, blocked). The GUIs poll a job so
# they can show "loading" and then a real error instead of pretending it worked.
_JOBS = {}
_JOBS_MAX = 40
_ANSI = None


def _strip_ansi(s):
    global _ANSI
    if _ANSI is None:
        import re
        _ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\r")
    return _ANSI.sub("", s).strip()


def _friendly_error(err_lines, episode):
    """Turn ani-cli's die() output into something worth showing."""
    text = " ".join(err_lines).lower()
    if "no valid sources" in text:
        return f"No working source for episode {episode}. Try another episode."
    if "not released" in text:
        return f"Episode {episode} is not out yet."
    if "no sources found" in text:
        return "No sources for this title in that language."
    if "no results found" in text:
        return "ani-cli could not find this title."
    if "cloudflare" in text:
        return "Blocked by Cloudflare. Try again in a bit."
    if "invalid episode" in text:
        return f"Episode {episode} does not exist for this title."
    if "not found" in text and "program" in text:
        return "Player not found. Install mpv or VLC."
    return _strip_ansi(err_lines[-1]) if err_lines else "Playback failed."


# ------------------------------------------------------ second backend ----
# ani-cli 5.x scrapes a single provider, so a dead episode there is a dead end.
# anipy-cli carries different providers (animehub, anidbapp, ...), so when
# ani-cli finds nothing we retry the same episode through it.
def find_anipy_cli():
    return shutil.which("anipy-cli") or (
        os.path.join(LOCAL_BIN, "anipy-cli")
        if os.path.exists(os.path.join(LOCAL_BIN, "anipy-cli")) else None)


def _player_name(cfg):
    player = cfg.get("player", "auto")
    if player in ("mpv", "vlc"):
        return player
    return "mpv" if shutil.which("mpv") else "vlc"


def anipy_play(title, cfg, episode=None, timeout=150):
    """Play one episode through anipy-cli. Returns (ok, message).

    anipy-cli exits 0 even on failure, so the outcome is read from its output:
    it prints its post-play menu once a stream reached the player.
    """
    exe = find_anipy_cli()
    if not exe:
        return False, "anipy-cli is not installed."
    lang = "dub" if cfg.get("translation") == "dub" else "sub"
    ep = episode or 1
    cmd = [exe, "-s", f"{title}:{ep}:{lang}", "-p", _player_name(cfg)]
    q = cfg.get("quality")
    if q and q != "best":
        cmd += ["-q", str(q)]
    try:
        p = subprocess.Popen(cmd, env=_ani_env(), stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors="replace")
        # "q" dismisses the menu it shows after handing the stream to the player
        out, _ = p.communicate("q\n", timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        return False, "Second source timed out."
    except Exception as e:
        return False, f"Second source failed: {e}"

    text = _strip_ansi(out or "")
    low = text.lower()
    if "enter option" in low or "[q] quit" in low:
        return True, "Playing from the second source (anipy-cli)."
    if "fatal error" in low:
        msg = ""
        for ln in text.splitlines():
            if "fatal error" in ln.lower():
                msg = ln.split(":")[-1].strip()
        return False, msg or "Second source could not play this."
    return False, "No source found for this episode."


def start_play_job(title, cfg, episode=None, mal_id=None):
    """Run ani-cli in the background, tracking whether playback actually starts.

    exit_after_play is deliberately off: it implies --no-detach, which would
    keep the process alive for the whole episode. Detached, ani-cli exits as
    soon as it has handed the stream to the player, so exit status is a real
    answer: 0 = player launched, non-zero = die() message on stderr.
    """
    import threading, time, uuid
    cmd = ani_cli_cmd(title, cfg, episode, select_first=True, exit_after=False)
    job_id = uuid.uuid4().hex[:12]
    if cmd is None:
        _JOBS[job_id] = {"state": "error", "msg": "ani-cli is not installed.",
                         "title": title, "episode": episode, "ts": time.time()}
        return job_id

    _JOBS[job_id] = {"state": "loading", "msg": "Finding a source...",
                     "title": title, "episode": episode, "ts": time.time()}
    if len(_JOBS) > _JOBS_MAX:                     # drop the oldest entries
        for k in sorted(_JOBS, key=lambda k: _JOBS[k]["ts"])[:len(_JOBS) - _JOBS_MAX]:
            _JOBS.pop(k, None)

    def worker():
        job = _JOBS[job_id]
        try:
            p = subprocess.Popen(cmd, env=_ani_env(), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, errors="replace")
            try:
                out, err = p.communicate(timeout=120)
            except subprocess.TimeoutExpired:
                p.kill()
                job.update(state="error", msg="Timed out looking for a source.")
                return
            errs = [ln for ln in (_strip_ansi(x) for x in (err or "").splitlines()) if ln]
            if p.returncode == 0:
                job.update(state="playing",
                           msg=f"Playing in {cfg.get('player', 'your player')}.")
                if episode:
                    record_progress(title, episode, mal_id)
                return

            first_error = _friendly_error(errs, episode)
            if not find_anipy_cli():
                job.update(state="error", msg=first_error)
                return
            job.update(state="loading",
                       msg="ani-cli found no source, trying anipy-cli...")
            ok, msg = anipy_play(title, cfg, episode)
            if ok:
                job.update(state="playing", msg=msg)
                if episode:
                    record_progress(title, episode, mal_id)
            else:
                job.update(state="error",
                           msg=f"{first_error} The second source had nothing either.")
        except Exception as e:
            job.update(state="error", msg=f"Could not start playback: {e}")

    threading.Thread(target=worker, daemon=True).start()
    return job_id


# ------------------------------------------------------- auto update ----
def maybe_auto_update():
    """Kick off update.sh in the background. It throttles itself to once a day.

    Set "auto_update": false in config.json to stop this.
    """
    if not load_cfg().get("auto_update", True):
        return
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "update.sh")
    if not os.path.exists(script):
        return
    try:
        subprocess.Popen(["bash", script], env=_ani_env(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except Exception:
        pass          # updating is never worth breaking startup over


# ------------------------------------------------------- local library ----
# Your own files. No scraping, works offline: point local_dir at a folder,
# each subfolder is a title and the video files inside are its episodes.
VIDEO_EXT = (".mkv", ".mp4", ".avi", ".webm", ".m4v", ".mov", ".ogv", ".ts")


def local_dir():
    d = load_cfg().get("local_dir") or "~/Videos/Anime"
    return os.path.expanduser(d)


def _natural_key(name):
    """Sort ep2 before ep10 instead of alphabetically."""
    import re
    return [int(t) if t.isdigit() else t.lower()
            for t in re.split(r"(\d+)", name)]


def local_library():
    """[{title, path, episodes}] for every folder under local_dir."""
    root = local_dir()
    if not os.path.isdir(root):
        return []
    out = []
    for entry in sorted(os.scandir(root), key=lambda e: e.name.lower()):
        if not entry.is_dir():
            continue
        eps = []
        for dirpath, _dirs, files in os.walk(entry.path):
            for f in files:
                if f.lower().endswith(VIDEO_EXT):
                    eps.append(os.path.join(dirpath, f))
        eps.sort(key=lambda p: _natural_key(os.path.basename(p)))
        if eps:
            out.append({"title": entry.name, "path": entry.path,
                        "episodes": [{"n": i + 1, "name": os.path.basename(p), "file": p}
                                     for i, p in enumerate(eps)]})
    # loose files sitting directly in local_dir become one pseudo-title
    loose = sorted((e.path for e in os.scandir(root)
                    if e.is_file() and e.name.lower().endswith(VIDEO_EXT)),
                   key=lambda p: _natural_key(os.path.basename(p)))
    if loose:
        out.insert(0, {"title": "(loose files)", "path": root,
                       "episodes": [{"n": i + 1, "name": os.path.basename(p), "file": p}
                                    for i, p in enumerate(loose)]})
    return out


def play_local(path, cfg=None):
    """Open a local file in the configured player. Path must live under local_dir."""
    cfg = cfg or load_cfg()
    root = os.path.realpath(local_dir())
    full = os.path.realpath(os.path.expanduser(path))
    if not (full == root or full.startswith(root + os.sep)):
        return False, "That file is outside your local folder."
    if not os.path.isfile(full):
        return False, "File not found."
    player = _player_name(cfg)
    exe = shutil.which(player) or os.path.join(LOCAL_BIN, player)
    if not os.path.exists(exe):
        return False, f"{player} not found."
    cmd = [exe, full] if player == "mpv" else [exe, "--play-and-exit", full]
    try:
        subprocess.Popen(cmd, env=_ani_env(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return False, f"Could not start {player}: {e}"
    return True, f"Playing in {player}."


def play_job_status(job_id):
    j = _JOBS.get(job_id)
    if not j:
        return {"state": "unknown", "msg": ""}
    return {"state": j["state"], "msg": j["msg"], "episode": j.get("episode")}


# ----------------------------------------------------------------- anime ----
# Two independent metadata sources. AniList is primary: Jikan proxies
# MyAnimeList and returns intermittent 504s when MAL is unreachable, which
# silently emptied every search. Jikan stays as the fallback.
ANILIST_URL = "https://graphql.anilist.co"
_ANILIST_Q = """
query ($s: String, $n: Int, $adult: Boolean) {
  Page(perPage: $n) {
    media(search: $s, type: ANIME, sort: SEARCH_MATCH, isAdult: $adult) {
      idMal id
      title { english romaji }
      episodes seasonYear format status averageScore genres
      description(asHtml: false)
      studios(isMain: true) { nodes { name } }
      coverImage { large extraLarge }
    }
  }
}"""

_AL_FORMAT = {"TV": "TV", "TV_SHORT": "TV", "MOVIE": "Movie", "SPECIAL": "Special",
              "OVA": "OVA", "ONA": "ONA", "MUSIC": "Music"}
_AL_STATUS = {"FINISHED": "Finished Airing", "RELEASING": "Currently Airing",
              "NOT_YET_RELEASED": "Not yet aired", "CANCELLED": "Cancelled"}


def _anilist_to_jikan(m):
    """Normalize an AniList media node into the Jikan shape the app expects."""
    img = (m.get("coverImage") or {})
    desc = (m.get("description") or "")
    for tag, rep in (("<br>", " "), ("<br/>", " "), ("<br />", " "),
                     ("<i>", ""), ("</i>", ""), ("<b>", ""), ("</b>", "")):
        desc = desc.replace(tag, rep)
    score = m.get("averageScore")
    return {
        "mal_id": m.get("idMal") or m.get("id"),
        "title": (m.get("title") or {}).get("romaji"),
        "title_english": (m.get("title") or {}).get("english"),
        "score": round(score / 10, 2) if score else None,
        "episodes": m.get("episodes"),
        "year": m.get("seasonYear"),
        "type": _AL_FORMAT.get(m.get("format"), m.get("format")),
        "status": _AL_STATUS.get(m.get("status"), m.get("status")),
        "synopsis": desc.strip(),
        "genres": [{"name": g} for g in (m.get("genres") or [])],
        "studios": [{"name": n["name"]} for n in
                    ((m.get("studios") or {}).get("nodes") or [])],
        "images": {"jpg": {"image_url": img.get("large"),
                           "large_image_url": img.get("extraLarge") or img.get("large")}},
        "url": (f"https://myanimelist.net/anime/{m['idMal']}" if m.get("idMal")
                else f"https://anilist.co/anime/{m.get('id')}"),
        "_src": "anilist",
    }


def search_anime_anilist(query, limit=8, sfw=True):
    payload = {"query": _ANILIST_Q,
               "variables": {"s": query, "n": limit,
                             "adult": None if not sfw else False}}
    data = _post_json(ANILIST_URL, payload)
    media = ((data.get("data") or {}).get("Page") or {}).get("media") or []
    return [_anilist_to_jikan(m) for m in media]


def search_anime_jikan(query, limit=8, sfw=True):
    url = ("https://api.jikan.moe/v4/anime?q=" + urllib.parse.quote(query)
           + f"&limit={limit}&order_by=score&sort=desc" + ("&sfw" if sfw else ""))
    return _get(url).get("data", [])


def search_anime(query, limit=8, sfw=True):
    """Try AniList, then Jikan. Only report failure if both sources are down."""
    errors = []
    for name, fn in (("anilist", search_anime_anilist), ("jikan", search_anime_jikan)):
        try:
            res = fn(query, limit, sfw)
            if res:
                return res
            errors.append(f"{name}: no results")
        except Exception as e:
            errors.append(f"{name}: {e}")
    print(f"{C.RED}  anime search failed ({'; '.join(errors)}){C.R}")
    return []


def anime_title(a):
    return a.get("title_english") or a.get("title") or "?"


def print_anime_row(i, a):
    score = a.get("score")
    eps = a.get("episodes")
    year = a.get("year") or (a.get("aired", {}).get("prop", {})
                             .get("from", {}).get("year"))
    meta = [x for x in (a.get("type"), f"{eps} eps" if eps else None,
                        str(year) if year else None) if x]
    star = f"{C.YEL}★{score}{C.R}" if score else f"{C.DIM}★-{C.R}"
    print(f"  {C.B}{i:>2}.{C.R} {C.CYAN}{anime_title(a)}{C.R}  {star}  "
          f"{C.DIM}{' · '.join(meta)}{C.R}")


def anime_detail(a, lib, cfg):
    title = anime_title(a)
    while True:
        print(f"\n{C.B}{C.MAG}🎬 {title}{C.R}")
        genres = ", ".join(g["name"] for g in a.get("genres", [])[:4])
        if genres:
            print(f"   {C.GRN}{genres}{C.R}")
        print(_wrap(a.get("synopsis"), indent="   ", lines=4))
        print(f"\n   {C.B}[s]{C.R} ▶ stream via ani-cli      "
              f"{C.B}[w]{C.R} 🔎 where to watch (legal)")
        print(f"   {C.B}[a]{C.R} ➕ add to watchlist        "
              f"{C.B}[i]{C.R} ℹ open MyAnimeList page")
        print(f"   {C.B}[b]{C.R} ← back")
        ch = ask(f"\n   {C.GRN}›{C.R} ").lower()
        if ch in ("b", "", "\x00"):
            return
        elif ch == "s":
            ep = ask(f"   episode # (blank = let ani-cli ask): ").strip()
            stream_with_ani_cli(title, cfg, ep if ep.isdigit() else None,
                                a.get("mal_id"))
        elif ch == "w":
            url = "https://www.justwatch.com/us/search?q=" + urllib.parse.quote(title)
            print(f"   {C.BLU}{url}{C.R}")
            _open(url)
        elif ch == "a":
            add_to_watchlist(lib, a)
        elif ch == "i":
            url = a.get("url", "")
            print(f"   {C.BLU}{url}{C.R}")
            _open(url)


def anime_flow(query, lib, cfg):
    results = search_anime(query)
    if not results:
        print(f"{C.DIM}  no anime found for '{query}'{C.R}")
        return
    print(f"\n{C.B}{C.MAG}🎬 anime - '{query}'{C.R}\n")
    for i, a in enumerate(results, 1):
        print_anime_row(i, a)
    sel = ask(f"\n  {C.GRN}pick #{C.R} (or [s]tream all via ani-cli, [b]ack): ").lower()
    if sel in ("b", "", "\x00"):
        return
    if sel == "s":
        stream_with_ani_cli(query, cfg)
        return
    if sel.isdigit() and 1 <= int(sel) <= len(results):
        anime_detail(results[int(sel) - 1], lib, cfg)


# ------------------------------------------------------------------ books ----
def search_books(query, limit=8):
    url = ("https://openlibrary.org/search.json?q=" + urllib.parse.quote(query)
           + f"&limit={limit}&fields=title,author_name,first_publish_year,"
             "edition_count,ia,key,ratings_average,cover_i")
    try:
        return _get(url).get("docs", [])
    except Exception as e:
        print(f"{C.RED}  book search failed: {e}{C.R}")
        return []


def book_flow(query, lib):
    docs = search_books(query)
    if not docs:
        print(f"{C.DIM}  no books found for '{query}'{C.R}")
        return
    print(f"\n{C.B}{C.MAG}📚 books - '{query}'{C.R}\n")
    for i, b in enumerate(docs, 1):
        authors = ", ".join(b.get("author_name", [])[:2]) or "Unknown"
        year = b.get("first_publish_year")
        rating = b.get("ratings_average")
        star = f"{C.YEL}★{rating:.1f}{C.R}" if rating else f"{C.DIM}★-{C.R}"
        free = f"  {C.GRN}📖 free{C.R}" if b.get("ia") else ""
        print(f"  {C.B}{i:>2}.{C.R} {C.CYAN}{b.get('title','?')}{C.R}  {star}  "
              f"{C.DIM}{authors}{(' · ' + str(year)) if year else ''}{C.R}{free}")
    sel = ask(f"\n  {C.GRN}pick #{C.R} ([b]ack): ").lower()
    if not sel.isdigit() or not (1 <= int(sel) <= len(docs)):
        return
    b = docs[int(sel) - 1]
    print(f"\n{C.B}{C.MAG}📚 {b.get('title','?')}{C.R}")
    key = b.get("key", "")
    if b.get("ia"):
        read = f"https://archive.org/details/{b['ia'][0]}"
        print(f"   {C.GRN}📖 read free: {read}{C.R}")
    if key:
        print(f"   {C.BLU}ℹ info: https://openlibrary.org{key}{C.R}")
    print(f"\n   {C.B}[r]{C.R} read now   {C.B}[a]{C.R} add to readlist   {C.B}[b]{C.R} back")
    ch = ask(f"   {C.GRN}›{C.R} ").lower()
    if ch == "r" and b.get("ia"):
        _open(f"https://archive.org/details/{b['ia'][0]}")
    elif ch == "a":
        add_to_readlist(lib, b)


# -------------------------------------------------------------- watchlist ----
def add_to_watchlist(lib, a):
    item = {"title": anime_title(a), "mal_id": a.get("mal_id"),
            "url": a.get("url"), "status": "to-watch"}
    if any(x.get("mal_id") == item["mal_id"] for x in lib["anime"]):
        print(f"   {C.DIM}already on your watchlist.{C.R}")
        return
    lib["anime"].append(item)
    _save(LIB_FILE, lib)
    print(f"   {C.GRN}✓ added '{item['title']}' to watchlist.{C.R}")


def add_to_readlist(lib, b):
    item = {"title": b.get("title"), "key": b.get("key"),
            "ia": (b.get("ia") or [None])[0], "status": "to-read"}
    if any(x.get("key") == item["key"] for x in lib["books"]):
        print(f"   {C.DIM}already on your readlist.{C.R}")
        return
    lib["books"].append(item)
    _save(LIB_FILE, lib)
    print(f"   {C.GRN}✓ added '{item['title']}' to readlist.{C.R}")


def show_library(lib, cfg):
    while True:
        print(f"\n{C.B}{C.MAG}📋 your library{C.R}")
        print(f"\n  {C.B}WATCHLIST{C.R}")
        if not lib["anime"]:
            print(f"    {C.DIM}(empty){C.R}")
        for i, a in enumerate(lib["anime"], 1):
            print(f"    {C.B}{i:>2}.{C.R} {C.CYAN}{a['title']}{C.R} "
                  f"{C.DIM}[{a.get('status','to-watch')}]{C.R}")
        print(f"\n  {C.B}READLIST{C.R}")
        base = len(lib["anime"])
        if not lib["books"]:
            print(f"    {C.DIM}(empty){C.R}")
        for j, b in enumerate(lib["books"], 1):
            print(f"    {C.B}{base + j:>2}.{C.R} {C.CYAN}{b['title']}{C.R} "
                  f"{C.DIM}[{b.get('status','to-read')}]{C.R}")
        print(f"\n  {C.B}[#]{C.R} open/stream item   {C.B}[d #]{C.R} delete   {C.B}[b]{C.R} back")
        raw = ask(f"  {C.GRN}›{C.R} ").lower()
        if raw in ("b", "", "\x00"):
            return
        if raw.startswith("d ") and raw[2:].strip().isdigit():
            n = int(raw[2:]) - 1
            combined = lib["anime"] + lib["books"]
            if 0 <= n < len(combined):
                if n < len(lib["anime"]):
                    lib["anime"].pop(n)
                else:
                    lib["books"].pop(n - len(lib["anime"]))
                _save(LIB_FILE, lib)
                print(f"   {C.GRN}✓ removed.{C.R}")
            continue
        if raw.isdigit():
            n = int(raw) - 1
            if 0 <= n < len(lib["anime"]):
                stream_with_ani_cli(lib["anime"][n]["title"], cfg)
            elif n - len(lib["anime"]) < len(lib["books"]):
                b = lib["books"][n - len(lib["anime"])]
                if b.get("ia"):
                    _open(f"https://archive.org/details/{b['ia']}")
                elif b.get("key"):
                    _open(f"https://openlibrary.org{b['key']}")


# --------------------------------------------------------------- settings ----
def continue_flow(cfg):
    entries = continue_list()
    if not entries:
        print(f"\n{C.DIM}  nothing in progress yet - stream something first.{C.R}")
        return
    print(f"\n{C.B}{C.MAG}⏯ continue watching{C.R}\n")
    for i, e in enumerate(entries, 1):
        print(f"  {C.B}{i:>2}.{C.R} {C.CYAN}{e['title']}{C.R}  "
              f"{C.YEL}ep {e.get('episode','?')}{C.R}")
    sel = ask(f"\n  {C.GRN}resume #{C.R} ([n]ext ep instead of replay, [b]ack): ").lower()
    nxt = False
    if sel.startswith("n"):
        nxt = True
        sel = sel[1:].strip()
    if not sel.isdigit() or not (1 <= int(sel) <= len(entries)):
        return
    e = entries[int(sel) - 1]
    ep = e.get("episode")
    if nxt and isinstance(ep, int):
        ep += 1
    stream_with_ani_cli(e["title"], cfg, ep, e.get("mal_id"))


def settings(cfg):
    while True:
        print(f"\n{C.B}{C.MAG}⚙ settings{C.R}")
        print(f"   {C.B}[1]{C.R} translation : {C.CYAN}{cfg['translation']}{C.R} (sub/dub)")
        print(f"   {C.B}[2]{C.R} quality     : {C.CYAN}{cfg['quality']}{C.R} (best/1080/720/480/360)")
        print(f"   {C.B}[3]{C.R} player      : {C.CYAN}{cfg['player']}{C.R} (auto/mpv/vlc)")
        print(f"   {C.B}[b]{C.R} back")
        ch = ask(f"   {C.GRN}›{C.R} ").lower()
        if ch in ("b", "", "\x00"):
            _save(CFG_FILE, cfg); return
        if ch == "1":
            cfg["translation"] = "dub" if cfg["translation"] == "sub" else "sub"
        elif ch == "2":
            v = ask("   quality (best/1080/720/480/360): ").strip()
            if v in ("best", "1080", "720", "480", "360"):
                cfg["quality"] = v
        elif ch == "3":
            v = ask("   player (auto/mpv/vlc): ").strip().lower()
            if v in ("auto", "mpv", "vlc"):
                cfg["player"] = v
        _save(CFG_FILE, cfg)


# ----------------------------------------------------------------- helpers ----
def _open(url):
    if not url:
        return
    try:
        webbrowser.open(url)
    except Exception:
        pass


def banner():
    ani = find_ani_cli()
    status = (f"{C.GRN}ani-cli ready{C.R}" if ani
              else f"{C.RED}ani-cli not found - streaming disabled{C.R}")
    print(f"{C.B}{C.MAG}╔═ anibook ═╗{C.R}  watch anime · read books   [{status}]")


# -------------------------------------------------------------------- hub ----
def hub():
    lib = load_library()
    cfg = load_cfg()
    banner()
    while True:
        print(f"\n  {C.B}[a]{C.R} 🎬 search anime   {C.B}[k]{C.R} 📚 search books   "
              f"{C.B}[l]{C.R} 📋 library")
        print(f"  {C.B}[c]{C.R} ⏯ continue        {C.B}[s]{C.R} ▶ quick-stream    "
              f"{C.B}[g]{C.R} ⚙ settings  {C.B}[q]{C.R} quit")
        ch = ask(f"\n{C.GRN}anibook ›{C.R} ").lower()
        if ch in ("q", "quit", "exit", "\x00"):
            print(f"{C.DIM}bye! 👋{C.R}"); return
        elif ch == "c":
            continue_flow(cfg)
        elif ch == "a":
            q = ask("  🎬 anime: ")
            if q and q != "\x00":
                anime_flow(q, lib, cfg)
        elif ch == "k":
            q = ask("  📚 book: ")
            if q and q != "\x00":
                book_flow(q, lib)
        elif ch == "l":
            show_library(lib, cfg)
        elif ch == "s":
            q = ask("  ▶ stream what: ")
            if q and q != "\x00":
                stream_with_ani_cli(q, cfg)
        elif ch == "g":
            settings(cfg)


# ------------------------------------------------------------------- main ----
def main():
    args = sys.argv[1:]
    maybe_auto_update()            # background, throttled to once a day
    if not args:
        hub(); return
    cmd, rest = args[0], " ".join(args[1:])
    lib, cfg = load_library(), load_cfg()
    if cmd == "anime" and rest:
        anime_flow(rest, lib, cfg)
    elif cmd in ("book", "books") and rest:
        book_flow(rest, lib)
    elif cmd == "stream" and rest:
        stream_with_ani_cli(rest, cfg)
    elif cmd in ("continue", "c"):
        continue_flow(cfg)
    elif cmd == "list":
        show_library(lib, cfg)
    else:
        hub()


if __name__ == "__main__":
    main()
