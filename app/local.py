"""Sal-Kal on your own computer.

One program serves the app on http://localhost:<port>, runs the setup wizard in the browser (/setup) and keeps the
prices current. It runs the downloader, the indexer, store locations and deals for the stores near your own places
only: the full national set is ~70 GB of files a day, the stores around one address a few hundred MB.
The installers (deploy/local/install.sh for macOS and Linux, install.ps1 for Windows) put everything in one folder:
  macOS    ~/Library/Application Support/Sal-Kal
  Windows  %LOCALAPPDATA%\\Sal-Kal
  Linux    ~/.local/share/sal-kal
which holds bin/ (uv), python/, venv/, app/ (this repository), data/ (prices, carts, settings, log) and browsers/
(Chromium, which some chains' portals need). Nothing is written outside it except the shortcuts and the
start-at-login entry, and `uninstall` removes those too.
Commands: python -m app.local serve | open | install | stop | uninstall [--keep-data] | fetch <types> [regex]
"""
import json
from datetime import datetime, timedelta
import logging
import logging.handlers
import math
import os
import platform
import re
import shutil
import socket
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent          # the copy of the repository (ROOT/app)
ROOT = Path(os.environ.get("SAL_HOME") or APP_DIR.parent)
DATA = ROOT / "data"
DUMPS = DATA / "dumps"
BROWSERS = ROOT / "browsers"
CONFIG = DATA / "local.json"
PIDFILE = DATA / "runner.pid"
LOGFILE = DATA / "sal-kal.log"
SYSTEM = {"Darwin": "mac", "Windows": "windows"}.get(platform.system(), "linux")
NAME = "Sal-Kal"
LABEL = "com.sal-kal.local"          # launchd label / systemd unit stem
PORTS = range(8080, 8100)
STORES_EVERY_H = 24                  # the store lists
MAX_KM = 40                          # the largest area downloaded around a place, whatever the app's distance says
MARGIN_KM = 2                        # beyond your distance: a store placed at its town centre may be a little off
NO_WINDOW = 0x08000000 if SYSTEM == "windows" else 0   # CREATE_NO_WINDOW: no console flashing up on Windows

os.environ.setdefault("BASKET_DB", str(DATA / "basket.db"))
os.environ.setdefault("DUMPS_PATH", str(DUMPS))
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(BROWSERS))
os.environ["SAL_LOCAL"] = "1"

log = logging.getLogger("sal-kal")
_cfg_lock = threading.Lock()
DEFAULTS = {"port": 8080, "lan": False, "autostart": False, "phase": "welcome", "last_run": 0, "last_stores": 0,
            "browser": False, "covered": [], "version": 1}


# ---------------------------------------------------------------- settings (data/local.json)
def load():
    try:
        return {**DEFAULTS, **json.loads(CONFIG.read_text(encoding="utf-8")), "lan": False, "autostart": False}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(**kw):
    with _cfg_lock:
        cfg = {**load(), **kw, "lan": False, "autostart": False}
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, CONFIG)
        return cfg


def url(cfg=None, path=""):
    return f"http://localhost:{(cfg or load())['port']}{path}"


def lan_url(cfg=None):
    cfg = cfg or load()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))   # nothing is sent: this only asks which address the LAN route uses
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        return None
    return f"http://{ip}:{cfg['port']}"


def _logging():
    DATA.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(LOGFILE, maxBytes=5_000_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)


# ---------------------------------------------------------------- the update pipeline
_child_lock = threading.Lock()
_child = None
_exiting = threading.Event()
_http_server = None


class UpdateCancelled(Exception):
    pass


def _kill_tree(p):
    if p.poll() is not None:
        return
    if SYSTEM == "windows":
        r = subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           creationflags=NO_WINDOW, timeout=30)
        if r.returncode and p.poll() is None:
            raise RuntimeError("Could not stop update process tree")
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _py(*args, timeout, on_line=None):
    """Runs `python <args>` from the app folder, its output into the log. Returns (exit code, last lines)."""
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    global _child
    with _child_lock:
        if _exiting.is_set():
            raise UpdateCancelled()
        p = subprocess.Popen([sys.executable, *args], cwd=APP_DIR, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                             errors="replace", creationflags=NO_WINDOW, start_new_session=SYSTEM != "windows")
        _child = p
    def timeout_kill():
        try:
            _kill_tree(p)
        except Exception:
            log.exception("update timeout: could not stop process tree")
    tail, killer = [], threading.Timer(timeout, timeout_kill)
    killer.daemon = True
    killer.start()
    try:
        for line in p.stdout:
            line = line.rstrip()
            if line and " DEBUG " not in line:
                log.info("%s: %s", args[1] if args[0] == "-m" else args[0], line[:400])
                tail = (tail + [line])[-20:]
                if on_line:
                    on_line(line)
        code = p.wait()
        if _exiting.is_set():
            raise UpdateCancelled()
        return code, tail
    finally:
        killer.cancel()
        with _child_lock:
            if _child is p:
                _child = None


_tl = threading.local()


def _con():
    """One connection per thread (connect() checks the schema each time: not something to repeat every 30 s)."""
    c = getattr(_tl, "con", None)
    if c is None:
        from . import db as dbmod
        c = _tl.con = dbmod.connect()
    return c


def _household():
    """The household's prefs (local mode: everyone is account 1) and whether it finished the first-run setup."""
    try:
        r = _con().execute("SELECT prefs, onboarded FROM u.users WHERE id=1").fetchone()
    except Exception:
        return {}, False
    if not r:
        return {}, False
    try:
        p = json.loads(r[0] or "{}")
    except ValueError:
        p = {}
    return p, bool(r[1])


def _places(p):
    pl = p.get("places")
    if isinstance(pl, list) and pl:
        return [x for x in pl if isinstance(x, dict) and "lat" in x]
    return [p[k] for k in ("home", "work") if isinstance(p.get(k), dict) and "lat" in p[k]]


def _seg_km(lat, lon, a, b):
    """Distance from a point to the straight segment a-b, in km (flat-earth: fine at city scale)."""
    k = 111.32 * math.cos(math.radians(lat))
    px, py = lon * k, lat * 110.57
    ax, ay, bx, by = a["lon"] * k, a["lat"] * 110.57, b["lon"] * k, b["lat"] * 110.57
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def wanted_stores(con=None):
    """Every branch the app may price for you: within your distance (+ a margin) of any of your places, and along the
    way between two of them. [(chain_id, store_id)]."""
    from . import geo
    con = con or _con()
    p, _ = _household()
    places = _places(p)
    if not places:
        return []
    km = p.get("max_km")
    r = min(float(km) if isinstance(km, (int, float)) and km > 0 else MAX_KM, MAX_KM) + MARGIN_KM
    by = {x.get("id"): x for x in places}
    a, b = by.get(p.get("from")) or places[0], by.get(p.get("to"))
    route = p.get("area") == "route" and b is not None and b is not a
    detour = float(p.get("detour_km") or 1) + MARGIN_KM
    from . import branch_review, shopping_area
    reviews = branch_review.all_reviews(con)
    polygon = shopping_area.active(p)
    if polygon is not None:
        located = geo.located(con)
        return sorted((row["chain_id"], row["store_id"]) for row in con.execute("SELECT * FROM stores")
                      if branch_review.kind(row, reviews.get((row["chain_id"], row["store_id"]))) == "shop"
                      and shopping_area.includes(polygon, located.get((row["chain_id"], row["store_id"])),
                          (located.get((row["chain_id"], row["store_id"])) or (None,None,None))[2] == "exact"))
    out = []
    for sk, (lat, lon) in geo.store_coords(con).items():
        if reviews.get(sk, {}).get('status') in ('closed', 'hidden'):
            continue
        if any(geo.km(lat, lon, x["lat"], x["lon"]) <= r for x in places) or (route and _seg_km(lat, lon, a, b) <= detour):
            out.append(sk)
    return sorted(out)


def _regex(stores, day=None):
    """The downloader's file-name filter for these stores' full price and deal files."""
    by = {}
    for chain, store in stores:
        by.setdefault(chain, set()).add(int(store))
    alts = [f"{c}-(?:\\d+-)?0*(?:{'|'.join(str(s) for s in sorted(ids))})-" for c, ids in sorted(by.items())]
    return f"(?i)(?:price|promo)full(?:{'|'.join(alts)})" + (f"{day}(?:[-_]?[0-9]{{4,6}})?(?=\\.|$)" if day else "")


def _missing_regex(missing, day):
    """Match only the missing file types for their respective stores."""
    parts = []
    for kind in ("pricefull", "promofull"):
        stores = [(c, n) for k, c, n in missing if k == kind]
        if stores:
            parts.append(_regex(stores, day).removeprefix("(?i)").replace("(?:price|promo)full", kind, 1))
    return "(?i)(?:" + "|".join(parts) + ")" if parts else r"(?!)"


def _expected(want):
    return {(kind, c, n) for c, n in want for kind in ("pricefull", "promofull")}


def _price_result(con, day, want, got, failed=False):
    expected = _expected(want)
    missing = expected - got
    names = {(r[0], r[1]): (r[2], r[3]) for r in con.execute("SELECT chain_id, store_id, name, city FROM stores")}
    chains = dict((r[0], r[1]) for r in con.execute("SELECT chain_id, name_he FROM chains"))
    return {"day": day, "finished": int(time.time()), "status": "error" if failed else "partial" if missing else "complete",
            "current": len(expected & got), "expected": len(expected),
            "missing": [{"kind": k, "chain": c, "store": n, "chain_name": chains.get(c) or c,
                         "name": names.get((c, n), (None, None))[0], "city": names.get((c, n), (None, None))[1]}
                        for k, c, n in sorted(missing)]}


class Pipeline:
    """One worker, no timer: a user request is the only trigger for bulk updates."""

    def __init__(self):
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.progress = {}
        self.running = False
        self.job = None
        self.thread = None

    def state(self):
        with self.lock:
            return dict(self.progress)

    def _set(self, **kw):
        with self.lock:
            self.progress.update(kw)

    def start(self):
        self.thread = threading.Thread(target=self._loop, name="sal-kal-updates", daemon=True)
        self.thread.start()

    def request(self, job="all"):
        with self.lock:
            if self.running or _exiting.is_set():
                return False
            self.running = True
            self.job = job
            self.progress = {"step": "queued", "started": int(time.time())}
            self.wake.set()
            return True

    def _loop(self):
        while not _exiting.is_set():
            self.wake.wait()
            self.wake.clear()
            if _exiting.is_set():
                break
            with self.lock:
                job = self.job
            try:
                self._tick(job)
            except UpdateCancelled:
                self._set(step=None, cancelled=True)
            except Exception as e:
                log.exception("update failed")
                self._set(step=None, error=str(e)[:300])
            finally:
                with self.lock:
                    self.running = False
                    self.job = None
                    self.progress["step"] = None
                    self.progress.setdefault("finished", int(time.time()))

    def _tick(self, job):
        if job == "benefits":
            self.benefits()
            return
        cfg = load()
        if shutil.disk_usage(ROOT).free < 5_000_000_000:
            raise RuntimeError("Less than 5000 MB free; update not started")
        if cfg["phase"] in ("welcome", "installing"):
            save(phase="installing")
            self.first_steps()
        ph = load()["phase"]
        if ph == "area":
            p, onboarded = _household()
            if not onboarded or not _places(p):
                self._set(needs_area=True)
                return
            save(phase="prices")
            ph = "prices"
        if ph in ("prices", "ready"):
            self.update(first=ph == "prices")
            self.benefits()

    def benefits(self):
        self._step("benefits")
        code, _ = _py("-m", "app.local", "benefits", timeout=300)
        if code:
            raise RuntimeError("credit refresh failed")

    # -- steps
    def _step(self, name, total=None):
        self._set(step=name, done=0, total=total, error=None, started=int(time.time()))

    def first_steps(self):
        self._set(error=None, warning=None)
        cfg = load()
        if not cfg["browser"]:
            self._step("browser")
            code, tail = _py("-m", "playwright", "install", "--only-shell", "chromium", timeout=1800)
            if code == 0:
                save(browser=True)
            else:  # only a few chains' portals need it: carry on without them
                log.warning("Chromium install failed: %s", tail[-3:])
                self._set(warning="browser")
        self.stores()
        self._step("map")
        save(phase="area" if not _household()[1] else "prices")
        self._set(step=None)

    def stores(self):
        from . import geo
        self._prune()
        self._step("stores", total=self._chains())
        t0 = time.time()
        stop = threading.Event()
        threading.Thread(target=self._count_store_files, args=(t0, stop), daemon=True).start()
        try:
            _py("-m", "app.local", "fetch", "STORE_FILE", timeout=45 * 60)
        finally:
            stop.set()
        self._index()
        con = _con()
        n = con.execute("SELECT count(*) FROM stores").fetchone()[0]
        if not n:
            raise RuntimeError("no-stores")
        self._step("map")
        seed(con)
        _py("-m", "app.geo", "--budget", "150", timeout=15 * 60)   # stores the shipped list doesn't have
        save(last_stores=int(time.time()))

    def update(self, first=False):
        if time.time() - load()["last_stores"] > STORES_EVERY_H * 3600:
            self.stores()
        want = wanted_stores()
        if not want:
            if first:
                save(phase="area")
            self._set(needs_area=True)
            return
        day = time.strftime("%Y%m%d")
        self._step("prices", total=2 * len(want))
        self._prune()
        want_set = set(want)
        got_before = self._today_files(day, want_set)
        self._set(done=len(got_before), day=day)
        cfg = load()
        previous = cfg.get("price_result") or {}
        retry = previous.get("day") == day and previous.get("status") in ("partial", "error")
        if not previous and cfg.get("update_day") == day:
            retry = (cfg.get("current_files") or 0) < (cfg.get("expected_files") or 0)
        missing = _expected(want_set) - got_before
        self._set(retry_missing=retry)
        code = 0
        if not retry or missing:
            stop = threading.Event()
            watcher = threading.Thread(target=self._count_price_files, args=(day, want_set, stop), daemon=True)
            watcher.start()
            try:
                regex = _missing_regex(missing, day) if retry else _regex(want, day)
                code, _ = _py("-m", "app.local", "fetch", "PRICE_FULL_FILE,PROMO_FULL_FILE", regex, day, timeout=2 * 3600)
            finally:
                stop.set()
                watcher.join(timeout=5)
        try:
            self._index()
        except Exception:
            result = _price_result(_con(), day, want_set, self._today_indexed(day, want_set), failed=True)
            save(price_result=result, update_day=day, expected_files=result["expected"], current_files=result["current"])
            raise
        got = self._today_indexed(day, want_set)
        result = _price_result(_con(), day, want_set, got, failed=bool(code))
        complete = [(c, n) for c, n in want if ("pricefull", c, n) in got and ("promofull", c, n) in got]
        save(price_result=result, update_day=day, expected_files=result["expected"], current_files=result["current"],
             covered=[list(x) for x in complete])
        log.info("price update %s: %d/%d; missing=%s", result["status"], result["current"], result["expected"],
                 [(x["kind"], x["chain"], x["store"]) for x in result["missing"]])
        if code:
            raise RuntimeError("price download failed; available files indexed")
        self._step("deals")
        for args, timeout in [(("-m", "app.deals"), 30 * 60), (("-m", "app.geo", "--budget", "100"), 10 * 60)]:
            code, _ = _py(*args, timeout=timeout)
            if code:
                raise RuntimeError("post-processing failed; indexed prices retained")
        self._step("storage")
        self._maintain_storage()
        save(last_run=int(time.time()), **({"phase": "ready"} if first else {}))
        self._set(step=None, stores=len(want), current_files=len(got), expected_files=2 * len(want), day=day)

    def _maintain_storage(self):
        """Bound derived market history; do not touch user.db or pending downloads."""
        from .images import prune_photo_cache
        prune_photo_cache()
        con = _con()
        cutoff = int((datetime.now() - timedelta(days=30)).strftime("%Y%m%d"))
        with con:
            # Keep the price in effect at the start of the retained period. Do not
            # resurrect ended series, or overwrite an actual change on the boundary.
            con.execute("""INSERT OR IGNORE INTO price_history(key,chain_id,day,mn,mx,n)
                SELECT h.key,h.chain_id,?,h.mn,h.mx,h.n FROM price_history h
                JOIN (SELECT key,chain_id,max(day) AS day FROM price_history WHERE day<? GROUP BY key,chain_id) old
                ON h.key=old.key AND h.chain_id=old.chain_id AND h.day=old.day WHERE h.mn IS NOT NULL""", (cutoff, cutoff))
            con.execute("DELETE FROM price_history WHERE day<?", (cutoff,))
            con.execute("DELETE FROM price_moves WHERE day<?", (cutoff,))
            con.execute("UPDATE settings SET value=? WHERE key='history_since' AND CAST(value AS INTEGER)<?", (str(cutoff), cutoff))
        pages = con.execute("PRAGMA main.freelist_count").fetchone()[0]
        page_size = con.execute("PRAGMA main.page_size").fetchone()[0]
        # VACUUM needs temporary space; only reclaim a meaningful amount.
        if pages * page_size >= 50_000_000 and shutil.disk_usage(ROOT).free > 2 * _size(DATA / "basket.db") + 5_000_000_000:
            try:
                con.execute("VACUUM main")
                con.execute("PRAGMA main.wal_checkpoint(TRUNCATE)")
            except Exception:
                log.exception("optional database compaction failed")

    def _index(self):
        self._step("index")
        stop = threading.Event()

        def watch():
            while not stop.wait(2):
                try:
                    r = _con().execute("SELECT value FROM settings WHERE key='index_status'").fetchone()
                    s = json.loads(r[0]) if r else {}
                    self._set(done=s.get("processed") or 0, total=s.get("total"))
                except Exception:
                    pass
        threading.Thread(target=watch, daemon=True).start()
        t0 = time.time()
        try:
            code, _ = _py("-m", "app.indexer", "--dumps", str(DUMPS), timeout=3 * 3600)
        finally:
            stop.set()
        if code != 0:
            raise RuntimeError("indexing failed; downloaded files retained")
        status = _con().execute("SELECT value FROM settings WHERE key='index_status'").fetchone()
        if not status or json.loads(status[0]).get("error") or json.loads(status[0]).get("running"):
            raise RuntimeError("Indexing reported errors; downloaded files retained")
        self._delete_files(before=t0)

    def _chains(self):
        code, tail = _py("-m", "app.local", "chains", timeout=120)
        try:
            return int(tail[-1])
        except (IndexError, ValueError):
            return None

    def _files(self, since):
        from .indexer import parse_filename
        for dirpath, dirs, files in os.walk(DUMPS):
            dirs[:] = [d for d in dirs if d != "status"]
            for f in files:
                try:
                    if os.path.getmtime(os.path.join(dirpath, f)) >= since - 1:
                        yield dirpath, parse_filename(f)
                except OSError:
                    pass

    def _count_store_files(self, since, stop):
        while not stop.wait(3):
            self._set(done=len({d for d, f in self._files(since) if f and f["kind"] == "stores"}))

    def _today_indexed(self, day, want):
        got = set()
        for row in _con().execute("SELECT chain_id, store_id, price_full_ts, promo_full_ts FROM stores"):
            chain, store = row[0], row[1]
            if (chain, store) in want:
                for kind, ts in zip(("pricefull", "promofull"), row[2:]):
                    if ts and str(ts).startswith(day):
                        got.add((kind, chain, store))
        return got

    def _today_files(self, day, want):
        got = self._today_indexed(day, want)
        for _, f in self._files(0):
            if f and f["ts"] and str(f["ts"]).startswith(day) and f["kind"] in ("pricefull", "promofull") and (f["chain"], f["store"]) in want:
                got.add((f["kind"], f["chain"], f["store"]))
        return got

    def _count_price_files(self, day, want, stop):
        while not stop.wait(3):
            self._set(done=len(self._today_files(day, want)))

    def _prune(self):
        # Never discard unindexed downloads merely because they are old: the scraper's
        # verified-download cache could otherwise prevent recovery on the next run.
        row = _con().execute("SELECT value FROM settings WHERE key='index_status'").fetchone()
        previous = json.loads(row[0]) if row else {}
        if not previous.get("error") and not previous.get("running"):
            self._delete_files(before=time.time())
        trim = APP_DIR / "deploy" / "trim-status.py"
        if trim.exists():
            _py(str(trim), str(DATA), timeout=600)

    def _delete_files(self, before):
        indexed = {os.path.normcase(os.path.abspath(r[0])): r[1] for r in _con().execute("SELECT path, size FROM files")}
        for dirpath, dirs, files in os.walk(DUMPS):
            dirs[:] = [d for d in dirs if d != "status"]
            for f in files:
                p = os.path.join(dirpath, f)
                try:
                    if os.path.getmtime(p) < before and indexed.get(os.path.normcase(os.path.abspath(p))) == os.path.getsize(p):
                        os.remove(p)
                except OSError:
                    pass


def seed(con):
    """Store locations shipped with the app (app/data/store-points.json, from OpenStreetMap via Nominatim): a new
    install places nearly every branch at once instead of an hour of lookups at Nominatim's 1 a second."""
    f = APP_DIR / "app" / "data" / "store-points.json"
    try:
        rows = json.loads(f.read_text(encoding="utf-8"))["points"]
    except (OSError, ValueError, KeyError):
        return 0
    now = int(time.time())
    con.executemany("INSERT OR IGNORE INTO geocache VALUES(?,?,?,?)", [(q, lat, lon, now) for q, lat, lon in rows])
    con.commit()
    return len(rows)


pipeline = Pipeline()


# ---------------------------------------------------------------- the setup page's API
CHECK = ["https://prices.shufersal.co.il/", "https://url.publishedprices.co.il/login", "https://laibcatalog.co.il/",
         "https://prices.super-pharm.co.il/", "https://shop.hazi-hinam.co.il/"]


def _reach(u):
    req = urllib.request.Request(u, method="GET", headers={"User-Agent": "Mozilla/5.0 (Sal-Kal setup check)"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status < 400
    except urllib.error.HTTPError as e:
        return e.code not in (403, 451) and e.code < 500
    except Exception:
        return False


def check():
    """Can this computer reach the chains' price portals? Some only answer Israeli addresses."""
    res = {}
    threads = [threading.Thread(target=lambda u=u: res.__setitem__(u, _reach(u))) for u in CHECK]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    ok = sum(1 for v in res.values() if v)
    return {"ok": ok, "of": len(CHECK)}


_disk_lock = threading.Lock()
_disk_cache = None
_disk_at = 0


def _size(path):
    """Logical file sizes; never follow symlinks or Windows junctions."""
    try:
        st = path.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
            return 0
        if stat.S_ISREG(st.st_mode):
            return st.st_size
        if stat.S_ISDIR(st.st_mode):
            return sum(_size(p) for p in path.iterdir())
    except OSError:
        pass
    return 0


def _storage_rows(path, known=None):
    try:
        known = known or {}
        if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
            return []
        return [{"name": p.name, "path": str(p), "bytes": known[p] if p in known else _size(p)}
                for p in sorted(path.iterdir())]
    except OSError:
        return []


def _disk():
    global _disk_cache, _disk_at
    with _disk_lock:
        if _disk_cache is not None and time.monotonic() - _disk_at < 15:
            return _disk_cache
        data_rows = _storage_rows(DATA)
        data_size = sum(r["bytes"] for r in data_rows)
        rows = _storage_rows(ROOT, known={DATA: data_size})
        try:
            free = shutil.disk_usage(ROOT).free
        except OSError:
            free = None
        _disk_cache = {"used": data_size, "free": free, "total": sum(r["bytes"] for r in rows),
                       "root": str(ROOT), "data": str(DATA), "folders": rows, "files": data_rows,
                       "measured": int(time.time())}
        _disk_at = time.monotonic()
        return _disk_cache


def public_state():
    cfg = load()
    return {"phase": cfg["phase"]}


def state():
    from . import images, network_activity
    cfg = load()
    p, onboarded = _household()
    try:
        c = _con()
        stores = c.execute("SELECT count(*) FROM stores").fetchone()[0]
        products = c.execute("SELECT count(*) FROM products").fetchone()[0]
    except Exception:
        stores = products = 0
    with pipeline.lock:
        progress, running = dict(pipeline.progress), pipeline.running
    return {"phase": cfg["phase"], "progress": progress, "running": running,
            "url": url(cfg), "lan": cfg["lan"], "lan_url": lan_url(cfg) if cfg["lan"] else None,
            "autostart": cfg["autostart"], "os": SYSTEM, "folder": str(ROOT), "onboarded": onboarded,
            "places": len(_places(p)), "covered": len(cfg["covered"]), "stores": stores, "products": products,
            "last_run": cfg["last_run"], "next_run": None,
            "price_result": cfg.get("price_result"), "update_day": cfg.get("update_day"), "current_files": cfg.get("current_files"), "expected_files": cfg.get("expected_files"),
            "closing": _exiting.is_set(), "disk": _disk(),
            "activity": {**network_activity.snapshot(), "photo_pending": images.pending_count()}}


def attach(app):
    """The setup page, its API and the local-only checks, on the app (app.server) before it starts."""
    from fastapi import HTTPException, Request
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
    from . import server
    app.state.local_pipeline = pipeline

    @app.middleware("http")
    async def local_gate(request: Request, call_next):
        # Personal mode: never trust forwarded client addresses or Host alone.
        # The socket peer and the actual bound port must also match.
        peer = request.client.host if request.client else None
        server_addr = request.scope.get("server")
        port = server_addr[1] if server_addr else None
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        host = request.headers.get("host", "").lower()
        if peer != "127.0.0.1" or host not in hosts:
            return JSONResponse({"detail": "local access only"}, status_code=403)
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        if (site not in (None, "same-origin", "none")
                or (origin is not None and origin != f"http://{host}")
                or (request.method not in ("GET", "HEAD", "OPTIONS") and origin != f"http://{host}")):
            return JSONResponse({"detail": "cross-origin request"}, status_code=403)
        if any(k in request.headers for k in ("forwarded", "x-forwarded-for", "x-forwarded-host",
                                              "x-forwarded-proto", "cf-connecting-ip")):
            return JSONResponse({"detail": "proxy headers not allowed"}, status_code=403)
        if request.url.path == "/api/reindex" or request.url.path.startswith(("/auth/", "/admin", "/api/admin/")):
            return JSONResponse({"detail": "online accounts and usage administration disabled"}, status_code=403)
        if request.method == "GET" and request.url.path in ("/", "/app"):
            ph = load()["phase"]
            if ph in ("welcome", "installing", "prices"):
                return RedirectResponse("/setup", status_code=307)
        return await call_next(request)

    @app.get("/setup")
    def setup_page():
        return server._page("setup.html")

    @app.get("/api/local/health")
    def get_health():
        return {"local": True}

    @app.get("/api/local/state")
    def get_state():
        return state()

    @app.get("/api/local/check")
    def get_check():
        return check()

    @app.post("/api/local/start")
    def start_setup():
        pipeline.request()
        return state()

    @app.post("/api/local/exit")
    def exit_app():
        if _http_server is None:
            raise HTTPException(409, "no local runner")
        if not _exiting.is_set():
            _exiting.set()
            pipeline.wake.set()
            timer = threading.Timer(0.5, _shutdown)
            timer.daemon = True
            timer.start()
        return {"requested": True}

    @app.put("/api/local/settings")
    async def put_settings(request: Request):
        body = await request.json()
        if body.get("lan") is True:
            raise HTTPException(403, "LAN access disabled in Personal mode")
        if body.get("autostart") is True:
            raise HTTPException(403, "Autostart disabled by Personal privacy policy")
        if body.get("autostart") is False:
            set_autostart(False)
        return state()

    @app.post("/api/local/uninstall")
    async def post_uninstall(request: Request):
        body = await request.json()
        if body.get("confirm") != "uninstall":
            raise HTTPException(400, "confirm")
        threading.Timer(1.0, uninstall, kwargs={"keep_data": bool(body.get("keep_data"))}).start()
        return {"ok": True}


# ---------------------------------------------------------------- running it
def _alive(port, timeout=1.5):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/local/health", timeout=timeout) as r:
            return r.status == 200 and json.load(r).get("local") is True
    except Exception:
        return False


def _free(port, host):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def serve():
    if sys.stdout is None or sys.stderr is None:  # pythonw (Windows) has no console: uvicorn's logging needs one
        DATA.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(DATA / "console.log", "a", encoding="utf-8", buffering=1)
    _logging()
    cfg = load()
    if _alive(cfg["port"]):
        log.info("already running on %s", cfg["port"])
        return
    host = "127.0.0.1"
    port = next((p for p in [cfg["port"], *PORTS] if _free(p, host)), None)
    if port is None:
        raise SystemExit("no free port in 8080-8099")
    if port != cfg["port"]:
        cfg = save(port=port)
    PIDFILE.write_text(str(os.getpid()))
    import uvicorn
    from . import server
    attach(server.app)
    pipeline.start()
    log.info("Sal-Kal on %s", url(cfg))
    global _http_server
    _http_server = uvicorn.Server(uvicorn.Config(server.app, host=host, port=port, log_level="warning",
                                                  server_header=False, proxy_headers=False,
                                                  timeout_graceful_shutdown=30))
    try:
        _http_server.run()
    finally:
        if PIDFILE.exists() and PIDFILE.read_text().strip() == str(os.getpid()):
            PIDFILE.unlink(missing_ok=True)


def _shutdown():
    try:
        with _child_lock:
            child = _child
        if child is not None:
            _kill_tree(child)
        if pipeline.thread is not None:
            pipeline.thread.join(timeout=45)
            if pipeline.thread.is_alive():
                raise RuntimeError("Update worker did not stop; retry exit")
        if _http_server is not None:
            _http_server.should_exit = True
    except Exception as e:
        log.exception("exit failed")
        pipeline._set(error=str(e)[:300])
        _exiting.clear()
        if pipeline.thread is not None and not pipeline.thread.is_alive():
            pipeline.start()


def _detached(*args):
    """Starts `python -m app.local <args>` with no window and not tied to this terminal."""
    py = Path(sys.executable)
    if SYSTEM == "windows" and (py.parent / "pythonw.exe").exists():
        py = py.parent / "pythonw.exe"
    kw = dict(cwd=APP_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if SYSTEM == "windows":
        kw["creationflags"] = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen([str(py), "-m", "app.local", *args], **kw)


def ensure_running():
    cfg = load()
    if _alive(cfg["port"]):
        return True
    if not _service_start():
        _detached("serve")
    for _ in range(60):
        time.sleep(0.5)
        if _alive(load()["port"]):
            return True
    return False


def open_app():
    if ensure_running():
        webbrowser.open(url(path="/setup" if load()["phase"] != "ready" else "/"))
    else:
        print(f"Sal-Kal didn't start. Its log: {LOGFILE}")


def restart():
    """The runner replaces itself (after a settings change it can't take while running)."""
    if _service_name():
        _service("restart")
    else:
        _detached("serve-after", str(os.getpid()))
    os._exit(0)


def _serve_after(pid):
    for _ in range(40):   # wait for the old runner to let go of the port
        if not _pid_alive(int(pid)):
            break
        time.sleep(0.25)
    serve()


def _pid_alive(pid):
    if SYSTEM == "windows":
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                           creationflags=NO_WINDOW)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def stop():
    _service("stop")
    port = load()["port"]
    try:
        base = f"http://127.0.0.1:{port}"
        req = urllib.request.Request(base + "/api/local/exit", data=b"", method="POST", headers={"Origin": base})
        with urllib.request.urlopen(req, timeout=5) as r:
            accepted = json.load(r).get("requested") is True
        if accepted:
            for _ in range(160):
                if not _alive(port):
                    return
                time.sleep(0.5)
            raise RuntimeError("Sal-Kal did not finish shutting down; see log")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    except (urllib.error.URLError, TimeoutError):
        pass
    try:
        pid = int(PIDFILE.read_text())
    except (OSError, ValueError):
        return
    if pid != os.getpid() and _pid_alive(pid):
        if SYSTEM == "windows":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        else:
            import signal
            os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            if not _pid_alive(pid):
                break
            time.sleep(0.25)
    PIDFILE.unlink(missing_ok=True)


# ---------------------------------------------------------------- this computer: shortcuts, start at login
def _py_gui():
    py = Path(sys.executable)
    return py.parent / "pythonw.exe" if SYSTEM == "windows" and (py.parent / "pythonw.exe").exists() else py


def _icon_png():
    return APP_DIR / "app" / "static" / "pwa-512.png"


def _home():
    return Path.home()


def _mac_app():
    return _home() / "Applications" / f"{NAME}.app"


def _mac_agent():
    return _home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _linux_unit():
    return Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "systemd" / "user" / "sal-kal.service"


def _linux_desktop():
    return Path(os.environ.get("XDG_DATA_HOME") or _home() / ".local" / "share") / "applications" / "sal-kal.desktop"


def _linux_autostart():
    return Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "autostart" / "sal-kal.desktop"


def _win_dirs():
    appdata = Path(os.environ.get("APPDATA") or _home() / "AppData" / "Roaming")
    progs = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return progs, progs / "Startup"


def _win_desktop():
    try:   # the real Desktop folder (OneDrive moves it)
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                           capture_output=True, text=True, creationflags=NO_WINDOW, timeout=30)
        if r.stdout.strip():
            return Path(r.stdout.strip())
    except Exception:
        pass
    return _home() / "Desktop"


def _win_shortcut(path, args, icon):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:SK_PATH);$s.TargetPath=$env:SK_TARGET;"
          "$s.Arguments=$env:SK_ARGS;$s.WorkingDirectory=$env:SK_DIR;$s.IconLocation=$env:SK_ICON;$s.Save()")
    env = {**os.environ, "SK_PATH": str(path), "SK_TARGET": str(_py_gui()), "SK_ARGS": args, "SK_DIR": str(APP_DIR),
           "SK_ICON": str(icon)}
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], env=env,
                   capture_output=True, creationflags=NO_WINDOW, timeout=60)


def _service_name():
    if SYSTEM == "mac" and _mac_agent().exists():
        return LABEL
    if SYSTEM == "linux" and _linux_unit().exists():
        return "sal-kal.service"
    return None


def _service(action):
    name = _service_name()
    if not name:
        return False
    try:
        if SYSTEM == "mac":
            gui = f"gui/{os.getuid()}"
            if action == "start":
                subprocess.run(["launchctl", "bootstrap", gui, str(_mac_agent())], capture_output=True)
                r = subprocess.run(["launchctl", "kickstart", f"{gui}/{LABEL}"], capture_output=True)
            elif action == "restart":
                r = subprocess.run(["launchctl", "kickstart", "-k", f"{gui}/{LABEL}"], capture_output=True)
            else:
                r = subprocess.run(["launchctl", "bootout", f"{gui}/{LABEL}"], capture_output=True)
        else:
            r = subprocess.run(["systemctl", "--user", action, name], capture_output=True)
        return r.returncode == 0
    except OSError:
        return False


def _service_start():
    return _service("start")


def _systemd_user():
    try:
        return subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def set_autostart(on):
    """Start Sal-Kal when you sign in to this computer (so prices stay current), or not."""
    on = False  # Personal policy: manual launch only, including migrated installations.
    py, app_dir = str(sys.executable), str(APP_DIR)
    if SYSTEM == "mac":
        f = _mac_agent()
        if on:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key><array><string>{_x(py)}</string><string>-m</string><string>app.local</string><string>serve</string></array>
  <key>WorkingDirectory</key><string>{_x(app_dir)}</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ProcessType</key><string>Background</string>
  <key>StandardErrorPath</key><string>{_x(str(DATA / "launchd.log"))}</string>
</dict></plist>
""", encoding="utf-8")
        elif f.exists():
            _service("stop")
            f.unlink()
    elif SYSTEM == "linux":
        unit, xdg = _linux_unit(), _linux_autostart()
        if on and _systemd_user():
            unit.parent.mkdir(parents=True, exist_ok=True)
            unit.write_text(f"""[Unit]
Description=Sal-Kal (grocery prices near you), on this computer
After=network-online.target

[Service]
WorkingDirectory={app_dir}
ExecStart="{py}" -m app.local serve
Restart=on-failure
RestartSec=10
Nice=10

[Install]
WantedBy=default.target
""", encoding="utf-8")
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
            subprocess.run(["systemctl", "--user", "enable", "sal-kal.service"], capture_output=True)
        elif on:
            xdg.parent.mkdir(parents=True, exist_ok=True)
            xdg.write_text(_desktop_entry("serve", hidden=True), encoding="utf-8")
        else:
            if unit.exists():
                subprocess.run(["systemctl", "--user", "disable", "sal-kal.service"], capture_output=True)
                unit.unlink()
                subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
            xdg.unlink(missing_ok=True)
    else:
        startup = _win_dirs()[1] / f"{NAME}.lnk"
        if on:
            startup.parent.mkdir(parents=True, exist_ok=True)
            _win_shortcut(startup, "-m app.local serve", _win_icon())
        else:
            startup.unlink(missing_ok=True)


def _x(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _desktop_entry(cmd, hidden=False):
    return (f"[Desktop Entry]\nType=Application\nName={NAME}\nName[he]=סל קל\nComment=Grocery prices near you\n"
            f"Exec=\"{sys.executable}\" -m app.local {cmd}\nPath={APP_DIR}\nIcon={_icon_png()}\nTerminal=false\n"
            f"Categories=Utility;\n" + ("NoDisplay=true\nX-GNOME-Autostart-enabled=true\n" if hidden else ""))


def _win_icon():
    ico = DATA / "sal-kal.ico"
    if not ico.exists():
        try:
            from PIL import Image
            Image.open(_icon_png()).save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        except Exception:
            return str(_py_gui())
    return str(ico)


def shortcuts():
    """The Sal-Kal icon: an app in ~/Applications (macOS), Start menu and Desktop (Windows), the apps menu (Linux).
    Opening it starts Sal-Kal if it isn't running and opens it in your browser."""
    if SYSTEM == "mac":
        app = _mac_app()
        shutil.rmtree(app, ignore_errors=True)
        (app / "Contents" / "MacOS").mkdir(parents=True)
        (app / "Contents" / "Resources").mkdir()
        exe = app / "Contents" / "MacOS" / "sal-kal"
        exe.write_text(f'#!/bin/sh\ncd "{APP_DIR}" && exec "{sys.executable}" -m app.local open\n', encoding="utf-8")
        exe.chmod(0o755)
        icon = ""
        try:  # .icns from the app icon with macOS's own tools
            iconset = DATA / "sal-kal.iconset"
            shutil.rmtree(iconset, ignore_errors=True)
            iconset.mkdir()
            for s in (16, 32, 128, 256, 512):
                for scale in (1, 2):
                    px = s * scale
                    if px <= 1024:
                        subprocess.run(["sips", "-z", str(px), str(px), str(_icon_png()), "--out",
                                        str(iconset / f"icon_{s}x{s}{'@2x' if scale == 2 else ''}.png")],
                                       capture_output=True, check=True)
            subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(app / "Contents" / "Resources" / "icon.icns")],
                           capture_output=True, check=True)
            shutil.rmtree(iconset, ignore_errors=True)
            icon = "<key>CFBundleIconFile</key><string>icon</string>"
        except (OSError, subprocess.CalledProcessError):
            pass
        (app / "Contents" / "Info.plist").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>{NAME}</string>
  <key>CFBundleDisplayName</key><string>{NAME}</string>
  <key>CFBundleIdentifier</key><string>{LABEL}.open</string>
  <key>CFBundleExecutable</key><string>sal-kal</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
  {icon}
</dict></plist>
""", encoding="utf-8")
    elif SYSTEM == "linux":
        f = _linux_desktop()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(_desktop_entry("open"), encoding="utf-8")
        f.chmod(0o755)
    else:
        progs, _ = _win_dirs()
        icon = _win_icon()
        for p in (progs / f"{NAME}.lnk", _win_desktop() / f"{NAME}.lnk"):
            p.parent.mkdir(parents=True, exist_ok=True)
            _win_shortcut(p, "-m app.local open", icon)
        _win_uninstall_entry(True)


def _win_uninstall_entry(on):
    """Sal-Kal in Settings > Apps, with its own Uninstall button."""
    try:
        import winreg
    except ImportError:
        return
    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Sal-Kal"
    if not on:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        for name, val in {"DisplayName": NAME, "Publisher": "Sal-Kal (open source)", "DisplayIcon": _win_icon(),
                          "InstallLocation": str(ROOT), "URLInfoAbout": "https://sal-kal.com",
                          "UninstallString": f'"{_py_gui()}" -m app.local uninstall'}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def install(no_start=False):
    """Register shortcuts; optionally leave the application stopped for security verification."""
    DATA.mkdir(parents=True, exist_ok=True)
    cfg = load()
    stop()
    shortcuts()
    set_autostart(cfg["autostart"])
    if no_start:
        print("Sal-Kal installed. Manual start only; the server remains stopped.")
        return
    if ensure_running():
        u = url(path="/setup" if load()["phase"] != "ready" else "/")
        webbrowser.open(u)
        print(f"\n  Sal-Kal is running: {url()}\n")
    else:
        print(f"\n  Sal-Kal didn't start. Its log: {LOGFILE}\n")
        sys.exit(1)


def uninstall(keep_data=False):
    """Removes the icon, start at login and the whole Sal-Kal folder (keep_data: everything but data/). Stopping the
    start-at-login service comes last: when Sal-Kal runs under it, that stops this very process."""
    svc = _service_name()
    if SYSTEM == "mac":
        shutil.rmtree(_mac_app(), ignore_errors=True)
        _mac_agent().unlink(missing_ok=True)
    elif SYSTEM == "linux":
        _linux_desktop().unlink(missing_ok=True)
        _linux_autostart().unlink(missing_ok=True)
        if _linux_unit().exists():
            subprocess.run(["systemctl", "--user", "disable", "sal-kal.service"], capture_output=True)
            _linux_unit().unlink()
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
    else:
        progs, startup = _win_dirs()
        for p in (progs / f"{NAME}.lnk", _win_desktop() / f"{NAME}.lnk", startup / f"{NAME}.lnk"):
            p.unlink(missing_ok=True)
        _win_uninstall_entry(False)
    keep = {"data"} if keep_data else set()
    if SYSTEM == "windows":   # a running program can't delete its own files there: cmd does it once we've exited
        parts = [f'rmdir /s /q "{ROOT / d}"' for d in ("bin", "python", "venv", "app", "browsers", "cache", "data")
                 if d not in keep]
        if not keep:
            parts.append(f'rmdir /s /q "{ROOT}"')
        subprocess.Popen(["cmd", "/c", "timeout /t 3 /nobreak >nul & " + " & ".join(parts)],
                         creationflags=0x00000008 | NO_WINDOW, cwd=str(ROOT.parent))
    else:
        for p in ROOT.iterdir() if ROOT.exists() else []:
            if p.name not in keep:
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
        if not keep:
            shutil.rmtree(ROOT, ignore_errors=True)
    if svc == LABEL:
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    elif svc:
        subprocess.run(["systemctl", "--user", "stop", svc], capture_output=True)
    os._exit(0)


# ---------------------------------------------------------------- the downloader (run as its own process)
def fetch(types, regex=None, day=None):
    from app import scraper_fixes  # the server's two fixes: Shufersal skipped once fetched, lean status files
    DUMPS.mkdir(parents=True, exist_ok=True)
    os.chdir(DATA)  # it opens its log (and keeps cookies) in the working folder, at import
    scraper_fixes.apply()
    scraper_fixes.quiet()
    from il_supermarket_scarper import ScarpingTask
    kw = {"files_types": types.split(","), "multiprocessing": max(1, min(4, (os.cpu_count() or 2) // 2)),
          "output_configuration": {"output_mode": "disk", "base_storage_path": str(DUMPS)},
          "status_configuration": {"database_type": "json", "base_path": str(DUMPS / "status")},
          "timeout_in_seconds": 40 * 60}
    if regex:
        kw["file_name_regex"] = regex
    task = ScarpingTask(**kw)
    task.start(single_pass=True, when_date=datetime.strptime(day, "%Y%m%d") if day else None)
    task.join()


def chains():
    from il_supermarket_scarper import ScraperFactory
    print(len(ScraperFactory.all_scrapers_name()))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "open"
    if cmd == "serve":
        serve()
    elif cmd == "serve-after":
        _serve_after(sys.argv[2])
    elif cmd == "open":
        open_app()
    elif cmd == "install":
        install(no_start="--no-start" in sys.argv)
    elif cmd == "stop":
        stop()
    elif cmd == "uninstall":
        stop()
        uninstall(keep_data="--keep-data" in sys.argv)
    elif cmd == "fetch":
        fetch(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4] if len(sys.argv) > 4 else None)
    elif cmd == "chains":
        chains()
    elif cmd == "benefits":
        from . import credit_sources
        credit_sources.refresh_due(force=True)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
