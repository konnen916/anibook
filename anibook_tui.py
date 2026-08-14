#!/usr/bin/env python3
"""
anibook_tui - a full terminal GUI (curses) for the anibook hub.

Browse anime to WATCH and books to READ with arrow keys; stream via ani-cli+mpv.
Reuses the data layer in anibook.py (Jikan / Open Library / ani-cli handoff).

Keys:
  Tab            switch panel  (Anime · Books · Library)
  / or i         focus the search box (type, Enter to search, Esc to cancel)
  ↑/↓ or j/k     move selection      PgUp/PgDn  page
  Enter or s     stream anime (mpv)  /  open/read book
  w              where to watch (legal · JustWatch)
  a              add selected to watchlist / readlist
  d              delete (Library panel)
  r              read book (archive.org / Open Library)
  q              quit
"""

import curses
import os
import sys
import textwrap
import urllib.parse
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anibook as A  # data layer: searches, library, ani-cli handoff

PANELS = ["anime", "books", "library", "continue"]
PANEL_LABEL = {"anime": "🎬 Anime", "books": "📚 Books",
               "library": "📋 Library", "continue": "⏯ Continue"}


class App:
    def __init__(self, stdscr):
        self.s = stdscr
        self.panel = "anime"
        self.query = ""
        self.results = []          # current search results (raw dicts)
        self.sel = 0               # selected index
        self.top = 0               # scroll offset
        self.status = "Press '/' to search · Tab to switch panel · q to quit"
        self.lib = A.load_library()
        self.cfg = A.load_cfg()
        self.ani_ready = bool(A.find_ani_cli())

    # ----------------------------------------------------------- colors --
    def init_colors(self):
        self.color = False
        if not curses.has_colors():
            return
        curses.start_color()
        try:
            curses.use_default_colors()
            bg = -1
        except curses.error:
            bg = curses.COLOR_BLACK
        curses.init_pair(1, curses.COLOR_WHITE, curses.COLOR_MAGENTA)  # header
        curses.init_pair(2, curses.COLOR_BLACK, curses.COLOR_CYAN)     # selected
        curses.init_pair(3, curses.COLOR_YELLOW, bg)                   # rating
        curses.init_pair(4, curses.COLOR_CYAN, bg)                     # title
        curses.init_pair(5, curses.COLOR_GREEN, bg)                    # ok/free
        curses.init_pair(6, curses.COLOR_WHITE, curses.COLOR_BLUE)     # status
        self.color = True

    def cp(self, n):
        return curses.color_pair(n) if self.color else curses.A_NORMAL

    # ------------------------------------------------------------ utils --
    def put(self, y, x, text, attr=0):
        h, w = self.s.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return
        try:
            self.s.addnstr(y, x, text, max(0, w - x - 1), attr)
        except curses.error:
            pass

    def fill(self, y, attr):
        h, w = self.s.getmaxyx()
        if 0 <= y < h:
            try:
                self.s.addstr(y, 0, " " * (w - 1), attr)
            except curses.error:
                pass

    # --------------------------------------------------- row formatting --
    def row_text(self, item):
        if self.panel == "anime":
            t = A.anime_title(item)
            sc = item.get("score")
            eps = item.get("episodes")
            yr = item.get("year") or (item.get("aired", {}).get("prop", {})
                                      .get("from", {}).get("year"))
            meta = " · ".join(str(x) for x in (item.get("type"),
                              f"{eps} eps" if eps else None, yr) if x)
            star = f"★{sc}" if sc else "★-"
            return t, star, meta
        if self.panel == "books":
            t = item.get("title", "?")
            au = ", ".join(item.get("author_name", [])[:2]) or "Unknown"
            yr = item.get("first_publish_year")
            rt = item.get("ratings_average")
            star = f"★{rt:.1f}" if rt else "★-"
            free = "  📖 free" if item.get("ia") else ""
            return t, star, f"{au}{(' · ' + str(yr)) if yr else ''}{free}"
        if self.panel == "continue":
            return item.get("title", "?"), f"ep {item.get('episode', '?')}", "↵ resume"
        # library
        t = item.get("title", "?")
        return t, "", f"[{item.get('status', '')}]"

    def current_list(self):
        if self.panel == "library":
            return [{**a, "_kind": "anime"} for a in self.lib["anime"]] + \
                   [{**b, "_kind": "book"} for b in self.lib["books"]]
        if self.panel == "continue":
            return [{**e, "_kind": "continue"} for e in A.continue_list()]
        return self.results

    # --------------------------------------------------------- drawing --
    def draw(self):
        self.s.erase()
        h, w = self.s.getmaxyx()
        # header
        self.fill(0, self.cp(1) | curses.A_BOLD)
        tabs = "  ".join(("[%s]" % PANEL_LABEL[p]) if p == self.panel
                         else (" %s " % PANEL_LABEL[p]) for p in PANELS)
        self.put(0, 1, "anibook", self.cp(1) | curses.A_BOLD)
        self.put(0, 11, tabs, self.cp(1))
        rs = "mpv ready" if self.ani_ready else "ani-cli MISSING"
        self.put(0, max(11, w - len(rs) - 2), rs, self.cp(1) | curses.A_BOLD)

        # search box
        label = "search ▸ " if self.panel != "library" else "library  "
        self.put(1, 1, label, curses.A_BOLD)
        self.put(1, 1 + len(label), self.query or "(type / to search)",
                 curses.A_UNDERLINE if self.panel != "library" else curses.A_DIM)

        # list area
        items = self.current_list()
        list_top = 3
        detail_h = 6
        list_h = max(1, h - list_top - detail_h - 1)
        if self.sel >= len(items):
            self.sel = max(0, len(items) - 1)
        if self.sel < self.top:
            self.top = self.sel
        if self.sel >= self.top + list_h:
            self.top = self.sel - list_h + 1

        if not items:
            self.put(list_top, 2, "(no results - press / and type a title)",
                     curses.A_DIM)
        for i in range(self.top, min(len(items), self.top + list_h)):
            y = list_top + (i - self.top)
            sel = (i == self.sel)
            title, star, meta = self.row_text(items[i])
            if sel:
                self.fill(y, self.cp(2))
            num = f"{i + 1:>2}. "
            self.put(y, 1, num, self.cp(2) if sel else curses.A_DIM)
            x = 1 + len(num)
            self.put(y, x, title, (self.cp(2) | curses.A_BOLD) if sel
                     else (self.cp(4) | curses.A_BOLD))
            x += len(title) + 2
            if star:
                self.put(y, x, star, self.cp(2) if sel else self.cp(3))
                x += len(star) + 2
            self.put(y, x, meta, self.cp(2) if sel else curses.A_DIM)

        # detail pane
        dy = list_top + list_h
        self.put(dy, 0, "─" * (w - 1), curses.A_DIM)
        if items and 0 <= self.sel < len(items):
            self.draw_detail(items[self.sel], dy + 1, detail_h - 2)

        # status / hints
        self.fill(h - 1, self.cp(6))
        hints = self.hints()
        self.put(h - 1, 1, hints, self.cp(6))
        st = self.status[: max(0, w - len(hints) - 4)]
        self.put(h - 1, max(len(hints) + 2, w - len(st) - 2), st, self.cp(6))
        self.s.noutrefresh()
        curses.doupdate()

    def draw_detail(self, item, y, lines):
        h, w = self.s.getmaxyx()
        kind = item.get("_kind") or self.panel
        if kind == "anime" or (self.panel == "anime"):
            title = A.anime_title(item) if "title" in item or "title_english" in item else item.get("title", "?")
            genres = ", ".join(g["name"] for g in item.get("genres", [])[:4])
            if genres:
                self.put(y, 2, genres, self.cp(5))
                y += 1
            syn = item.get("synopsis") or item.get("status") or ""
            for ln in textwrap.wrap(" ".join(syn.split()), w - 4)[:max(1, lines - 1)]:
                self.put(y, 2, ln, curses.A_DIM)
                y += 1
        else:
            title = item.get("title", "?")
            self.put(y, 2, title, self.cp(4) | curses.A_BOLD)
            y += 1
            if item.get("ia"):
                self.put(y, 2, "📖 free full text available (archive.org)", self.cp(5))
            elif item.get("author_name"):
                self.put(y, 2, "by " + ", ".join(item["author_name"][:3]), curses.A_DIM)

    def hints(self):
        if self.panel == "anime":
            return " Enter/s stream  w watch-legal  a +list "
        if self.panel == "books":
            return " Enter/r read  a +list "
        if self.panel == "continue":
            return " Enter resume episode "
        return " Enter open  d delete "

    # ---------------------------------------------------------- actions --
    def search(self):
        if not self.query.strip() or self.panel == "library":
            return
        self.status = f"searching '{self.query}'…"
        self.draw()
        if self.panel == "anime":
            self.results = A.search_anime(self.query, limit=20)
        else:
            self.results = A.search_books(self.query, limit=20)
        self.sel, self.top = 0, 0
        self.status = f"{len(self.results)} result(s) for '{self.query}'"

    def focus_search(self):
        if self.panel == "library":
            return
        curses.curs_set(1)
        curses.echo()
        h, w = self.s.getmaxyx()
        label = "search ▸ "
        self.put(1, 1, label, curses.A_BOLD)
        self.s.move(1, 1 + len(label))
        self.s.clrtoeol()
        self.s.refresh()
        try:
            q = self.s.getstr(1, 1 + len(label), 80).decode("utf-8", "ignore")
        except Exception:
            q = ""
        curses.noecho()
        curses.curs_set(0)
        if q.strip():
            self.query = q.strip()
            self.search()

    def prompt(self, label):
        h, w = self.s.getmaxyx()
        self.fill(h - 1, self.cp(6))
        self.put(h - 1, 1, label, self.cp(6) | curses.A_BOLD)
        self.s.refresh()
        curses.curs_set(1)
        curses.echo()
        try:
            v = self.s.getstr(h - 1, len(label) + 2, 10).decode("utf-8", "ignore")
        except Exception:
            v = ""
        curses.noecho()
        curses.curs_set(0)
        return v.strip()

    def run_external(self, fn):
        curses.endwin()
        try:
            fn()
        finally:
            curses.flushinp()
            self.s.clear()
            self.s.refresh()
            curses.curs_set(0)

    def act(self):
        items = self.current_list()
        if not items or not (0 <= self.sel < len(items)):
            return
        item = items[self.sel]
        if self.panel == "anime":
            n = item.get("episodes")
            label = (f"episode # of {n} (blank = ani-cli's menu): " if n
                     else "episode # (blank = ani-cli's menu): ")
            ep = self.prompt(label)
            ep = ep if ep.isdigit() else None
            title = A.anime_title(item)
            mal = item.get("mal_id")
            self.run_external(lambda: A.stream_with_ani_cli(
                title, self.cfg, ep, mal, select_first=True))
            self.status = f"finished streaming '{title}'"
        elif self.panel == "books":
            self.open_book(item)
        elif self.panel == "continue":
            self.run_external(lambda: A.stream_with_ani_cli(
                item["title"], self.cfg, item.get("episode"),
                item.get("mal_id"), select_first=True))
            self.status = f"resumed '{item['title']}'"
        else:  # library
            if item.get("_kind") == "anime":
                self.run_external(lambda: A.stream_with_ani_cli(item["title"], self.cfg))
            else:
                self.open_book(item)

    def open_book(self, item):
        if item.get("ia"):
            webbrowser.open(f"https://archive.org/details/{item['ia'][0] if isinstance(item['ia'], list) else item['ia']}")
            self.status = "opened free reader in browser"
        elif item.get("key"):
            webbrowser.open(f"https://openlibrary.org{item['key']}")
            self.status = "opened Open Library page"

    def where_to_watch(self):
        if self.panel != "anime":
            return
        items = self.current_list()
        if items:
            t = A.anime_title(items[self.sel])
            webbrowser.open("https://www.justwatch.com/us/search?q=" + urllib.parse.quote(t))
            self.status = f"JustWatch: where to legally watch '{t}'"

    def add(self):
        items = self.current_list()
        if not items:
            return
        item = items[self.sel]
        if self.panel == "anime":
            A.add_to_watchlist(self.lib, item)
            self.status = f"added '{A.anime_title(item)}' to watchlist"
        elif self.panel == "books":
            A.add_to_readlist(self.lib, item)
            self.status = f"added '{item.get('title')}' to readlist"

    def delete(self):
        if self.panel != "library":
            return
        n = self.sel
        na = len(self.lib["anime"])
        if n < na:
            self.lib["anime"].pop(n)
        elif n - na < len(self.lib["books"]):
            self.lib["books"].pop(n - na)
        A._save(A.LIB_FILE, self.lib)
        self.status = "removed from library"

    # ------------------------------------------------------------- loop --
    def loop(self):
        curses.curs_set(0)
        self.init_colors()
        while True:
            self.draw()
            try:
                k = self.s.getch()
            except KeyboardInterrupt:
                break
            items = self.current_list()
            if k in (ord("q"), 27 if False else -999):
                break
            elif k == ord("q"):
                break
            elif k == 9:  # Tab
                self.panel = PANELS[(PANELS.index(self.panel) + 1) % len(PANELS)]
                self.sel = self.top = 0
                if self.panel == "library":
                    self.lib = A.load_library()
            elif k in (ord("/"), ord("i")):
                self.focus_search()
            elif k in (curses.KEY_DOWN, ord("j")):
                self.sel = min(self.sel + 1, max(0, len(items) - 1))
            elif k in (curses.KEY_UP, ord("k")):
                self.sel = max(self.sel - 1, 0)
            elif k == curses.KEY_NPAGE:
                self.sel = min(self.sel + 10, max(0, len(items) - 1))
            elif k == curses.KEY_PPAGE:
                self.sel = max(self.sel - 10, 0)
            elif k in (curses.KEY_ENTER, 10, 13, ord("s")):
                if self.panel == "books" and k == ord("s"):
                    pass
                else:
                    self.act()
            elif k == ord("r") and self.panel in ("books", "library"):
                self.act()
            elif k == ord("w"):
                self.where_to_watch()
            elif k == ord("a"):
                self.add()
            elif k == ord("d"):
                self.delete()


def main():
    if not sys.stdout.isatty():
        print("anibook_tui needs an interactive terminal. "
              "Run it directly:  python3 anibook_tui.py")
        return
    A.maybe_auto_update()          # background, throttled to once a day
    curses.wrapper(lambda scr: App(scr).loop())


if __name__ == "__main__":
    main()
