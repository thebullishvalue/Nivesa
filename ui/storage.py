"""
Nivesa — where the book is kept, as the app sees it: the store's settings, the one replica per server
process, and what the notice rail says about it.

Settings (Streamlit secrets, or the environment as ``NIVESA_STORE_REPO`` / ``_TOKEN`` / ``_PATH`` /
``_BRANCH``):

    [storage]
    github_repo  = "owner/nivesa-data"     # a PRIVATE repository
    github_token = "github_pat_…"          # fine-grained: that repository only, Contents read and write
    path         = "portfolio.db"          # optional
    branch       = "main"                  # optional (default: the repository's default branch)

With no settings the book is the file under ``NIVESA_DATA_DIR``, as before — right on your own computer;
on Streamlit Community Cloud the rail warns that edits do not survive a restart.
"""

from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path

import streamlit as st

import boot
import core.db as _db
from core.config import said
from core.store import GitHubStore, Replica, _has_securities, check_file
from ui.components import render_header, render_notice_rail

_LOCK = boot.kept("store lock", threading.Lock)
#: What each replica knows (what was loaded, what is saved), by store. Plain state, held through an update of the app:
#: a replica that forgot it would load the stored ledger again, over changes still waiting to be saved.
_REPLICA: "dict[tuple, dict]" = boot.kept("replicas", dict)

#: Streamlit Community Cloud checks repositories out under /mount/src.
ON_STREAMLIT_CLOUD = str(Path(__file__).resolve()).startswith("/mount/src/")


def settings() -> "dict | None":
    env = {k: os.environ.get(f"NIVESA_STORE_{k.upper()}") for k in ("repo", "token", "path", "branch")}
    if env["repo"] and env["token"]:
        cfg = env
    else:
        try:
            sec = dict(st.secrets.get("storage", {}))
        except Exception:  # noqa: BLE001 — no secrets file is the ordinary local case
            sec = {}
        cfg = {"repo": sec.get("github_repo"), "token": sec.get("github_token"),
               "path": sec.get("path"), "branch": sec.get("branch")}
    if not (cfg["repo"] and cfg["token"]):
        return None
    return {"repo": str(cfg["repo"]).strip(), "token": str(cfg["token"]).strip(),
            "path": str(cfg["path"] or "portfolio.db").strip(), "branch": (str(cfg["branch"]).strip() or None)
            if cfg["branch"] else None}


def make_store(cfg: dict) -> GitHubStore:
    return GitHubStore(cfg["repo"], cfg["token"], cfg["path"], cfg["branch"])


def replica() -> "Replica | None":
    """This process's replica for the configured store (None when no store is configured)."""
    cfg = settings()
    if cfg is None:
        return None
    key = (cfg["repo"], cfg["path"], cfg["branch"], _db.DB_FILE)
    with _LOCK:
        rep = Replica(make_store(cfg), lambda: _db.DB_FILE)
        state = _REPLICA.setdefault(key, {})
        for name, first in rep.__dict__.items():
            state.setdefault(name, first)
        state["store"], state["_db_file"] = rep.store, rep._db_file      # this loading's code, not the last one's
        rep.__dict__ = state
        return rep


def load_book() -> bool:
    """Before the database is opened: load the stored book. On failure draw why, with a retry, and
    return False — the caller stops the run, so no empty or stale copy is ever saved over the book."""
    rep = replica()
    if rep is None or rep.pull():
        return True
    render_header("NIVESA", "The book could not be loaded")
    render_notice_rail([{"kind": "danger", "title": "Not loaded",
                         "body": f"The ledger is kept in {rep.store.repo} and could not be read "
                                 f"({rep.pull_error}). Nothing has been opened or changed. Check the "
                                 f"[storage] settings in the app's secrets, then try again."}])
    if st.button("Try again", type="primary"):
        st.rerun()
    return False


#: intel.db (core.intel), the collector's file beside the ledger: fetched at most this often, in seconds.
INTEL_REFRESH_SECONDS = 1800
_INTEL: dict = boot.kept("intel", lambda: {"at": 0.0, "sha": None, "error": None})


def refresh_intel(force: bool = False) -> None:
    """Bring this server's copy of intel.db up to date with the store, at most every
    INTEL_REFRESH_SECONDS. Read-only and best effort: a failure leaves the last copy in place and is
    named in the rail; the ledger is never touched."""
    import time

    from core.intel import intel_file
    INTEL_FILE = intel_file()
    cfg = settings()
    if cfg is None:
        return
    with _LOCK:
        if not force and time.time() - _INTEL["at"] < INTEL_REFRESH_SECONDS:
            return
        _INTEL["at"] = time.time()
    try:
        data, sha = GitHubStore(cfg["repo"], cfg["token"], "intel.db", cfg["branch"]).fetch()
        if data and sha != _INTEL["sha"]:
            check_file(data, "rating_obs")        # a damaged file never takes the good one's place (4.9.1)
            os.makedirs(os.path.dirname(INTEL_FILE), exist_ok=True)
            tmp = INTEL_FILE + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            with _INTEL_FILE:
                if os.path.exists(INTEL_FILE):        # 4.13.0: offers refreshed here since the collector read them stay
                    from intel.refresh import carry
                    carry(INTEL_FILE, tmp)
                os.replace(tmp, INTEL_FILE)
            _INTEL["sha"] = sha
            said("source", "live", "ratings and prices (intel.db)")
        _INTEL["error"] = None
    except Exception as e:  # noqa: BLE001 — intel is an extra; the book must load without it
        _INTEL["error"] = str(e)
        said("source", "failed", "ratings and prices (intel.db)", why=f"{type(e).__name__}: {e}", instead="the last copy")


#: Held while intel.db is replaced, and while the offers are being read: one refresh at a time on a server.
_INTEL_FILE = boot.kept("intel file", threading.Lock)      # held through an update of the app, as a read takes minutes
_READING = boot.kept("offers being read", threading.Lock)
#: Between two reads of SMEST's offers, and after a read that failed, in seconds.
OFFERS_EVERY, OFFERS_AGAIN = 300, 60
_FAILED: dict = boot.kept("offers failed", lambda: {"at": 0.0})
#: What the last refresh could not read, and the reading it is about: said to every reader, for as long as that list shows.
_MISSED: dict = boot.kept("offers missed", lambda: {"read": None, "note": ""})


def offers_missed(read) -> str:
    """What could not be read of the list read at ``read``, or nothing."""
    return _MISSED["note"] if read and read == _MISSED["read"] else ""


def refresh_offers() -> "tuple[bool, str]":
    """The Refresh offers button (4.13.0): SMEST's offers read now, into this server's copy of intel.db. ``(whether
    they were, what to say)``; the last good list stays when they were not."""
    import time
    from datetime import datetime, timedelta

    from core.intel import intel_file, offers_read
    from intel import refresh
    path, since = intel_file(), time.perf_counter()
    if not _READING.acquire(blocking=False):
        said("source", "skipped", "SMEST offers", why="being read already")
        return False, "The offers are being read already. The new list shows here in a minute or two."
    try:
        last = offers_read()             # asked for here: another reader's refresh may have ended a moment ago
        gap = (datetime.now().astimezone() - last).total_seconds() if last else OFFERS_EVERY
        if 0 <= gap < OFFERS_EVERY:
            said("source", "skipped", "SMEST offers", why="read less than five minutes ago")
            return False, (f"SMEST was read at {last.astimezone():%H:%M} IST. To go easy on its site, the next read can be made from "
                           f"{(last + timedelta(seconds=OFFERS_EVERY + 59)).astimezone():%H:%M} IST.")
        if time.time() - _FAILED["at"] < OFFERS_AGAIN:
            said("source", "skipped", "SMEST offers", why="did not answer a moment ago")
            return False, "SMEST did not answer a moment ago. Try again in a minute."
        try:
            got = refresh.read(path)
        except Exception as e:  # noqa: BLE001 — SMEST's side; the last list stays
            _FAILED["at"] = time.time()
            said("source", "failed", "SMEST offers", took=time.perf_counter() - since, why=type(e).__name__, instead="the last list")
            return False, ("SMEST could not be read, so the list is still the one "
                           + (f"of {last.astimezone():%d %b %Y, %H:%M} IST." if last else "from before.") + " Try again in a minute.")
        try:
            with _INTEL_FILE:            # onto the file as it is now: the collector's may have come in meanwhile
                shutil.copyfile(path, path + ".part")
                refresh.carry(got["file"], path + ".part")
                os.replace(path + ".part", path)
        finally:
            os.remove(got["file"])
        said("source", "live", "SMEST offers", took=time.perf_counter() - since, offers=got["offers"], pages=got["pages"], missed=got["missed"] or None)
        _MISSED.update(read=offers_read(), note=f"{got['missed']} of {got['pages'] + got['missed']} bond pages not read · "
                       "their earlier stock and ratings are kept" if got["missed"] else "")
        return True, _MISSED["note"]
    finally:
        _READING.release()


def save_book() -> None:
    """After each run: upload the book if it changed. Failures surface in the rail on the next run."""
    rep = replica()
    if rep is not None:
        rep.push_if_changed()


def notices() -> "list[dict]":
    rep = replica()
    if rep is None:
        if ON_STREAMLIT_CLOUD:
            return [{"kind": "warning", "title": "Not kept",
                     "body": "This server keeps no files: edits made here are lost when Streamlit restarts "
                             "the app. Set up [storage] in the app's secrets to keep the ledger in a private "
                             "GitHub repository."}]
        return []
    if rep.conflict:
        return [{"kind": "danger", "title": "Not saved",
                 "body": f"The ledger in {rep.store.repo} was changed outside the app, so the latest changes "
                         f"made here were not saved there; nothing was overwritten. Reboot the app to load "
                         f"the stored ledger; changes made here since then will need entering again."}]
    if rep.push_error:
        return [{"kind": "danger", "title": "Not saved",
                 "body": f"The latest change could not be saved to {rep.store.repo} ({rep.push_error}). "
                         f"It is kept on this server, and saving is tried again at every click. Do not reboot the app until this is gone."}]
    if rep.created and _has_securities(_db.DB_FILE):
        return [{"kind": "info", "title": "First save",
                 "body": f"There was no {rep.store.path} in {rep.store.repo} yet, so this server's ledger is "
                         f"being copied there. From now on every change is saved to it."}]
    if rep.created:
        return [{"kind": "warning", "title": "No ledger",
                 "body": f"There is no {rep.store.path} in {rep.store.repo} yet. To bring the existing ledger "
                         f"across, upload it there and reboot the app; otherwise the first entry made here "
                         f"creates it."}]
    if _INTEL["error"]:
        return [{"kind": "warning", "title": "Ratings and prices not refreshed",
                 "body": f"Their file, intel.db, could not be read from {rep.store.repo} "
                         f"({_INTEL['error']}); the last copy loaded is shown."}]
    return []
