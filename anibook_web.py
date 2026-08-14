#!/usr/bin/env python3
"""
anibook_web - a graphical (browser) GUI for the anibook hub.

Why a browser instead of Tkinter? This box has no python3-tk / Pillow / pip,
so a desktop window with poster thumbnails isn't installable. A tiny local
web app needs zero extra packages: your browser loads the JPEG posters
straight from MyAnimeList / Open Library, and clicking ▶ launches the episode
in your video player on the desktop (via ani-cli).

Runs entirely on localhost. Stdlib only.

    python3 anibook_web.py            # opens http://127.0.0.1:8765 in your browser
"""

import json
import mimetypes
import os
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import anibook as A

PORT = int(os.environ.get("ANIBOOK_PORT", "8765"))
DIST = os.path.join(HERE, "anibook-app", "dist")   # built React app

PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>anibook</title>
<style>
:root{--bg:#0e0f1a;--card:#1a1b2e;--card2:#22243d;--ink:#e8e8f0;--dim:#9aa0c0;
      --acc:#c264fe;--acc2:#56d3ff;--ok:#46d369;--star:#ffd34d;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
     font-family:system-ui,Segoe UI,Roboto,sans-serif}
header{position:sticky;top:0;background:linear-gradient(90deg,#1a1030,#10131f);
       padding:14px 20px;border-bottom:1px solid #2a2c48;z-index:5}
.brand{font-weight:800;font-size:20px;letter-spacing:.5px}
.brand .pop{background:linear-gradient(90deg,var(--acc),var(--acc2));
     -webkit-background-clip:text;background-clip:text;color:transparent}
.bar{display:flex;gap:10px;margin-top:10px;flex-wrap:wrap;align-items:center}
.tab{padding:7px 14px;border-radius:999px;background:var(--card);cursor:pointer;
     border:1px solid #2a2c48;font-size:14px;user-select:none}
.tab.on{background:var(--acc);border-color:var(--acc);color:#13030f;font-weight:700}
input[type=text]{flex:1;min-width:200px;padding:9px 14px;border-radius:10px;
     background:var(--card);border:1px solid #2a2c48;color:var(--ink);font-size:15px}
button{font-family:inherit}
.go{padding:9px 16px;border-radius:10px;border:0;background:var(--acc2);
    color:#062231;font-weight:700;cursor:pointer}
#status{color:var(--dim);font-size:13px;margin:10px 20px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));
      gap:16px;padding:18px 20px 60px}
.card{background:var(--card);border:1px solid #2a2c48;border-radius:14px;
      overflow:hidden;display:flex;flex-direction:column;transition:.15s;
      box-shadow:0 2px 10px #0006}
.card:hover{transform:translateY(-3px);border-color:var(--acc)}
.poster{width:100%;aspect-ratio:2/3;object-fit:cover;background:var(--card2)}
.meta{padding:10px 12px;display:flex;flex-direction:column;gap:6px;flex:1}
.ttl{font-weight:700;font-size:14px;line-height:1.25}
.sub{color:var(--dim);font-size:12px}
.star{color:var(--star);font-weight:700}
.row{display:flex;gap:6px;align-items:center;margin-top:auto}
.row input{width:54px;padding:5px;border-radius:8px;background:var(--card2);
   border:1px solid #2a2c48;color:var(--ink);text-align:center}
.play{flex:1;padding:7px;border-radius:8px;border:0;background:var(--ok);
   color:#03210e;font-weight:700;cursor:pointer}
.read{flex:1;text-align:center;padding:7px;border-radius:8px;background:var(--acc2);
   color:#062231;font-weight:700;text-decoration:none;cursor:pointer}
.add{padding:7px 9px;border-radius:8px;border:1px solid #2a2c48;background:var(--card2);
   color:var(--ink);cursor:pointer}
.toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);
   background:var(--acc);color:#13030f;padding:11px 18px;border-radius:10px;
   font-weight:700;box-shadow:0 6px 24px #0008;opacity:0;transition:.25s;pointer-events:none}
.toast.show{opacity:1}
.empty{color:var(--dim);padding:40px 20px;text-align:center}
</style></head><body>
<header>
  <div class="brand"><span class="pop">anibook</span> - watch anime · read books</div>
  <div class="bar">
    <div class="tab on" data-t="anime">🎬 Anime</div>
    <div class="tab" data-t="books">📚 Books</div>
    <div class="tab" data-t="continue">⏯ Continue</div>
    <input id="q" type="text" placeholder="search a title… (Enter)">
    <button class="go" id="goBtn">Search</button>
  </div>
</header>
<div id="status">Pick a tab and search. Clicking ▶ Play opens the episode in your video player.</div>
<div class="grid" id="grid"></div>
<div class="toast" id="toast"></div>
<script>
let tab="anime";
const grid=document.getElementById("grid"), status=document.getElementById("status"),
      q=document.getElementById("q"), toastEl=document.getElementById("toast");
document.querySelectorAll(".tab").forEach(t=>t.onclick=()=>{
  document.querySelectorAll(".tab").forEach(x=>x.classList.remove("on"));
  t.classList.add("on"); tab=t.dataset.t;
  if(tab==="continue"){loadContinue();} else {grid.innerHTML="";status.textContent="Search "+tab+".";}
});
function toast(m){toastEl.textContent=m;toastEl.classList.add("show");
  setTimeout(()=>toastEl.classList.remove("show"),2600);}
function esc(s){return (s||"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}

async function play(title,ep,mal){
  toast("▶ Launching ep "+ep+" - your player opens in a few seconds…");
  const r=await fetch("/api/play?"+new URLSearchParams({title,ep,mal:mal||""}));
  const j=await r.json();
  if(!j.ok) toast("⚠ "+(j.msg||"could not launch"));
}
async function add(kind,payload){
  await fetch("/api/add?"+new URLSearchParams({kind,...payload}));
  toast("✓ added to "+(kind==="anime"?"watchlist":"readlist"));
}

function animeCard(a){
  const d=document.createElement("div");d.className="card";
  d.innerHTML=`<img class="poster" loading="lazy" src="${esc(a.image)}" onerror="this.style.opacity=.25">
   <div class="meta"><div class="ttl">${esc(a.title)}</div>
   <div class="sub"><span class="star">★${a.score||"-"}</span> · ${esc(a.type||"")} · ${a.episodes||"?"} eps · ${a.year||""}</div>
   <div class="row"><input type="number" min="1" value="1" title="episode">
     <button class="play">▶ Play</button>
     <button class="add" title="add to watchlist">+</button></div></div>`;
  d.querySelector(".play").onclick=()=>play(a.title,d.querySelector("input").value||1,a.mal_id);
  d.querySelector(".add").onclick=()=>add("anime",{title:a.title,mal:a.mal_id||"",url:a.url||""});
  return d;
}
function bookCard(b){
  const d=document.createElement("div");d.className="card";
  const read=b.ia?`https://archive.org/details/${b.ia}`:(b.key?`https://openlibrary.org${b.key}`:"#");
  d.innerHTML=`<img class="poster" loading="lazy" src="${esc(b.cover||"")}" onerror="this.style.opacity=.25">
   <div class="meta"><div class="ttl">${esc(b.title)}</div>
   <div class="sub"><span class="star">★${b.rating||"-"}</span> · ${esc(b.author||"")} ${b.year?("· "+b.year):""} ${b.ia?"· 📖 free":""}</div>
   <div class="row"><a class="read" href="${read}" target="_blank">📖 Read</a>
     <button class="add" title="add to readlist">+</button></div></div>`;
  d.querySelector(".add").onclick=()=>add("book",{title:b.title,key:b.key||"",ia:b.ia||""});
  return d;
}
function continueCard(e){
  const d=document.createElement("div");d.className="card";
  d.innerHTML=`<div class="poster" style="display:flex;align-items:center;justify-content:center;font-size:42px">⏯</div>
   <div class="meta"><div class="ttl">${esc(e.title)}</div>
   <div class="sub">last watched: ep ${e.episode}</div>
   <div class="row"><button class="play" style="background:var(--star)">▶ Replay ${e.episode}</button>
     <button class="play">▶ Next ${(+e.episode)+1}</button></div></div>`;
  const [rep,nxt]=d.querySelectorAll(".play");
  rep.onclick=()=>play(e.title,e.episode,e.mal_id);
  nxt.onclick=()=>play(e.title,(+e.episode)+1,e.mal_id);
  return d;
}

async function search(){
  if(tab==="continue"){return loadContinue();}
  const term=q.value.trim(); if(!term)return;
  status.textContent="Searching “"+term+"”…"; grid.innerHTML="";
  const r=await fetch("/api/search?"+new URLSearchParams({type:tab,q:term}));
  const j=await r.json();
  status.textContent=j.items.length+" result(s) for “"+term+"”";
  if(!j.items.length){grid.innerHTML='<div class="empty">no results</div>';return;}
  j.items.forEach(it=>grid.appendChild(tab==="anime"?animeCard(it):bookCard(it)));
}
async function loadContinue(){
  status.textContent="Your in-progress anime"; grid.innerHTML="";
  const r=await fetch("/api/continue"); const j=await r.json();
  if(!j.items.length){grid.innerHTML='<div class="empty">nothing in progress yet - play something first</div>';return;}
  j.items.forEach(e=>grid.appendChild(continueCard(e)));
}
document.getElementById("goBtn").onclick=search;
q.addEventListener("keydown",e=>{if(e.key==="Enter")search();});
q.focus();
</script></body></html>"""


def anime_payload(a):
    jpg = a.get("images", {}).get("jpg", {}) or {}
    img = jpg.get("large_image_url") or jpg.get("image_url", "")
    yr = a.get("year") or (a.get("aired", {}).get("prop", {}).get("from", {}).get("year"))
    return {"title": A.anime_title(a), "score": a.get("score"),
            "episodes": a.get("episodes"), "year": yr, "type": a.get("type"),
            "image": img, "mal_id": a.get("mal_id"), "url": a.get("url"),
            "synopsis": a.get("synopsis") or "",
            "genres": [g["name"] for g in a.get("genres", [])[:4]],
            "studio": (a.get("studios") or [{}])[0].get("name", ""),
            "status": a.get("status", "")}


_AL_RECS = """
query ($mal: Int) {
  Media(idMal: $mal, type: ANIME) {
    recommendations(perPage: 8, sort: RATING_DESC) {
      nodes { mediaRecommendation { idMal id title { english romaji }
              coverImage { large } } }
    }
  }
}"""


def recommendations(mal_id):
    """AniList first (Jikan 504s when MyAnimeList is unreachable)."""
    if not str(mal_id).isdigit():
        return []
    try:
        d = A._post_json(A.ANILIST_URL, {"query": _AL_RECS,
                                         "variables": {"mal": int(mal_id)}})
        nodes = (((d.get("data") or {}).get("Media") or {})
                 .get("recommendations") or {}).get("nodes") or []
        out = []
        for n in nodes:
            m = n.get("mediaRecommendation") or {}
            t = (m.get("title") or {})
            if t.get("english") or t.get("romaji"):
                out.append({"title": t.get("english") or t.get("romaji"),
                            "mal_id": m.get("idMal") or m.get("id"),
                            "image": (m.get("coverImage") or {}).get("large", "")})
        if out:
            return out
    except Exception:
        pass
    try:
        data = A._get(f"https://api.jikan.moe/v4/anime/{mal_id}/recommendations").get("data", [])[:8]
    except Exception:
        return []
    out = []
    for x in data:
        e = x.get("entry", {})
        img = (e.get("images", {}).get("jpg", {}) or {}).get("image_url", "")
        out.append({"title": e.get("title"), "mal_id": e.get("mal_id"), "image": img})
    return out


def book_payload(b):
    cov = (f"https://covers.openlibrary.org/b/id/{b['cover_i']}-M.jpg"
           if b.get("cover_i") else "")
    return {"title": b.get("title"),
            "author": ", ".join(b.get("author_name", [])[:2]) or "Unknown",
            "year": b.get("first_publish_year"), "rating":
            round(b["ratings_average"], 1) if b.get("ratings_average") else None,
            "cover": cov, "ia": (b.get("ia") or [None])[0], "key": b.get("key")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):       # quiet console
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, path):
        rel = path[len("/app"):].lstrip("/") or "index.html"
        full = os.path.normpath(os.path.join(DIST, rel))
        if not full.startswith(DIST):                 # path-traversal guard
            return self._json({"error": "bad path"}, 403)
        if not os.path.isfile(full):
            full = os.path.join(DIST, "index.html")   # SPA fallback
        if not os.path.isfile(full):
            return self._json({"error": "app not built - run npm run build"}, 404)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        g = lambda k, d="": (qs.get(k, [d])[0])
        if u.path in ("/", "/index.html"):
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/search":
            t, term = g("type", "anime"), g("q")
            if t == "anime":
                sfw = g("nsfw") != "1"
                items = [anime_payload(a) for a in A.search_anime(term, 24, sfw=sfw)]
            else:
                items = [book_payload(b) for b in A.search_books(term, 24)]
            self._json({"items": items})
        elif u.path == "/api/recommend":
            items = recommendations(g("mal"))
            self._json({"items": items})
        elif u.path == "/api/playlists":
            pl = A.load_playlists()
            self._json({"lists": [{"name": k, "count": len(v)} for k, v in pl.items()]})
        elif u.path == "/api/playlist":
            pl = A.load_playlists()
            self._json({"items": pl.get(g("name"), [])})
        elif u.path == "/api/playlist_add":
            A.playlist_add(g("name"), {"title": g("title"),
                "mal_id": int(g("mal")) if g("mal").isdigit() else None,
                "image": g("image"), "episode": g("ep") or None})
            self._json({"ok": True})
        elif u.path == "/api/playlist_remove":
            A.playlist_remove(g("name"), int(g("i")) if g("i").isdigit() else -1)
            self._json({"ok": True})
        elif u.path == "/api/playlist_create":
            A.playlist_create(g("name")); self._json({"ok": True})
        elif u.path == "/api/playlist_delete":
            A.playlist_delete(g("name")); self._json({"ok": True})
        elif u.path == "/api/play":
            title, ep = g("title"), g("ep")
            mal = g("mal") or None
            job = A.start_play_job(title, A.load_cfg(),
                                   ep if str(ep).isdigit() else None, mal)
            self._json({"ok": True, "id": job})
        elif u.path == "/api/play_status":
            self._json(A.play_job_status(g("id")))
        elif u.path == "/api/local":
            self._json({"dir": A.local_dir(), "items": A.local_library()})
        elif u.path == "/api/local_play":
            ok, msg = A.play_local(g("file"))
            self._json({"ok": ok, "msg": msg})
        elif u.path == "/api/continue":
            self._json({"items": A.continue_list()})
        elif u.path == "/api/status":
            cfg = A.load_cfg()
            self._json({"ani": bool(A.find_ani_cli()),
                        "player": cfg.get("player", "auto")})
        elif u.path == "/api/library":
            lib = A.load_library()
            self._json({"anime": lib["anime"], "books": lib["books"]})
        elif u.path == "/api/remove":
            kind, idx = g("kind"), g("i")
            lib = A.load_library()
            arr = lib["anime"] if kind == "anime" else lib["books"]
            if idx.isdigit() and 0 <= int(idx) < len(arr):
                arr.pop(int(idx))
                A._save(A.LIB_FILE, lib)
            self._json({"ok": True})
        elif u.path == "/app" or u.path.startswith("/app/"):
            self.serve_static(u.path)
        elif u.path == "/api/add":
            kind = g("kind")
            lib = A.load_library()
            if kind == "anime":
                A.add_to_watchlist(lib, {"title": g("title"),
                                         "mal_id": g("mal"), "url": g("url")})
            else:
                A.add_to_readlist(lib, {"title": g("title"), "key": g("key"),
                                        "ia": [g("ia")] if g("ia") else []})
            self._json({"ok": True})
        else:
            self._json({"error": "not found"}, 404)


def main():
    A.maybe_auto_update()          # background, throttled to once a day
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    ready = "ready ✓" if A.find_ani_cli() else "ani-cli MISSING (streaming off)"
    print(f"anibook web GUI → {url}   [{ready}]")
    print("Ctrl-C to stop.")
    if not os.environ.get("ANIBOOK_NO_BROWSER"):
        threading.Timer(0.6, lambda: webbrowser.open(url + "/app/")).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye! 👋")
        srv.shutdown()


if __name__ == "__main__":
    main()
