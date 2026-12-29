"""Finds and installs new versions from this project's GitHub releases.

Only the exe updates itself. Windows lets a running exe be renamed but not overwritten, so the
old one is moved aside (.old), the new one takes its name, and the .old file is deleted by the
new version once the old one has closed.
"""

import hashlib
import http.client
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
REPO = "Tetroner9/WukongDeathCounter"
ASSET = "WukongDeathCounter.exe"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"

FROZEN = getattr(sys, "frozen", False)
EXE = Path(sys.executable)


class UpdateError(Exception):
    """Carries a message to show the user."""


def _number(version):
    return tuple(int(part) for part in version.lstrip("v").split("."))


def _open(url, timeout):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "WukongDeathCounter"}), timeout=timeout)


def find_update():
    """The newer release as {"version", "url", "sha256"}, or None if this is the latest."""
    try:
        with _open(API_URL, 10) as r:
            release = json.load(r)
        version = release["tag_name"].lstrip("v")
        if _number(version) <= _number(VERSION):
            return None
        asset = next(a for a in release["assets"] if a["name"] == ASSET)
        kind, _, sha256 = (asset.get("digest") or "").partition(":")
        url = asset["browser_download_url"]
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, StopIteration) as e:
        raise UpdateError("Couldn't check for updates") from e
    if kind != "sha256" or not url.startswith(DOWNLOAD_PREFIX):
        raise UpdateError("Couldn't check for updates")
    return {"version": version, "url": url, "sha256": sha256}


def install(update, exe=EXE):
    """Download the new exe, check it, and put it in place of the running one."""
    new, old = exe.with_name(exe.name + ".new"), exe.with_name(exe.name + ".old")
    try:
        digest = hashlib.sha256()
        with _open(update["url"], 30) as r, open(new, "wb") as f:
            while chunk := r.read(1 << 18):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != update["sha256"]:
            raise UpdateError("The download was damaged, try again")
        old.unlink(missing_ok=True)
        exe.rename(old)
        try:
            new.rename(exe)
        except OSError:
            old.rename(exe)
            raise
    except (OSError, http.client.HTTPException) as e:
        raise UpdateError("Couldn't install the update") from e
    finally:
        try:
            new.unlink(missing_ok=True)
        except OSError:
            pass


def start_new_version(exe=EXE):
    # Without this reset, a PyInstaller exe started from another one reuses its unpacked files.
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([str(exe), "--updated"], cwd=exe.parent, env=env)


def remove_old_version(exe=EXE):
    """Delete the version that was replaced; it may take a moment to close."""
    old = exe.with_name(exe.name + ".old")
    for _ in range(20):
        try:
            old.unlink(missing_ok=True)
            return
        except OSError:
            time.sleep(1)
