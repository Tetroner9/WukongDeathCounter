"""Reads the death count Black Myth: Wukong keeps in its own save files. Read-only.

Save layout (ArchiveSaveFile.N.sav):
    outer protobuf {1: header (checksum), 2: payload}
    payload = archive protobuf XOR-ed with a fixed 8-byte key
    archive.6.1.5 = BGC_PlayerDeathData {1: playerDeathCount, 2: repeated {1: chapter id, 2: deaths}}
The player's death count is archive field 6 -> 1 -> 5 -> 1. A missing field means 0 (proto3).
Field numbers come from the game's own GurGsPersistent classes (PersistentECSData.bGCData = 1,
PersistentBGCData.bGCPlayerDeathData = 5, BGC_PlayerDeathData.playerDeathCount = 1).
"""

import os
import re
from pathlib import Path

XOR_KEY = bytes([0x7B, 0x5C, 0xDA, 0x91, 0x3E, 0xFC, 0xDA, 0x37])
GAME_FOLDERS = ("BlackMythWukong", "Black Myth Wukong", "Black Myth: Wukong")


def _varint(b, i):
    result = shift = 0
    while True:
        x = b[i]
        i += 1
        result |= (x & 0x7F) << shift
        if not x & 0x80:
            return result, i
        shift += 7
        if shift > 63:
            raise ValueError("bad varint")


def _fields(b):
    """Yield (number, wire type, value) for one protobuf message level."""
    i, n = 0, len(b)
    while i < n:
        key, i = _varint(b, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(b, i)
            yield num, wire, v
        elif wire == 2:
            length, i = _varint(b, i)
            if i + length > n:
                raise ValueError("truncated field")
            yield num, wire, b[i:i + length]
            i += length
        elif wire == 1:
            i += 8
        elif wire == 5:
            i += 4
        else:
            raise ValueError("unsupported wire type")
        if num == 0:
            raise ValueError("bad field number")


def _sub(b, num):
    for n, w, v in _fields(b):
        if n == num and w == 2:
            return v
    return None


def _xor(payload):
    n = len(payload)
    key = (XOR_KEY * (n // 8 + 1))[:n]
    return (int.from_bytes(payload, "little") ^ int.from_bytes(key, "little")).to_bytes(n, "little")


def read_deaths(path):
    """(total deaths, {chapter number: deaths}) from one save file.

    Chapters are stored by id 10, 20, ... 60 and returned as 1..6. The game keeps the chapter
    counts per playthrough, so after New Game+ they don't add up to the all-time total.
    Raises ValueError if the file can't be read as a Wukong save.
    """
    raw = Path(path).read_bytes()
    payload = _sub(raw, 2)
    if payload is None:
        raise ValueError("not a Wukong save (no payload)")
    archive = _xor(payload)
    ecs = _sub(archive, 6)
    if ecs is None:
        raise ValueError("save has no player data block")
    bgc = _sub(ecs, 1)
    death = _sub(bgc, 5) if bgc is not None else None
    total, chapters = 0, {}
    if death is not None:
        for n, w, v in _fields(death):
            if n == 1 and w == 0:
                total = v
            elif n == 2 and w == 2:
                entry = {n2: v2 for n2, w2, v2 in _fields(v) if w2 == 0}
                chapter_id = entry.get(1, 0)
                if chapter_id:
                    chapters[chapter_id // 10 if chapter_id % 10 == 0 else chapter_id] = entry.get(2, 0)
    return total, chapters


def read_death_count(path):
    """All-time death count stored in one save file."""
    return read_deaths(path)[0]


def steam_libraries():
    """Steam library folders on this PC (from the registry and libraryfolders.vdf)."""
    roots = []
    try:
        import winreg
        for hive, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    roots.append(Path(winreg.QueryValueEx(k, value)[0]))
            except OSError:
                pass
    except ImportError:
        pass
    libs = []
    for root in roots:
        libs.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r'"path"\s+"(.+?)"', text):
            libs.append(Path(m.group(1).replace("\\\\", "\\")))
    seen, out = set(), []
    for p in libs:
        key = str(p).lower().rstrip("\\/")
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def save_folders(extra=()):
    """Every SaveGames folder that could hold Wukong saves."""
    candidates = [Path(p) for p in extra]
    for lib in steam_libraries():
        for name in GAME_FOLDERS:
            candidates.append(lib / "steamapps" / "common" / name / "b1" / "Saved" / "SaveGames")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "b1" / "Saved" / "SaveGames")
    return [p for p in candidates if p.is_dir()]


def newest_save(folders):
    """The most recently written character save: the one being played. None if there is none."""
    best, best_time = None, -1
    for folder in folders:
        for pattern in ("*/ArchiveSaveFile.*.sav", "ArchiveSaveFile.*.sav"):
            for f in folder.glob(pattern):
                try:
                    t = f.stat().st_mtime_ns
                except OSError:
                    continue
                if t > best_time:
                    best, best_time = f, t
    return best


if __name__ == "__main__":
    folders = save_folders()
    print("save folders:", *folders, sep="\n  ")
    newest = newest_save(folders)
    for folder in folders:
        for f in sorted(folder.glob("*/ArchiveSaveFile.*.sav")):
            try:
                count, chapters = read_deaths(f)
            except (OSError, ValueError) as e:
                count, chapters = f"error: {e}", {}
            print(("* " if f == newest else "  ") + f"{count!s:>6}  {f}  chapters {chapters}")
