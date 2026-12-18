"""Optional NX metadata. Network reads are restricted to background workers."""
import json
import logging
import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from queue import Queue, Full

ROOT = Path(os.getenv("OMNISAVE_DATA", "/app/data")) / "nx-cache"
VERSIONS = "https://raw.githubusercontent.com/16BitWonder/nx-versions/master/versions.txt"
NAMES = "https://data.ghostland.at/nx/owned.json"
LAYTON = "01007E301AA90000"
OFFICIAL = "https://www.layton.jp/jouki/fr/assets/img/shared/ogp.jpg"
enabled = os.getenv("OMNISAVE_NX", "true").lower() not in ("0", "false", "no")
log = logging.getLogger(__name__)
known = set()
names = {}
jobs = Queue(maxsize=128)
retry = {}
lock = threading.Lock()
started = False


def valid(tid):
    return bool(re.fullmatch(r"010[0-9A-F]{10}000", tid))


def parse_versions(raw):
    found = set()
    for line in raw.decode("utf-8-sig").splitlines():
        tid, _, version = line.strip().upper().partition("|")
        if version.isdecimal() and tid.endswith("800") and valid(tid[:-3] + "000"):
            found.add(tid[:-3] + "000")
    return found


def parse_names(raw):
    return {k.upper(): v["Game Name"].strip() for k, v in json.loads(raw).items()
            if valid(k.upper()) and isinstance(v, dict) and isinstance(v.get("Game Name"), str)
            and 0 < len(v["Game Name"].strip()) <= 250}


def fetch(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "OmniSave-NX/1.0"})
    with urllib.request.urlopen(req, timeout=12) as res:
        data = res.read(limit + 1)
        if len(data) > limit:
            raise ValueError("size")
        return data


def save(path, data):
    ROOT.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def refresh():
    global known, names
    for cached in (True, False):
        for url, parser, filename in ((VERSIONS, parse_versions, "versions.txt"), (NAMES, parse_names, "owned.json")):
            path = ROOT / filename
            try:
                raw = path.read_bytes() if cached else fetch(url, 32000000)
                values = parser(raw)
                if not values:
                    raise ValueError("empty")
                if parser is parse_versions:
                    known = values
                else:
                    names = values
                if not cached:
                    save(path, raw)
            except Exception as exc:
                if not cached:
                    log.warning("NX %s unavailable (%s)", filename, type(exc).__name__)


def image_type(data):
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"IEND\xaeB\x60\x82"):
        return "image/png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP" and int.from_bytes(data[4:8], "little")+8 == len(data):
        return "image/webp"


def load_icon(tid):
    if not enabled or not valid(tid):
        return None
    try:
        data = (ROOT / (tid + ".img")).read_bytes()
        if image_type(data):
            return data
    except OSError:
        pass
    return None


def download(tid):
    urls = [f"https://api.nlib.cc/nx/{tid}/icon/256/256"]
    if tid == LAYTON:
        urls.insert(0, OFFICIAL)
    for url in urls:
        try:
            data = fetch(url, 2000000)
            if image_type(data):
                save(ROOT / (tid + ".img"), data)
                return
        except Exception:
            continue
    log.info("NX image unavailable for %s", tid)


def worker():
    while True:
        tid = jobs.get()
        try:
            download(tid)
        finally:
            with lock:
                retry[tid] = time.monotonic() + 1800
            jobs.task_done()


def periodic():
    while True:
        refresh()
        time.sleep(43200)


def start():
    global started
    with lock:
        if started or not enabled:
            return
        started = True
        for task in (periodic, worker):
            threading.Thread(target=task, daemon=True).start()


def name(tid):
    if enabled:
        return "Professeur Layton et le Nouveau Monde à vapeur" if tid == LAYTON else names.get(tid)


def icon(tid):
    if not enabled or not valid(tid):
        return None
    if load_icon(tid):
        return "/api/nx-icons/" + tid
    if tid == LAYTON or tid in known or tid in names:
        with lock:
            if retry.get(tid, 0) <= time.monotonic():
                try:
                    jobs.put_nowait(tid)
                    retry[tid] = float("inf")
                except Full:
                    pass
    return None
