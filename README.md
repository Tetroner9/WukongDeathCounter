# Wukong Death Counter

An always-on-top death counter for Black Myth: Wukong. Clicks pass through it, and it counts deaths automatically.

**Download:** get [WukongDeathCounter.zip](https://github.com/Tetroner9/WukongDeathCounter/releases/latest/download/WukongDeathCounter.zip), unzip it and open `Wukong Death Counter.exe`. Windows only. The exe isn't code-signed, so Windows may warn you the first time: **More info > Run anyway**.

**From source:** double-click `Start Death Counter.bat` (Python 3, no extra packages).

**In game:** set Display Mode to **Borderless** or **Windowed**. Exclusive fullscreen hides every overlay.

## Automatic counting (default)

The game keeps its own death count for each character in its save file. The counter finds the save you're playing (the most recently written `ArchiveSaveFile.N.sav` in any Steam library) and shows that number. It updates a moment after the game saves following a death.

- **Total:** the character's all-time deaths, exactly as the game records them. It can't be reset, because it comes from the game.
- **Session:** the number of deaths since the counter was opened.
- **Chapter:** deaths in the chapter you last died in (at launch, the furthest chapter with deaths). The game stores this per chapter in the save. It counts per playthrough, so after New Game+ the chapter counts start again while the total keeps going.
- **Read-only:** the save is only ever read, never changed.
- **No save found:** it counts manually with F8 until one appears.
- **Saves in another folder:** add that folder to `"save_dirs"` in `deaths.json`.
- **Count by hand only:** set `"mode": "manual"` in `deaths.json`.

Save format: the death count is at archive field 6 → 1 → 5 → 1, and the chapter counts are the repeated field 6 → 1 → 5 → 2 (`{1: chapter id 10…60, 2: deaths}`). The archive is the save's payload, XOR-scrambled with a fixed 8-byte key. See `wukong_save.py`; run it on its own to list every save it finds and its death count.

## On stream (OBS)

Game Capture doesn't include the overlay, so the counter also serves itself as a web page with a clear background (`stream_page.py`). Start the counter, then in OBS add a **Browser** source with URL `http://127.0.0.1:8717`, width 460, height 312, and put it above Game Capture.

- The page is only reachable from this PC. If the counter closes, the page keeps its last number and reconnects when the counter is reopened.
- If OBS loaded the source before the counter was running, it stays blank: select the source and press **Refresh**.
- F9 hides the overlay on screen only, not on stream.
- Change the port with `"stream_port"` in `deaths.json` (`0` turns the page off).

## Taskbar window

The counter has a small window, minimised in the taskbar, with buttons for show/hide, move, the OBS link and quit. Closing it (or right-click > Close window in the taskbar) quits the counter. Problems such as a hotkey used by another program are shown there. Only one counter runs at a time: starting it again brings up this window.

## Hotkeys

| Hotkey | Action |
|---|---|
| F8 | +1 death (manual mode only) |
| Shift+F8 | undo (manual mode only, only deaths added this session) |
| F9 | show / hide |
| F10 | unlock to move: drag it, mouse wheel = size, right-click = menu (lock, copy OBS link, quit). F10 again to lock |
| Ctrl+Shift+F10 | quit |

There is no reset in the app. In manual mode, quit the counter and edit `"total"` in `deaths.json` to change it.

The manual total, position, size and mode are saved in `deaths.json` next to the script/exe.
To change a hotkey, edit `hotkeys` in `deaths.json` while the counter is closed. Examples: `"F7"`, `"ctrl+alt+D"`, `"num5"`, `"pause"`.

## Updates

On launch the exe asks GitHub for the latest release. If it is newer, the button in the taskbar window becomes **Update to version …**: it downloads the exe, checks it against the SHA-256 GitHub lists for it, swaps itself and reopens. Settings in `deaths.json` are kept. Set `"check_updates": false` to skip the check on launch; the button still works.

## Build and release

```
python release.py                          # builds dist\Wukong Death Counter.exe and .zip
python release.py --publish "what's new"   # builds and publishes a GitHub release
```

Needs `pip install pyinstaller` and the GitHub CLI. Before publishing, raise `VERSION` in `updater.py`, commit and push. `make_icon.py` redraws the icon (needs Pillow).

This is a fan-made tool, not affiliated with Game Science.
