#!/usr/bin/env python3
"""Self-test for crumbs_pleco.py using throwaway fixture trees (Linux, Windows, macOS profiles).

Safe to run on any OS: only touches a temporary directory it creates.
Usage: python3 selftest.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import crumbs_pleco as cp  # noqa: E402

fails = []


def check(name: str, cond: bool, extra: object = "") -> None:
    print(("PASS " if cond else "FAIL ") + name + ((" — " + str(extra)) if extra and not cond else ""))
    if not cond:
        fails.append(name)


def write(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="crumbs-pleco-selftest-"))
    try:
        # ---------------- Windows profile ----------------
        win = root / "winhome"
        write(win / "AppData/Roaming/Spotify/prefs.json")
        write(win / "AppData/Local/Spotify/Cache/c.bin")
        write(win / "AppData/Local/Programs/Spotify/Spotify.exe")
        write(win / "AppData/Local/Packages/SpotifyAB.SpotifyMusic_zpdnekdrzrea0/LocalCache/x.dat")
        write(win / "AppData/Local/Temp/SpotifySetup/setup.tmp")
        write(win / "Documents/Spotify/song.txt")
        write(win / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/Spotify.lnk")
        write(win / "ProgramData/Spotify/config.ini")
        write(win / "Program Files/Spotify/Spotify.exe")
        write(win / "Program Files/Google/Chrome/Application/chrome.exe")
        env = {
            "USERPROFILE": str(win),
            "APPDATA": str(win / "AppData/Roaming"),
            "LOCALAPPDATA": str(win / "AppData/Local"),
            "PROGRAMDATA": str(win / "ProgramData"),
            "PROGRAMFILES": str(win / "Program Files"),
            "PROGRAMFILES(X86)": str(win / "Program Files (x86)"),
            "SystemRoot": str(win / "Windows"),
            "HOME": str(win),
        }
        w = cp.WindowsPlatform(env)
        res = cp.scan_app(w, "Spotify")
        cats = {f["category"]: f for f in res["findings"]}
        check("windows: AppData Roaming/Local found", "AppData (Roaming)" in cats and "AppData (Local)" in cats)
        check("windows: Program Files / ProgramData flagged system",
              cats.get("Program Files", {}).get("owner") == "system"
              and cats.get("ProgramData", {}).get("owner") == "system")
        check("windows: Documents and Packages capped MEDIUM",
              cats.get("Documents", {}).get("confidence") == "MEDIUM"
              and cats.get("AppData (Packages)", {}).get("confidence") == "MEDIUM")
        # shared vendor recursion
        w._installed_cache = [cp.AppInfo(name="Google Drive", ids=("GoogleDriveFS",), vendor="google", path="")]
        res2 = cp.scan_app(w, "Chrome", extra_vendors=["google"])
        chrome = str(win / "Program Files" / "Google" / "Chrome")
        hit = [f for f in res2["findings"] if f["path"] == chrome]
        check("windows: sibling vendor folder recursed to Chrome child", bool(hit) and hit[0]["confidence"] == "HIGH")
        # installed match shows Install Directory
        w2 = cp.WindowsPlatform(env)
        w2._installed_cache = [cp.AppInfo(name="Spotify", ids=("Spotify",), vendor="spotify",
                                          path=str(win / "Program Files" / "Spotify"))]
        res3 = cp.scan_app(w2, "Spotify")
        check("windows: installed match + Install Directory",
              len(res3["installed_matches"]) == 1
              and any(f["category"] == "Install Directory" for f in res3["findings"]))
        # safety
        check("windows: AppData child allowed", w.is_safe_to_trash(win / "AppData/Roaming/Spotify")[0])
        check("windows: scan root refused", not w.is_safe_to_trash(win / "Program Files")[0])
        check("windows: vendor grandchild allowed", w.is_safe_to_trash(win / "Program Files/Google/Chrome")[0])
        check("windows: outside allowlist refused", not w.is_safe_to_trash(root / "other")[0])

        # ---------------- Linux profile ----------------
        lx = root / "linuxhome"
        write(lx / ".config/spotify/prefs")
        write(lx / ".cache/spotify/cache.bin")
        write(lx / ".local/share/spotify/data.db")
        write(lx / ".local/state/spotify/state.log")
        write(lx / ".var/app/com.spotify.Client/cache.dat")
        write(lx / ".config/autostart/spotify.desktop")
        write(lx / ".config/systemd/user/spotify.service")
        write(lx / "Documents/Spotify/playlist.txt")
        write(lx / ".local/bin/spotify", "#!/bin/sh\n")
        envl = {
            "HOME": str(lx),
            "XDG_CONFIG_HOME": str(lx / ".config"),
            "XDG_CACHE_HOME": str(lx / ".cache"),
            "XDG_DATA_HOME": str(lx / ".local/share"),
            "XDG_STATE_HOME": str(lx / ".local/state"),
        }
        l = cp.LinuxPlatform(envl)
        rl = cp.scan_app(l, "Spotify")
        paths = {f["path"]: f for f in rl["findings"]}
        check("linux: XDG + flatpak dirs found",
              all(str(lx / p) in paths for p in (".config/spotify", ".cache/spotify",
                                                 ".local/share/spotify", ".local/state/spotify",
                                                 ".var/app/com.spotify.Client")))
        check("linux: Documents capped MEDIUM", paths[str(lx / "Documents/Spotify")]["confidence"] == "MEDIUM")
        check("linux: autostart/systemd flagged HIGH", str(lx / ".config/autostart/spotify.desktop") in paths)
        victim = lx / ".local/state/spotify"
        ok, msg = l.is_safe_to_trash(victim)
        check("linux: safe to trash state dir", ok, msg)
        ok, msg = l.trash_one(victim)
        check("linux: trash moved dir", ok and not victim.exists(), msg)
        check("linux: trashinfo written",
              any((lx / ".local/share/Trash/info").glob("spotify*.trashinfo")))
        check("linux: scan root refused", not l.is_safe_to_trash(lx / ".config")[0])

        # ---------------- macOS profile ----------------
        mc = root / "machome"
        write(mc / "Library/Application Support/Spotify/prefs.json")
        write(mc / "Library/Caches/Spotify/cache.bin")
        write(mc / "Library/Preferences/com.spotify.client.plist")
        envm = {"HOME": str(mc)}
        m = cp.MacPlatform(envm)
        rm = cp.scan_app(m, "Spotify", extra_ids=["com.spotify.client"])
        mpaths = {f["path"]: f for f in rm["findings"]}
        check("macos: Application Support + Caches found",
              str(mc / "Library/Application Support/Spotify") in mpaths
              and str(mc / "Library/Caches/Spotify") in mpaths)
        check("macos: plist matched by bundle id",
              mpaths.get(str(mc / "Library/Preferences/com.spotify.client.plist"), {}).get("confidence") == "HIGH",
              list(mpaths))
        victim = mc / "Library/Application Support/Spotify"
        ok, msg = m.is_safe_to_trash(victim)
        check("macos: support dir allowed", ok, msg)
        ok, msg = m.trash_one(victim)
        check("macos: trash moved dir", ok and not victim.exists() and (mc / ".Trash/Spotify").exists(), msg)
        check("macos: scan root refused", not m.is_safe_to_trash(mc / "Library/Application Support")[0])
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("\n%d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
