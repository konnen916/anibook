#!/usr/bin/env python3
"""
search.py - a terminal search for anime to watch and books to read.

No external dependencies (Python stdlib only).
  Anime data: Jikan API (MyAnimeList)  -> https://jikan.moe
  Book data:  Open Library API         -> https://openlibrary.org

Usage:
  ./search.py                      # interactive mode (just start typing)
  ./search.py anime cowboy bebop   # one-shot anime search
  ./search.py book the hobbit      # one-shot book search
  ./search.py both akira           # search both at once
  ./search.py anime -n 10 bleach   # show up to 10 results
"""

import argparse
import json
import sys
import textwrap
import urllib.parse
import urllib.request

# ---------------------------------------------------------------- colors ----
class C:
    R = "\033[0m"      # reset
    B = "\033[1m"      # bold
    DIM = "\033[2m"
    CYAN = "\033[36m"
    MAG = "\033[35m"
    YEL = "\033[33m"
    GRN = "\033[32m"
    BLU = "\033[34m"
    RED = "\033[31m"


if not sys.stdout.isatty():  # strip colors when piped to a file/pager
    for _k in list(vars(C)):
        if not _k.startswith("_"):
            setattr(C, _k, "")


# ------------------------------------------------------------------ http ----
def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "search.py/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)


def _wrap(text, indent="     "):
    if not text:
        return f"{indent}{C.DIM}(no description){C.R}"
    text = " ".join(text.split())
    lines = textwrap.wrap(text, width=78 - len(indent))[:3]
    return "\n".join(f"{indent}{C.DIM}{ln}{C.R}" for ln in lines)


# ----------------------------------------------------------------- anime ----
def search_anime(query, limit):
    url = ("https://api.jikan.moe/v4/anime?q="
           + urllib.parse.quote(query)
           + f"&limit={limit}&order_by=score&sort=desc&sfw")
    try:
        data = _get(url).get("data", [])
    except Exception as e:
        print(f"{C.RED}  ! anime search failed: {e}{C.R}")
        return

    if not data:
        print(f"{C.DIM}  no anime found for '{query}'{C.R}")
        return

    print(f"\n{C.B}{C.MAG}🎬 ANIME - '{query}'{C.R}\n")
    for i, a in enumerate(data, 1):
        title = a.get("title_english") or a.get("title") or "?"
        score = a.get("score")
        eps = a.get("episodes")
        year = a.get("year") or (a.get("aired", {}).get("prop", {})
                                  .get("from", {}).get("year"))
        kind = a.get("type") or ""
        genres = ", ".join(g["name"] for g in a.get("genres", [])[:3])

        meta = []
        if kind:
            meta.append(kind)
        if eps:
            meta.append(f"{eps} eps")
        if year:
            meta.append(str(year))
        meta_s = f"  {C.DIM}·{C.R}  ".join(meta)
        star = f"{C.YEL}★ {score}{C.R}" if score else f"{C.DIM}★ -{C.R}"

        print(f"  {C.B}{i}. {C.CYAN}{title}{C.R}   {star}")
        if meta_s:
            print(f"     {meta_s}")
        if genres:
            print(f"     {C.GRN}{genres}{C.R}")
        print(_wrap(a.get("synopsis")))
        print(f"     {C.BLU}▶ watch/info: {a.get('url')}{C.R}\n")


# ------------------------------------------------------------------ books ----
def search_books(query, limit):
    url = ("https://openlibrary.org/search.json?q="
           + urllib.parse.quote(query)
           + f"&limit={limit}"
           + "&fields=title,author_name,first_publish_year,edition_count,"
             "ia,key,ratings_average")
    try:
        docs = _get(url).get("docs", [])
    except Exception as e:
        print(f"{C.RED}  ! book search failed: {e}{C.R}")
        return

    if not docs:
        print(f"{C.DIM}  no books found for '{query}'{C.R}")
        return

    print(f"\n{C.B}{C.MAG}📚 BOOKS - '{query}'{C.R}\n")
    for i, b in enumerate(docs, 1):
        title = b.get("title", "?")
        authors = ", ".join(b.get("author_name", [])[:2]) or "Unknown author"
        year = b.get("first_publish_year")
        rating = b.get("ratings_average")
        editions = b.get("edition_count")

        meta = [authors]
        if year:
            meta.append(str(year))
        if editions:
            meta.append(f"{editions} editions")
        meta_s = f"  {C.DIM}·{C.R}  ".join(meta)
        star = f"{C.YEL}★ {rating:.1f}{C.R}" if rating else ""

        print(f"  {C.B}{i}. {C.CYAN}{title}{C.R}   {star}")
        print(f"     {meta_s}")

        key = b.get("key", "")
        info_url = f"https://openlibrary.org{key}" if key else ""
        # A free, full-text readable copy exists when "ia" is present.
        if b.get("ia"):
            read_url = f"https://archive.org/details/{b['ia'][0]}"
            print(f"     {C.GRN}📖 read free: {read_url}{C.R}")
        if info_url:
            print(f"     {C.BLU}ℹ info: {info_url}{C.R}")
        print()


# ----------------------------------------------------------------- driver ----
def run(kind, query, limit):
    query = query.strip()
    if not query:
        return
    if kind in ("anime", "both"):
        search_anime(query, limit)
    if kind in ("book", "books", "both"):
        search_books(query, limit)


def interactive(limit):
    print(f"{C.B}{C.MAG}🔎 anime & book search{C.R}  "
          f"{C.DIM}(type to search, Ctrl-C to quit){C.R}")
    print(f"{C.DIM}prefix with 'anime ' or 'book ' to narrow; "
          f"otherwise both are searched.{C.R}")
    while True:
        try:
            raw = input(f"\n{C.GRN}search ›{C.R} ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{C.DIM}bye! 👋{C.R}")
            return
        if not raw:
            continue
        if raw.lower() in ("q", "quit", "exit"):
            print(f"{C.DIM}bye! 👋{C.R}")
            return
        kind = "both"
        low = raw.lower()
        if low.startswith("anime "):
            kind, raw = "anime", raw[6:]
        elif low.startswith("book "):
            kind, raw = "book", raw[5:]
        elif low.startswith("books "):
            kind, raw = "book", raw[6:]
        run(kind, raw, limit)


def main():
    p = argparse.ArgumentParser(
        description="Search anime to watch and books to read, from the terminal.")
    p.add_argument("kind", nargs="?", default=None,
                   choices=["anime", "book", "books", "both"],
                   help="what to search (default: interactive mode)")
    p.add_argument("query", nargs="*", help="search terms")
    p.add_argument("-n", "--limit", type=int, default=5,
                   help="max results per source (default 5)")
    args = p.parse_args()

    if args.kind is None:
        interactive(args.limit)
    elif not args.query:
        # e.g. "./search.py anime" with no terms -> interactive, pre-scoped
        print(f"{C.DIM}no search terms given - dropping into interactive mode{C.R}")
        interactive(args.limit)
    else:
        run(args.kind, " ".join(args.query), args.limit)


if __name__ == "__main__":
    main()
