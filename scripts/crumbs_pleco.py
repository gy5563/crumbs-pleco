#!/usr/bin/env python3
"""crumbs-pleco — cross-platform app leftover scanner and safe Trash mover.

Finds files and folders left behind by an app on macOS, Windows and Linux,
classifies each match by confidence, and moves only user-approved paths to
the OS Trash / Recycle Bin. Python 3.9+ standard library only.

Subcommands
    scan <App Name>      dry-run report (never deletes anything)
    trash <path> ...     move explicitly named paths to Trash / Recycle Bin
    where                show the scan roots for this machine
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import quote

VERSION = "0.2.0"


# ---------------------------------------------------------------------------
# text / path helpers
# ---------------------------------------------------------------------------

def tokenize(text: str) -> List[str]:
    """Split on separators and CamelCase boundaries into lowercase tokens."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    return [t.lower() for t in re.split(r"[^A-Za-z0-9]+", s) if t]


def compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


_SUFFIXES = (
    ".savedstate", ".plist", ".app", ".log", ".cache", ".db", ".sqlite3", ".sqlite",
    ".framework", ".prefpane", ".qlgenerator", ".plugin", ".component", ".appex",
    ".vst3", ".vst", ".driver", ".kext", ".binarycookies", ".service", ".timer",
    ".desktop", ".lnk", ".ini", ".cfg", ".conf", ".backup", ".old", ".tmp", ".bak",
    ".json", ".xml", ".dat", ".pid", ".lock", ".dll", ".exe", ".chm", ".pdb",
    ".msi", ".zip", ".localized",
)


def strip_suffixes(name: str) -> str:
    low = name.lower()
    changed = True
    while changed:
        changed = False
        for sfx in _SUFFIXES:
            if low.endswith(sfx) and len(name) > len(sfx) + 1:
                name = name[: -len(sfx)]
                low = name.lower()
                changed = True
                break
    return name


GENERIC_VENDOR_TOKENS = {
    "com", "org", "net", "io", "app", "co", "dev", "me", "us", "uk", "de", "cn",
    "inc", "llc", "ltd", "corp", "company", "software", "technologies", "tech",
    "labs", "studio", "studios", "desktop", "client", "helper", "agent", "daemon",
    "updater", "launcher", "service", "macos", "mac", "osx", "darwin", "browser",
    "pro", "lite", "free", "plus", "beta", "nightly", "canary", "the", "limited",
    "gmbh", "sarl", "bv", "ab", "ag", "sa", "srl", "plc", "pty", "kg", "oy", "as",
}

REVERSE_PREFIXES = {
    "com", "org", "net", "io", "co", "us", "de", "uk", "me", "app", "dev", "ai",
    "gg", "tv", "company", "in", "info", "ru", "edu", "gov", "fr", "jp", "ca",
    "au", "nl", "se", "no", "fi", "es", "it", "pl", "kr", "cn", "tw", "hk", "ch",
    "at", "be", "cz", "dk", "ee", "eu", "gr", "hu", "id", "ie", "il", "ir", "lt",
    "lv", "mx", "my", "nz", "ph", "pt", "ro", "sa", "sg", "sk", "th", "tr", "ua",
    "vn", "za", "biz", "xyz", "cloud", "page", "link", "site", "online", "tech",
}

# filesystem noise that is never an app leftover
GLOBAL_IGNORE = {
    ".ds_store", "desktop.ini", "thumbs.db", "icon\r", "$recycle.bin",
    "system volume information", ".localized", ".spotlight-v100", ".fseventsd",
    ".trashes", ".appledoublefile", ".temporaryitems",
}

INSTALLED_NOTES = {
    "macos": "app still installed — uninstall it first or drag it to Trash",
    "windows": "app still installed — uninstall via Settings > Apps first",
    "linux": "app install directory still present — remove it here or with the package manager",
}


def fmt_bytes(size: int) -> str:
    if size < 0:
        return "unknown"
    units = ["B", "KB", "MB", "GB", "TB"]
    val = float(size)
    for unit in units:
        if val < 1024.0 or unit == units[-1]:
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{size} B"


def dir_size(path: Path) -> int:
    """Total file size below a path, ignoring symlinks; -1 when unreadable."""
    try:
        st = os.lstat(path)
    except OSError:
        return -1
    if not path.is_dir() or path.is_symlink():
        return st.st_size
    total = 0
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def run_cmd(cmd: Sequence[str], timeout: int = 10) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return proc.stdout or ""
    except Exception:
        return ""


def norm_path(p: Any) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def is_within(child: Path, parent: Path) -> bool:
    c, p = norm_path(child), norm_path(parent)
    if c == p:
        return False
    return c.startswith(p.rstrip(os.sep) + os.sep)


def is_reverse_dns(name: str) -> bool:
    parts = [p for p in (name or "").lower().split(".") if p]
    return len(parts) >= 2 and parts[0] in REVERSE_PREFIXES


def extract_vendor_from_id(identifier: str) -> Optional[str]:
    ident = (identifier or "").lower().strip()
    m = re.match(r"^[a-z0-9]{10}\.(.+)$", ident)  # Team-ID prefixed id
    if m:
        ident = m.group(1)
    parts = [p for p in ident.split(".") if p]
    if len(parts) >= 2 and parts[0] in REVERSE_PREFIXES:
        cand = parts[1]
        if cand not in GENERIC_VENDOR_TOKENS and len(cand) >= 3:
            return cand
        if len(parts) >= 3:
            cand = parts[2]
            if cand not in GENERIC_VENDOR_TOKENS and len(cand) >= 3:
                return cand
    return None


def tokens_match_ordered(query_tokens: List[str], target_tokens: List[str]) -> bool:
    if not query_tokens or len(query_tokens) > len(target_tokens):
        return False
    qlen = len(query_tokens)
    for i in range(len(target_tokens) - qlen + 1):
        if target_tokens[i : i + qlen] == query_tokens:
            return True
    return False


def cap_conf(conf: str, ceiling: str) -> str:
    order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
    return ceiling if order.get(conf, 0) > order.get(ceiling, 2) else conf


# ---------------------------------------------------------------------------
# data model
# ---------------------------------------------------------------------------

@dataclass
class AppInfo:
    name: str
    path: str = ""
    ids: Tuple[str, ...] = ()
    names: Tuple[str, ...] = ()
    vendor: str = ""


@dataclass
class ScanDir:
    category: str
    path: Path
    recurse_vendor: bool = False


# ---------------------------------------------------------------------------
# platform base
# ---------------------------------------------------------------------------

class Platform:
    key = "generic"
    label = "Generic"

    def __init__(self, env: Optional[Dict[str, str]] = None):
        self.env = dict(env) if env is not None else dict(os.environ)
        home = self.env.get("HOME") or self.env.get("USERPROFILE") or str(Path.home())
        self.home = Path(home).expanduser()
        self.scan_dirs: List[ScanDir] = []
        self.bin_dirs: List[Tuple[str, Path]] = []
        self.protected: Set[str] = set()
        self.app_roots: List[Path] = []
        self._safe_roots: List[Path] = []
        self._installed_cache: Optional[List[AppInfo]] = None

    # -- discovery -----------------------------------------------------------
    def discover_installed(self) -> List[AppInfo]:
        return []

    def receipts(self, q_compact: str, q_tokens: List[str], ids_lower: Set[str]) -> List[str]:
        return []

    def running_processes(self, q_tokens: List[str], ids_lower: Set[str],
                          names_compact: Set[str]) -> List[Dict[str, str]]:
        return _ps_processes(q_tokens, ids_lower, names_compact)

    def extra_scan(self, q_compact: str, q_tokens: List[str], ctx: "MatchContext") -> List[Dict[str, Any]]:
        return []

    def infer_ids(self, q_compact: str, q_tokens: List[str], include_system: bool) -> Set[str]:
        inferred: Set[str] = set()
        for sd in self.scan_dirs:
            d = sd.path
            if not d.is_dir():
                continue
            try:
                entries = list(os.scandir(d))
            except OSError:
                continue
            for entry in entries:
                stem = strip_suffixes(entry.name)
                if "." not in stem or not is_reverse_dns(stem):
                    continue
                if not include_system and self.is_os_component(stem):
                    continue
                parts = [p for p in stem.split(".") if p]
                if len(parts) < 3:
                    continue
                if any(compact(p) == q_compact for p in parts[1:]) or (
                    len(q_tokens) >= 2 and tokens_match_ordered(q_tokens, tokenize(stem))
                ):
                    inferred.add(stem)
        return inferred

    def find_uninstallers(self, app_path: Path, app_tokens: List[str]) -> List[str]:
        return []

    # -- OS component filter --------------------------------------------------
    def is_os_component(self, name: str) -> bool:
        return False

    # -- privilege / ownership ------------------------------------------------
    def owner_label(self, path: Path) -> str:
        try:
            return "root" if os.lstat(path).st_uid == 0 else "user"
        except OSError:
            return "unknown"

    def is_privileged(self, path: Path) -> bool:
        try:
            return os.lstat(path).st_uid == 0
        except OSError:
            return False

    def privilege_note(self, path: Path) -> Optional[str]:
        if self.is_privileged(path):
            if self.key == "windows":
                return "system location — may need Administrator"
            return "root-owned — requires sudo"
        return None

    # -- trash safety ---------------------------------------------------------
    def _allowed_parents(self) -> Set[str]:
        s = {norm_path(self.home)}
        for sd in self.scan_dirs:
            s.add(norm_path(sd.path))
        for _, d in self.bin_dirs:
            s.add(norm_path(d))
        for r in self.app_roots + self._safe_roots:
            s.add(norm_path(r))
        return s

    def _grandchild_parents(self) -> Set[str]:
        return {norm_path(sd.path) for sd in self.scan_dirs if sd.recurse_vendor}

    def _forbidden_targets(self) -> Set[str]:
        forbidden = {
            norm_path(self.home), "/", norm_path("/Applications"), norm_path("/Library"),
            norm_path("/System"), norm_path("/Users"), norm_path("/usr"), norm_path("/etc"),
            norm_path("/var"), norm_path("/opt"), norm_path("/tmp"),
            norm_path("/usr/share"), norm_path("/usr/lib"), norm_path("/usr/local"),
        }
        for sd in self.scan_dirs:
            forbidden.add(norm_path(sd.path))
        for r in self.app_roots + self._safe_roots + [d for _, d in self.bin_dirs]:
            forbidden.add(norm_path(r))
        return forbidden

    def is_safe_to_trash(self, target: Path) -> Tuple[bool, str]:
        if not target.exists() and not target.is_symlink():
            return False, "path does not exist"
        if target.name.lower() in self.protected or target.name.lower() in GLOBAL_IGNORE:
            return False, f"protected name: {target.name}"
        if norm_path(target) in self._forbidden_targets():
            return False, "refusing to trash a scan root or system folder"
        parent = norm_path(target.parent)
        grandparent = norm_path(target.parent.parent)
        allowed = parent in self._allowed_parents() or grandparent in self._grandchild_parents()
        if not allowed:
            return False, f"parent folder not in trash allowlist: {target.parent}"
        return True, "ok"

    def trash_one(self, target: Path) -> Tuple[bool, str]:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# shared process list for POSIX systems
# ---------------------------------------------------------------------------

def _ps_processes(q_tokens: List[str], ids_lower: Set[str], names_compact: Set[str]) -> List[Dict[str, str]]:
    out = run_cmd(["ps", "-axo", "pid=,comm="])
    procs: List[Dict[str, str]] = []
    my_pid = str(os.getpid())
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        pid, comm = parts
        if pid == my_pid:
            continue
        base = Path(comm).name
        base_compact = compact(base)
        base_tokens = tokenize(base)
        if any(t in base_tokens for t in ("helper", "renderer", "crashpad", "gpu")):
            continue  # collapse subprocess noise (browser helpers etc.)
        matched = False
        if any(ac == base_compact and len(ac) >= 3 for ac in names_compact):
            matched = True
        elif len(q_tokens) >= 2 and tokens_match_ordered(q_tokens, base_tokens):
            matched = True
        elif len(q_tokens) == 1 and len(q_tokens[0]) >= 4 and q_tokens[0] in base_tokens:
            matched = True
        elif any(bid in comm.lower() for bid in ids_lower if len(bid) >= 6):
            matched = True
        if matched and "crumbs_pleco" not in comm and "crumbs-pleco" not in comm:
            procs.append({"pid": pid, "comm": comm})
    return procs


# ---------------------------------------------------------------------------
# macOS
# ---------------------------------------------------------------------------

class MacPlatform(Platform):
    key = "macos"
    label = "macOS"

    def __init__(self, env: Optional[Dict[str, str]] = None):
        super().__init__(env)
        self._build()

    def _build(self) -> None:
        H = self.home
        UL = H / "Library"
        SL = Path("/Library")
        self.protected = {
            ".trash", "trash", ".ssh", ".gnupg", ".hermes", ".local", ".config", ".cache",
            ".zshrc", ".zprofile", ".zshenv", ".bashrc", ".bash_profile", ".profile",
            ".gitconfig", ".npmrc", ".netrc", ".ds_store", "apple", "clouddocs",
            "mobile documents", "preferences", "caches", "application support", "containers",
            "group containers", "logs", "launchagents", "launchdaemons", "system",
            "library", "documents", "desktop", "downloads", "movies", "music", "pictures",
            "public", "applications", "bin", "sbin", "users", "etc", "var", "tmp", "private",
            "utilities", "node_modules",
        }
        self.scan_dirs = [
            ScanDir("Application Support", UL / "Application Support", True),
            ScanDir("Caches", UL / "Caches", True),
            ScanDir("Preferences", UL / "Preferences"),
            ScanDir("Preferences (ByHost)", UL / "Preferences" / "ByHost"),
            ScanDir("Containers", UL / "Containers"),
            ScanDir("Group Containers", UL / "Group Containers"),
            ScanDir("Saved Application State", UL / "Saved Application State"),
            ScanDir("HTTPStorages", UL / "HTTPStorages"),
            ScanDir("WebKit", UL / "WebKit"),
            ScanDir("Application Scripts", UL / "Application Scripts"),
            ScanDir("Cookies", UL / "Cookies"),
            ScanDir("LaunchAgents", UL / "LaunchAgents"),
            ScanDir("Logs", UL / "Logs", True),
            ScanDir("QuickLook", UL / "QuickLook"),
            ScanDir("Services", UL / "Services"),
            ScanDir("PreferencePanes", UL / "PreferencePanes"),
            ScanDir("Screen Savers", UL / "Screen Savers"),
            ScanDir("Input Methods", UL / "Input Methods"),
            ScanDir("Audio Plug-Ins (Components)", UL / "Audio" / "Plug-Ins" / "Components"),
            ScanDir("Audio Plug-Ins (VST)", UL / "Audio" / "Plug-Ins" / "VST"),
            ScanDir("Audio Plug-Ins (VST3)", UL / "Audio" / "Plug-Ins" / "VST3"),
            ScanDir("Documents", H / "Documents"),
            ScanDir("Mobile Documents (iCloud)", UL / "Mobile Documents"),
            ScanDir("XDG Config", H / ".config"),
            ScanDir("XDG Cache", H / ".cache"),
            ScanDir("XDG Data", H / ".local" / "share"),
            ScanDir("XDG State", H / ".local" / "state"),
            ScanDir("System Application Support", SL / "Application Support", True),
            ScanDir("System Caches", SL / "Caches", True),
            ScanDir("System Preferences", SL / "Preferences"),
            ScanDir("System LaunchAgents", SL / "LaunchAgents"),
            ScanDir("System LaunchDaemons", SL / "LaunchDaemons"),
            ScanDir("PrivilegedHelperTools", SL / "PrivilegedHelperTools"),
            ScanDir("System Logs", SL / "Logs", True),
            ScanDir("System PreferencePanes", SL / "PreferencePanes"),
            ScanDir("System QuickLook", SL / "QuickLook"),
            ScanDir("System Frameworks", SL / "Frameworks"),
            ScanDir("System ScriptingAdditions", SL / "ScriptingAdditions"),
            ScanDir("System Internet Plug-Ins", SL / "Internet Plug-Ins"),
            ScanDir("System Audio Plug-Ins (Components)", SL / "Audio" / "Plug-Ins" / "Components"),
            ScanDir("System Audio Plug-Ins (VST)", SL / "Audio" / "Plug-Ins" / "VST"),
            ScanDir("System Audio Plug-Ins (VST3)", SL / "Audio" / "Plug-Ins" / "VST3"),
            ScanDir("System Audio Plug-Ins (HAL)", SL / "Audio" / "Plug-Ins" / "HAL"),
            ScanDir("System Extensions (kext)", SL / "Extensions"),
            ScanDir("Developer", UL / "Developer"),
        ]
        self.bin_dirs = [
            ("User CLI Bin", H / ".local" / "bin"),
            ("Local CLI Bin", Path("/usr/local/bin")),
            ("Homebrew Bin", Path("/opt/homebrew/bin")),
        ]
        self.app_roots = [Path("/Applications"), H / "Applications", Path("/System/Applications")]
        self._safe_roots = [H / "Applications", Path("/Applications"), H / ".local" / "bin",
                            Path("/usr/local/bin"), Path("/opt/homebrew/bin")]

    # ---- discovery ---------------------------------------------------------
    def discover_installed(self) -> List[AppInfo]:
        if self._installed_cache is not None:
            return self._installed_cache
        apps: List[AppInfo] = []
        seen: Set[str] = set()
        for root in self.app_roots:
            self._walk_apps(root, 0, apps, seen)
        self._installed_cache = apps
        return apps

    def _walk_apps(self, root: Path, depth: int, apps: List[AppInfo], seen: Set[str]) -> None:
        if depth > 4 or not root.is_dir():
            return
        try:
            entries = list(os.scandir(root))
        except OSError:
            return
        for entry in entries:
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if not is_dir:
                continue
            p = Path(entry.path)
            if entry.name.endswith(".app"):
                info = self._read_app(p)
                if info and norm_path(p) not in seen:
                    seen.add(norm_path(p))
                    apps.append(info)
                    for sub in ("Contents/Library/LoginItems", "Contents/XPCServices", "Contents/Helpers"):
                        d = p / sub
                        if d.is_dir():
                            self._walk_apps(d, depth + 1, apps, seen)
            elif entry.name not in ("Frameworks", "PlugIns", "Resources", "MacOS", "Versions") and depth < 2:
                # vendor folder such as /Applications/Adobe Photoshop/
                self._walk_apps(p, depth + 1, apps, seen)

    def _read_app(self, app_path: Path) -> Optional[AppInfo]:
        plist_path = app_path / "Contents" / "Info.plist"
        if not plist_path.is_file():
            return None
        try:
            import plistlib
            with plist_path.open("rb") as fh:
                data = plistlib.load(fh)
        except Exception:
            return None
        bid = str(data.get("CFBundleIdentifier", "") or "").strip()
        names: List[str] = [app_path.stem]
        for key in ("CFBundleName", "CFBundleDisplayName", "CFBundleExecutable"):
            v = str(data.get(key, "") or "").strip()
            if v and v not in names:
                names.append(v)
        return AppInfo(name=app_path.stem, path=str(app_path), ids=(bid,) if bid else (),
                       names=tuple(names), vendor=extract_vendor_from_id(bid) or "")

    def find_uninstallers(self, app_path: Path, app_tokens: List[str]) -> List[str]:
        found: List[str] = []
        roots = [app_path / "Contents" / "Resources", app_path / "Contents" / "Helpers"]
        if app_path.parent not in (Path("/Applications"), self.home / "Applications"):
            roots.append(app_path.parent)
        for root in roots:
            if not root.is_dir():
                continue
            try:
                for entry in os.scandir(root):
                    if "uninstall" in entry.name.lower():
                        found.append(entry.path)
            except OSError:
                continue
        for apps_dir in (Path("/Applications"), self.home / "Applications"):
            if not apps_dir.is_dir():
                continue
            try:
                for entry in os.scandir(apps_dir):
                    low = entry.name.lower()
                    if "uninstall" in low and all(t in tokenize(entry.name) for t in app_tokens if len(t) >= 3):
                        found.append(entry.path)
            except OSError:
                continue
        return sorted(set(found))

    def receipts(self, q_compact: str, q_tokens: List[str], ids_lower: Set[str]) -> List[str]:
        out = run_cmd(["pkgutil", "--pkgs"])
        found: List[str] = []
        for line in out.splitlines():
            pkg = line.strip()
            if not pkg or self.is_os_component(pkg):
                continue
            pl = pkg.lower()
            if any(pl == b or pl.startswith(b + ".") for b in ids_lower) or (
                tokens_match_ordered(q_tokens, tokenize(pkg)) and len(q_compact) >= 4
            ):
                found.append(pkg)
        return sorted(set(found))

    def is_os_component(self, name: str) -> bool:
        low = name.lower()
        return low.startswith("com.apple.") or low == "com.apple" or ".com.apple." in low

    # ---- trash ---------------------------------------------------------------
    def trash_one(self, target: Path) -> Tuple[bool, str]:
        trash = self.home / ".Trash"
        trash.mkdir(parents=True, exist_ok=True)
        size = dir_size(target)
        dest = trash / target.name
        if dest.exists() or dest.is_symlink():
            stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            dest = trash / f"{target.name}.{stamp}"
            counter = 1
            while dest.exists() or dest.is_symlink():
                dest = trash / f"{target.name}.{stamp}.{counter}"
                counter += 1
        shutil.move(str(target), str(dest))
        return True, f"{dest} ({fmt_bytes(size)})"


# ---------------------------------------------------------------------------
# Linux
# ---------------------------------------------------------------------------

class LinuxPlatform(Platform):
    key = "linux"
    label = "Linux"

    def __init__(self, env: Optional[Dict[str, str]] = None):
        super().__init__(env)
        self._build()

    def _build(self) -> None:
        H = self.home
        E = self.env
        self.xdg_config = Path(E.get("XDG_CONFIG_HOME") or (H / ".config"))
        self.xdg_cache = Path(E.get("XDG_CACHE_HOME") or (H / ".cache"))
        self.xdg_data = Path(E.get("XDG_DATA_HOME") or (H / ".local" / "share"))
        self.xdg_state = Path(E.get("XDG_STATE_HOME") or (H / ".local" / "state"))
        self.protected = {
            ".config", ".cache", ".local", ".ssh", ".gnupg", ".mozilla", ".bashrc",
            ".zshrc", ".profile", ".bash_profile", ".gitconfig", "config", "cache",
            "local", "share", "state", "bin", "applications", "desktop", "documents",
            "downloads", "music", "pictures", "videos", "public", "templates", "snap",
            ".var", "autostart", "systemd", "opt", "etc", "var", "usr", "tmp", "lib",
            "node_modules",
        }
        self.scan_dirs = [
            ScanDir("Config", self.xdg_config, True),
            ScanDir("Cache", self.xdg_cache, True),
            ScanDir("Local Share", self.xdg_data, True),
            ScanDir("Local State", self.xdg_state, True),
            ScanDir("Autostart", self.xdg_config / "autostart"),
            ScanDir("Systemd User Units", self.xdg_config / "systemd" / "user", True),
            ScanDir("Documents", H / "Documents"),
            ScanDir("Flatpak (user)", H / ".var" / "app"),
            ScanDir("Snap (user)", H / "snap"),
            ScanDir("Opt", Path("/opt"), True),
            ScanDir("System Share", Path("/usr/share")),
            ScanDir("System Applications", Path("/usr/share/applications")),
            ScanDir("System Icons", Path("/usr/share/icons")),
            ScanDir("System Pixmaps", Path("/usr/share/pixmaps")),
            ScanDir("Local Share (system)", Path("/usr/local/share")),
            ScanDir("Systemd System Units", Path("/etc/systemd/system"), True),
            ScanDir("Systemd System Units", Path("/usr/lib/systemd/system")),
            ScanDir("XDG Autostart (system)", Path("/etc/xdg/autostart")),
            ScanDir("Flatpak (system)", Path("/var/lib/flatpak/app")),
            ScanDir("Snap (system)", Path("/var/lib/snapd/desktop/applications")),
            ScanDir("Var Cache", Path("/var/cache"), True),
            ScanDir("Etc", Path("/etc")),
        ]
        self.bin_dirs = [
            ("User CLI Bin", H / ".local" / "bin"),
            ("User CLI Bin", H / "bin"),
            ("Local CLI Bin", Path("/usr/local/bin")),
            ("System CLI Bin", Path("/usr/bin")),
            ("Snap CLI Bin", Path("/snap/bin")),
        ]
        self.desktop_dirs = [
            self.xdg_data / "applications",
            Path("/usr/share/applications"),
            Path("/usr/local/share/applications"),
            Path("/var/lib/flatpak/exports/share/applications"),
            self.xdg_data / "flatpak" / "exports" / "share" / "applications",
            Path("/var/lib/snapd/desktop/applications"),
        ]
        self.app_roots = []
        self._safe_roots = []

    # ---- discovery ---------------------------------------------------------
    def discover_installed(self) -> List[AppInfo]:
        if self._installed_cache is not None:
            return self._installed_cache
        apps: List[AppInfo] = []
        seen_names: Set[str] = set()

        def add(info: AppInfo) -> None:
            key = compact(info.name) + "|" + "|".join(sorted(i.lower() for i in info.ids))
            if key in seen_names:
                return
            seen_names.add(key)
            apps.append(info)

        for d in self.desktop_dirs:
            if not d.is_dir():
                continue
            try:
                entries = sorted(os.scandir(d), key=lambda e: e.name)
            except OSError:
                continue
            for entry in entries:
                if not entry.name.endswith(".desktop") or not entry.is_file(follow_symlinks=False):
                    continue
                info = self._parse_desktop(Path(entry.path))
                if info:
                    add(info)

        for d in (Path("/var/lib/flatpak/app"), self.xdg_data / "flatpak" / "app",
                  Path("/var/lib/flatpak/exports/share/applications")):
            if d.is_dir():
                for e in self._dir_children(d):
                    if not e.name.endswith(".desktop"):
                        add(AppInfo(name=e.name, path=str(e), ids=(e.name,)))
        for d in (Path("/var/lib/snapd/snaps"), Path("/snap"), self.home / "snap"):
            if d.is_dir():
                for e in self._dir_children(d):
                    n = strip_suffixes(e.name)
                    add(AppInfo(name=n, path=str(e), ids=(n,)))

        for opt in self._dir_children(Path("/opt")):
            add(AppInfo(name=opt.name, path=str(opt)))

        for pkg in self._package_names():
            add(AppInfo(name=pkg, ids=(pkg,)))

        self._installed_cache = apps
        return apps

    def _dir_children(self, d: Path) -> List[Path]:
        if not d.is_dir():
            return []
        try:
            return [Path(e.path) for e in os.scandir(d) if e.is_dir(follow_symlinks=False)]
        except OSError:
            return []

    def _parse_desktop(self, p: Path) -> Optional[AppInfo]:
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return None
        kv: Dict[str, str] = {}
        in_entry = False
        for line in lines:
            s = line.strip()
            if s.startswith("["):
                in_entry = s == "[Desktop Entry]"
                continue
            if in_entry and "=" in s and not s.startswith("#"):
                k, v = s.split("=", 1)
                kv.setdefault(k.strip(), v.strip())
        if kv.get("Type") not in (None, "Application") and "Name" not in kv:
            return None
        name = kv.get("Name") or p.stem
        exe = ""
        exec_ = kv.get("Exec", "")
        if exec_:
            try:
                parts = shlex.split(exec_)
            except ValueError:
                parts = exec_.split()
            while parts and "=" in parts[0] and not parts[0].startswith("/"):
                parts.pop(0)
            if parts:
                exe = Path(parts[0]).name
        ids = [p.stem]
        wmclass = kv.get("StartupWMClass", "")
        icon = kv.get("Icon", "")
        if wmclass:
            ids.append(wmclass)
        if is_reverse_dns(icon):
            ids.append(icon)
        names = []
        for n in (name, exe, icon):
            if n and n not in names:
                names.append(n)
        return AppInfo(name=name, path=str(p), ids=tuple(ids), names=tuple(names),
                       vendor=extract_vendor_from_id(p.stem) or "")

    def _package_names(self) -> List[str]:
        names: List[str] = []
        cmds = [
            ["dpkg-query", "-W", "-f", "${Package}\n"],
            ["rpm", "-qa", "--qf", "%{NAME}\n"],
            ["pacman", "-Qq"],
        ]
        for cmd in cmds:
            if shutil.which(cmd[0]):
                out = run_cmd(cmd, timeout=15)
                if out:
                    names.extend(line.strip() for line in out.splitlines() if line.strip())
        return names

    def receipts(self, q_compact: str, q_tokens: List[str], ids_lower: Set[str]) -> List[str]:
        found: List[str] = []
        for pkg in self._package_names():
            base = pkg.split(":")[0]
            if compact(base) == q_compact or (len(q_tokens) >= 2 and tokens_match_ordered(q_tokens, tokenize(base))):
                found.append(f"package: {pkg}")
        for i in sorted(ids_lower):
            if is_reverse_dns(i):
                for d in (Path("/var/lib/flatpak/app"), self.xdg_data / "flatpak" / "app"):
                    if (d / i).exists():
                        found.append(f"flatpak: {i}")
        return sorted(set(found))

    def running_processes(self, q_tokens: List[str], ids_lower: Set[str],
                          names_compact: Set[str]) -> List[Dict[str, str]]:
        return _ps_processes(q_tokens, ids_lower, names_compact)

    # ---- trash (FreeDesktop Trash spec) -------------------------------------
    def trash_one(self, target: Path) -> Tuple[bool, str]:
        trash = self.xdg_data / "Trash"
        files_dir = trash / "files"
        info_dir = trash / "info"
        files_dir.mkdir(parents=True, exist_ok=True)
        info_dir.mkdir(parents=True, exist_ok=True)
        size = dir_size(target)
        name = target.name
        dest = files_dir / name
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        if dest.exists() or dest.is_symlink() or (info_dir / (name + ".trashinfo")).exists():
            name = f"{target.name}.{stamp}"
            dest = files_dir / name
            counter = 1
            while dest.exists() or dest.is_symlink() or (info_dir / (name + ".trashinfo")).exists():
                name = f"{target.name}.{stamp}.{counter}"
                dest = files_dir / name
                counter += 1
        original = os.path.abspath(str(target))
        date = _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        trashinfo = f"[Trash Info]\nPath={quote(original, safe='/')}\nDeletionDate={date}\n"
        try:
            (info_dir / (name + ".trashinfo")).write_text(trashinfo, encoding="utf-8")
            shutil.move(str(target), str(dest))
        except Exception:
            try:
                (info_dir / (name + ".trashinfo")).unlink()
            except OSError:
                pass
            raise
        return True, f"{dest} ({fmt_bytes(size)})"


# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------

class WindowsPlatform(Platform):
    key = "windows"
    label = "Windows"

    def __init__(self, env: Optional[Dict[str, str]] = None):
        super().__init__(env)
        self._build()

    def _build(self) -> None:
        H = self.home
        E = self.env

        def envpath(name: str, default: Path) -> Path:
            v = E.get(name)
            return Path(v) if v else default

        self.appdata = envpath("APPDATA", H / "AppData" / "Roaming")
        self.localappdata = envpath("LOCALAPPDATA", H / "AppData" / "Local")
        self.program_data = envpath("PROGRAMDATA", Path("C:/ProgramData"))
        self.program_files = envpath("PROGRAMFILES", Path("C:/Program Files"))
        self.program_files_x86 = envpath("PROGRAMFILES(X86)", Path("C:/Program Files (x86)"))
        self.windir = envpath("SystemRoot", Path("C:/Windows"))
        self.protected = {
            "windows", "windowsapps", "users", "public", "default", "default user",
            "all users", "appdata", "application data", "local settings", "documents",
            "desktop", "downloads", "library", "program files", "program files (x86)",
            "programdata", "common files", "packages", "temp", "start menu", "startup",
            "system32", "syswow64", "microsoft", "boot", "perflogs", "recovery",
            "$recycle.bin", "system volume information", "config.msi", "msocache",
            "onedrivetemp", "node_modules", "temp", "inetcache", "history", "tmp",
            "saved games", "favorites", "links", "contacts", "searches", "videos",
            "music", "pictures", "netcache", "cookie", "cookies",
        }
        self.scan_dirs = [
            ScanDir("AppData (Roaming)", self.appdata, True),
            ScanDir("AppData (Local)", self.localappdata, True),
            ScanDir("AppData (Local Programs)", self.localappdata / "Programs"),
            ScanDir("AppData (Packages)", self.localappdata / "Packages"),
            ScanDir("ProgramData", self.program_data, True),
            ScanDir("Program Files", self.program_files, True),
            ScanDir("Program Files (x86)", self.program_files_x86, True),
            ScanDir("Documents", H / "Documents"),
            ScanDir("Startup (user)", self.appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"),
            ScanDir("Startup (all users)", self.program_data / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"),
            ScanDir("Temp (Local)", self.localappdata / "Temp"),
        ]
        self.bin_dirs = []
        self.app_roots = [self.program_files, self.program_files_x86, self.localappdata / "Programs"]
        self._safe_roots = [self.appdata, self.localappdata, self.program_data,
                            self.program_files, self.program_files_x86]
        self._uninstall_entries: List[Dict[str, str]] = []

    # ---- registry helpers ---------------------------------------------------
    def _query_uninstall(self) -> List[Dict[str, str]]:
        if self._uninstall_entries:
            return self._uninstall_entries
        entries: List[Dict[str, str]] = []
        try:
            import winreg  # type: ignore
        except Exception:
            return entries
        roots = [
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall", "HKCU"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM"),
        ]
        for hive, path, hive_name in roots:
            try:
                key = winreg.OpenKey(hive, path)
            except OSError:
                continue
            with key:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(key, i)
                    except OSError:
                        break
                    i += 1
                    vals: Dict[str, str] = {}
                    try:
                        sk = winreg.OpenKey(key, sub)
                    except OSError:
                        continue
                    with sk:
                        for vn in ("DisplayName", "DisplayVersion", "Publisher", "InstallLocation", "DisplayIcon"):
                            try:
                                v, _t = winreg.QueryValueEx(sk, vn)
                                vals[vn] = str(v).strip() if v is not None else ""
                            except OSError:
                                vals[vn] = ""
                    if not vals.get("DisplayName"):
                        continue
                    entries.append({"key": sub, "hive": hive_name, "path": path, **vals})
        self._uninstall_entries = entries
        return entries

    def discover_installed(self) -> List[AppInfo]:
        if self._installed_cache is not None:
            return self._installed_cache
        apps: List[AppInfo] = []
        for e in self._query_uninstall():
            name = e["DisplayName"]
            loc = e.get("InstallLocation", "")
            icon = e.get("DisplayIcon", "").split(",")[0].strip().strip('"')
            pub = e.get("Publisher", "")
            vendor = pub.split()[0] if pub else ""
            exe_stem = Path(icon.replace("\\", "/")).stem if icon else ""
            ids: List[str] = []
            key = e.get("key", "")
            if key and not re.match(r"^\{[0-9a-f-]+\}$", key, re.I) and not key.isdigit():
                ids.append(key)
            names = [name]
            if exe_stem and exe_stem.lower() not in name.lower() and len(exe_stem) >= 3:
                names.append(exe_stem)
            path = ""
            if loc and Path(loc).exists():
                path = loc
            elif icon and Path(icon.replace("\\", "/")).exists():
                path = icon.replace("\\", "/")
            apps.append(AppInfo(name=name, path=path, ids=tuple(ids), names=tuple(names), vendor=vendor))
        self._installed_cache = apps
        return apps

    def receipts(self, q_compact: str, q_tokens: List[str], ids_lower: Set[str]) -> List[str]:
        found: List[str] = []
        for e in self._query_uninstall():
            nm = e.get("DisplayName", "")
            if compact(nm) == q_compact or (len(q_tokens) >= 2 and tokens_match_ordered(q_tokens, tokenize(nm))):
                found.append(f"registry uninstall entry: {e.get('hive')}\\{e.get('path')}\\{e.get('key')} ({nm})")
        return sorted(set(found))

    def running_processes(self, q_tokens: List[str], ids_lower: Set[str],
                          names_compact: Set[str]) -> List[Dict[str, str]]:
        out = run_cmd(["tasklist", "/FO", "CSV", "/NH"])
        procs: List[Dict[str, str]] = []
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            rows = _csv_reader([line])
            cols = [c.strip('"') for c in (rows[0] if rows else [])]
            if len(cols) < 2:
                continue
            image, pid = cols[0], cols[1]
            base = Path(image).stem
            base_compact = compact(base)
            base_tokens = tokenize(base)
            matched = (
                any(ac == base_compact and len(ac) >= 3 for ac in names_compact)
                or (len(q_tokens) >= 2 and tokens_match_ordered(q_tokens, base_tokens))
                or (len(q_tokens) == 1 and len(q_tokens[0]) >= 4 and q_tokens[0] in base_tokens)
            )
            if matched:
                procs.append({"pid": pid, "comm": image})
        return procs

    def extra_scan(self, q_compact: str, q_tokens: List[str], ctx: "MatchContext") -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        try:
            import winreg  # type: ignore
        except Exception:
            return findings
        roots = [
            (winreg.HKEY_CURRENT_USER, r"Software", "HKCU"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software", "HKLM"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node", "HKLM"),
        ]
        for hive, base, hive_name in roots:
            try:
                k = winreg.OpenKey(hive, base)
            except OSError:
                continue
            with k:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(k, i)
                    except OSError:
                        break
                    i += 1
                    low = sub.lower()
                    if low in self.protected:
                        continue
                    if self.is_os_component(sub) and not ctx.include_system:
                        continue
                    c = compact(sub)
                    hit = c in ctx.names_compact and len(c) >= 4
                    if not hit:
                        stoks = tokenize(sub)
                        for qt in ctx.token_lists:
                            if len(qt) >= 2 and tokens_match_ordered(qt, stoks):
                                hit = True
                                break
                        if not hit and len(ctx.token_lists) >= 1 and ctx.token_lists[0]:
                            toks = ctx.token_lists[0]
                            if len(toks) == 1 and len(toks[0]) >= 4 and toks[0] in stoks:
                                hit = True
                    if not hit:
                        continue
                    findings.append({
                        "path": f"Registry: {hive_name}\\{base}\\{sub}",
                        "category": "Registry",
                        "confidence": "MEDIUM",
                        "owner": "user" if hive_name == "HKCU" else "system",
                        "size_bytes": 0,
                        "size_human": "—",
                        "reason": f"registry-key:{sub}",
                        "notes": ["registry key — export/back up before deleting"],
                    })
        return findings

    def is_os_component(self, name: str) -> bool:
        return name.lower().startswith("microsoft.windows") or name.lower() in ("windows", "system32")

    def owner_label(self, path: Path) -> str:
        return "system" if self.is_privileged(path) else "user"

    def is_privileged(self, path: Path) -> bool:
        for base in (self.program_files, self.program_files_x86, self.program_data, self.windir):
            if is_within(path, base):
                return True
        return False

    # ---- trash (Recycle Bin via PowerShell) ---------------------------------
    def trash_one(self, target: Path) -> Tuple[bool, str]:
        size = dir_size(target)
        ps = shutil.which("powershell") or shutil.which("pwsh") or "powershell"
        env = dict(os.environ)
        env["CRUMB_PLECO_PATH"] = str(target)
        script = (
            "$p = $env:CRUMB_PLECO_PATH; "
            "Add-Type -AssemblyName Microsoft.VisualBasic; "
            "if (Test-Path -LiteralPath $p -PathType Container) { "
            "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p, 'OnlyErrorDialogs', 'SendToRecycleBin') "
            "} else { "
            "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p, 'OnlyErrorDialogs', 'SendToRecycleBin') }"
        )
        try:
            proc = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", script],
                                  capture_output=True, text=True, timeout=180,
                                  env={**env, "SYSTEMROOT": self.env.get("SystemRoot", env.get("SystemRoot", r"C:\Windows"))})
        except Exception as exc:
            return False, f"PowerShell recycle failed: {exc}"
        if proc.returncode != 0 or (target.exists() and not target.is_symlink()):
            msg = (proc.stderr or proc.stdout or "").strip().splitlines()
            return False, "recycle failed" + (f": {msg[-1]}" if msg else "") + " (needs Administrator?)"
        return True, f"Recycle Bin ({fmt_bytes(size)})"


def _csv_reader(lines: List[str]):
    import csv
    return list(csv.reader(lines))


# ---------------------------------------------------------------------------
# platform factory
# ---------------------------------------------------------------------------

def get_platform(force: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> Platform:
    key = force
    if not key or key == "auto":
        if sys.platform == "darwin":
            key = "macos"
        elif sys.platform.startswith("win"):
            key = "windows"
        elif sys.platform.startswith("linux"):
            key = "linux"
        else:
            raise SystemExit(f"Unsupported platform: {sys.platform}")
    if key == "macos":
        return MacPlatform(env)
    if key == "windows":
        return WindowsPlatform(env)
    if key == "linux":
        return LinuxPlatform(env)
    raise SystemExit(f"Unknown platform '{key}'")


# ---------------------------------------------------------------------------
# matching engine
# ---------------------------------------------------------------------------

@dataclass
class MatchContext:
    app_name: str
    names_compact: Set[str]
    token_lists: List[List[str]]
    ids_lower: Set[str]
    vendors: Set[str]
    sibling_vendors: Set[str]
    include_system: bool


def classify_match(entry_name: str, category: str, ctx: MatchContext, platform: Platform
                   ) -> Optional[Tuple[str, str, List[str]]]:
    low = entry_name.lower()
    if low in GLOBAL_IGNORE or low in platform.protected:
        return None
    stem = strip_suffixes(entry_name)
    stem_low = stem.lower()
    stem_compact = compact(stem)
    if stem_low in platform.protected or stem_compact in GLOBAL_IGNORE:
        return None
    if platform.is_os_component(entry_name) and not ctx.include_system:
        return None
    if not stem_compact:
        return None
    stem_tokens = tokenize(stem)

    notes: List[str] = []
    confidence: Optional[str] = None
    reason = ""

    # 1. exact / prefix bundle id, team-id prefixed ids
    for bid in ctx.ids_lower:
        if not bid:
            continue
        if stem_low == bid or stem_low.startswith(bid + ".") or stem_low.startswith(bid + "-"):
            confidence = "HIGH"
            reason = f"bundle-id:{bid}"
            break
        if re.match(r"^[a-z0-9]{10}\." + re.escape(bid) + r"($|[.-])", stem_low):
            confidence = "HIGH"
            reason = f"team-bundle-id:{bid}"
            break

    # 2. exact app name
    if confidence is None:
        for ac in ctx.names_compact:
            if stem_compact == ac:
                confidence = "HIGH" if len(ac) >= 4 else "MEDIUM"
                reason = f"exact-name:{ac}"
                if len(ac) < 4:
                    notes.append("short app name — verify match")
                break

    # 3. reverse-DNS segment
    if confidence is None:
        dot_parts = [compact(p) for p in stem.split(".") if p]
        for ac in ctx.names_compact:
            if len(ac) >= 4 and ac in dot_parts:
                confidence = "HIGH"
                reason = f"id-segment:{ac}"
                break

    # 4. token phrase / single token
    if confidence is None:
        for qtoks in ctx.token_lists:
            if len(qtoks) >= 2 and tokens_match_ordered(qtoks, stem_tokens):
                confidence = "HIGH"
                reason = f"phrase:{' '.join(qtoks)}"
                break
            if len(qtoks) == 1 and len(qtoks[0]) >= 4 and qtoks[0] in stem_tokens:
                confidence = "MEDIUM"
                reason = f"token:{qtoks[0]}"
                break

    # 5. vendor level
    if confidence is None:
        for v in ctx.vendors:
            if len(v) < 4 or v in GENERIC_VENDOR_TOKENS:
                continue
            if stem_compact == v or v in stem_tokens:
                if v in ctx.sibling_vendors:
                    confidence = "LOW"
                    notes.append("shared vendor has other installed apps — DO NOT remove blindly")
                else:
                    confidence = "MEDIUM"
                    notes.append("vendor-level match — verify no other apps from this vendor use it")
                reason = f"vendor:{v}"
                break

    if confidence is None:
        return None

    # -- category-specific risk rules ---------------------------------------
    cat_low = category.lower()
    if "mobile documents" in cat_low:
        confidence = "LOW"
        notes.append("iCloud Drive app data — user files may live here")
    if any(k in cat_low for k in ("kext", "extensions (kext)", "driver", "hal")):
        confidence = "LOW"
        notes.append("driver/kernel/system extension — prefer the vendor uninstaller")
    if "group containers" in cat_low:
        if any(v in ctx.sibling_vendors for v in ctx.vendors):
            confidence = "LOW"
            notes.append("Group Container may be shared with sibling apps")
        elif confidence == "HIGH":
            confidence = "MEDIUM"
            notes.append("Group Container — verify not shared with sibling apps")
    if category == "Documents":
        confidence = cap_conf(confidence, "MEDIUM")
        notes.append("user Documents folder — verify no personal files before removing")
    if category == "Temp (Local)":
        confidence = cap_conf(confidence, "MEDIUM")
        notes.append("temp folder — safe to clear once the app is gone")
    if category == "AppData (Packages)":
        confidence = cap_conf(confidence, "MEDIUM")
        notes.append("MSIX/Store package data — verify in Settings > Apps")
    if category == "Registry":
        confidence = cap_conf(confidence, "MEDIUM")
        notes.append("registry key — export/back up before deleting")
    if any(k in cat_low for k in ("launchagent", "launchdaemon", "autostart", "startup", "systemd")):
        notes.append("unload/disable the startup entry before deleting its file")
    if "launchdaemon" in cat_low or category in ("PrivilegedHelperTools", "System LaunchAgents"):
        notes.append("system-level item — needs sudo / Administrator")
    if "system " in cat_low or category in ("PrivilegedHelperTools", "Etc", "Opt", "System Share",
                                            "Local Share (system)", "Var Cache"):
        pass

    # dedupe notes, keep order
    seen_notes: Set[str] = set()
    deduped: List[str] = []
    for n in notes:
        if n not in seen_notes:
            seen_notes.add(n)
            deduped.append(n)
    return confidence, reason, deduped


def scan_app(platform: Platform, app_name: str,
             extra_ids: Sequence[str] = (), extra_vendors: Sequence[str] = (),
             include_system: bool = False) -> Dict[str, Any]:
    installed = platform.discover_installed()
    q_compact = compact(app_name)
    q_tokens = tokenize(app_name)
    extra_ids_lower = {b.lower() for b in extra_ids if b.strip()}

    matched: List[AppInfo] = []
    others: List[AppInfo] = []

    def is_target(info: AppInfo) -> bool:
        ids = [i for i in info.ids if i]
        if any(i.lower() in extra_ids_lower for i in ids):
            return True
        names = [n for n in [info.name, *info.names] if n]
        if any(compact(n) == q_compact for n in names):
            return True
        for i in ids:
            if compact(i) == q_compact:
                return True
            if is_reverse_dns(i) and q_compact and q_compact in [compact(p) for p in i.split(".") if p]:
                return True
        if len(q_tokens) >= 2 and any(tokens_match_ordered(q_tokens, tokenize(n)) for n in names):
            return True
        return False

    for info in installed:
        (matched if is_target(info) else others).append(info)

    ids_lower: Set[str] = set(extra_ids_lower)
    names_compact: Set[str] = {q_compact} if q_compact else set()
    token_lists: List[List[str]] = [q_tokens] if q_tokens else []
    vendors: Set[str] = {compact(v) for v in extra_vendors if v.strip()}
    uninstallers: List[str] = []
    installed_paths: Set[str] = set()

    for info in matched:
        for i in info.ids:
            if i:
                ids_lower.add(i.lower())
        for n in [info.name, *info.names]:
            if not n:
                continue
            c = compact(n)
            if len(c) >= 3:
                names_compact.add(c)
            toks = tokenize(n)
            if toks and toks not in token_lists:
                token_lists.append(toks)
        if info.vendor and compact(info.vendor) not in GENERIC_VENDOR_TOKENS:
            vendors.add(compact(info.vendor))
        if info.path:
            installed_paths.add(norm_path(info.path))
        if platform.key == "macos" and info.path:
            uninstallers.extend(platform.find_uninstallers(Path(info.path), q_tokens))

    # infer ids from the filesystem when the app is gone / no id hint was given
    if q_compact and not extra_ids_lower:
        for inferred in platform.infer_ids(q_compact, q_tokens, include_system):
            ids_lower.add(inferred.lower())
        # ids from installed matches already added; also scan receipts-free win/linux apps
        if not matched and platform.key != "macos" and not ids_lower:
            # no installed app and no ids yet — vendor detection still works via names
            pass

    for i in list(ids_lower):
        v = extract_vendor_from_id(i)
        if v:
            vendors.add(v)

    sibling_apps: List[Dict[str, str]] = []
    sibling_vendors: Set[str] = set()
    for info in others:
        cand_vendors: Set[str] = set()
        if info.vendor:
            cand_vendors.add(compact(info.vendor))
        for i in info.ids:
            v = extract_vendor_from_id(i) if i else None
            if v:
                cand_vendors.add(v)
        for v in cand_vendors:
            if v and v in vendors and len(v) >= 3:
                sibling_vendors.add(v)
                sibling_apps.append({
                    "name": info.name,
                    "bundle_id": info.ids[0] if info.ids else "",
                    "vendor": v,
                })
                break

    ctx = MatchContext(app_name=app_name, names_compact=names_compact, token_lists=token_lists,
                       ids_lower=ids_lower, vendors=vendors, sibling_vendors=sibling_vendors,
                       include_system=include_system)

    findings: List[Dict[str, Any]] = []
    seen_paths: Set[str] = set()
    skipped_dirs: List[str] = []

    def add_finding(path: Path, category: str, confidence: str, reason: str, notes: List[str],
                    owner: Optional[str] = None, size_bytes: Optional[int] = None) -> None:
        key = norm_path(path) if not str(path).startswith("Registry:") else str(path)
        if key in seen_paths:
            return
        seen_paths.add(key)
        size = dir_size(path) if size_bytes is None else size_bytes
        own = owner or platform.owner_label(path)
        note_list = list(notes)
        if not str(path).startswith("Registry:"):
            pn = platform.privilege_note(path)
            if pn and pn not in note_list:
                note_list.append(pn)
        findings.append({
            "path": str(path),
            "category": category,
            "confidence": confidence,
            "owner": own,
            "size_bytes": size,
            "size_human": fmt_bytes(size) if size >= 0 else "unknown",
            "reason": reason,
            "notes": note_list,
        })

    # still-installed app locations
    for info in matched:
        if not info.path:
            continue
        p = Path(info.path)
        if platform.key == "linux" and (not p.is_dir() or str(p).endswith(".desktop")):
            continue
        if not p.exists():
            continue
        cat = "App Bundle" if platform.key == "macos" else "Install Directory"
        add_finding(p, cat, "HIGH", f"installed-app:{info.ids[0] if info.ids else info.name}",
                    [INSTALLED_NOTES.get(platform.key, "app still installed")])

    # scan roots
    for sd in platform.scan_dirs:
        directory = sd.path
        if not directory.is_dir():
            continue
        try:
            entries = list(os.scandir(directory))
        except PermissionError:
            skipped_dirs.append(str(directory))
            continue
        except OSError:
            continue
        for entry in entries:
            ep = Path(entry.path)
            if norm_path(ep) in installed_paths:
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if sd.recurse_vendor and is_dir:
                ec = compact(entry.name)
                if ec in sibling_vendors:
                    try:
                        subs = list(os.scandir(ep))
                    except OSError:
                        subs = []
                    for sub in subs:
                        sp = Path(sub.path)
                        res = classify_match(sub.name, sd.category, ctx, platform)
                        if res:
                            conf, reason, notes = res
                            add_finding(sp, sd.category, conf, reason, notes)
                    continue
            res = classify_match(entry.name, sd.category, ctx, platform)
            if res:
                conf, reason, notes = res
                add_finding(ep, sd.category, conf, reason, notes)

    # home top-level dotfiles and exact-name folders
    try:
        home_entries = list(os.scandir(platform.home))
    except OSError:
        home_entries = []
    for entry in home_entries:
        name = entry.name
        low = name.lower()
        if low in platform.protected or low in GLOBAL_IGNORE:
            continue
        ep = Path(entry.path)
        if norm_path(ep) in installed_paths:
            continue
        if low.startswith("."):
            c = compact(name.lstrip("."))
            if c in names_compact and len(c) >= 3:
                conf = "HIGH" if len(c) >= 4 else "MEDIUM"
                add_finding(ep, "Home Dotfile", conf, f"dotfile:{name}",
                            ["check for user config/data before removing"])
        else:
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir and compact(name) in names_compact and len(compact(name)) >= 4:
                add_finding(ep, "Home Folder", "MEDIUM", f"home-folder:{name}",
                            ["folder directly in home — verify no personal files"])

    # CLI bin dirs (symlinks into app bundle or matching binary names)
    for category, directory in platform.bin_dirs:
        if not directory.is_dir():
            continue
        try:
            entries = list(os.scandir(directory))
        except OSError:
            continue
        for entry in entries:
            ep = Path(entry.path)
            if norm_path(ep) in seen_paths:
                continue
            if entry.is_symlink():
                try:
                    target = os.readlink(ep)
                except OSError:
                    target = ""
                tl = target.lower()
                ct = compact(target)
                hit = False
                for n in names_compact | {q_compact}:
                    if len(n) >= 4 and (n + ".app" in tl or n in ct):
                        hit = True
                        break
                if compact(entry.name) in names_compact and len(compact(entry.name)) >= 3:
                    hit = True
                if hit:
                    broken = not ep.exists()
                    notes = [f"symlink -> {target}" + (" (broken)" if broken else "")]
                    pn = platform.privilege_note(ep)
                    if pn:
                        notes.append(pn)
                    add_finding(ep, category, "HIGH", "app-symlink", notes)
                    continue
            if compact(entry.name) in names_compact and len(compact(entry.name)) >= 4:
                notes = ["CLI binary — verify it belongs to this app"]
                pn = platform.privilege_note(ep)
                if pn:
                    notes.append(pn)
                add_finding(ep, category, "MEDIUM", f"cli-name:{entry.name}", notes)

    # platform-specific extras (Windows registry keys)
    for extra in platform.extra_scan(q_compact, q_tokens, ctx):
        add_finding(Path(extra["path"]), extra["category"], extra["confidence"],
                    extra["reason"], extra["notes"], owner=extra.get("owner"),
                    size_bytes=extra.get("size_bytes", 0))

    receipts = platform.receipts(q_compact, q_tokens, ids_lower)
    running = platform.running_processes(q_tokens, ids_lower, names_compact)

    conf_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda f: (conf_order.get(f["confidence"], 9), f["owner"] != "user",
                                 f["category"], f["path"]))

    total_bytes = sum(f["size_bytes"] for f in findings if f["size_bytes"] > 0)
    high_bytes = sum(f["size_bytes"] for f in findings
                     if f["confidence"] == "HIGH" and f["size_bytes"] > 0)

    return {
        "query": app_name,
        "platform": platform.key,
        "installed_matches": [{"name": m.name, "path": m.path, "bundle_id": (m.ids[0] if m.ids else "")}
                              for m in matched],
        "bundle_ids": sorted(ids_lower),
        "vendors": sorted(vendors),
        "sibling_apps": sibling_apps,
        "vendor_uninstallers": sorted(set(uninstallers)),
        "running_processes": running,
        "pkg_receipts": receipts,
        "skipped_protected_dirs": sorted(set(skipped_dirs)),
        "findings": findings,
        "summary": {
            "total_count": len(findings),
            "high_count": sum(1 for f in findings if f["confidence"] == "HIGH"),
            "medium_count": sum(1 for f in findings if f["confidence"] == "MEDIUM"),
            "low_count": sum(1 for f in findings if f["confidence"] == "LOW"),
            "total_bytes": total_bytes,
            "total_human": fmt_bytes(total_bytes),
            "high_bytes": high_bytes,
            "high_human": fmt_bytes(high_bytes),
        },
    }


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------

def print_report(result: Dict[str, Any]) -> None:
    print(f"# Leftover Scan: {result['query']}  ({result.get('platform', '?')})\n")
    if result["installed_matches"]:
        print("## Still Installed")
        for m in result["installed_matches"]:
            print(f"- {m['path'] or '(no install path)'} (id: `{m['bundle_id'] or 'unknown'}`) — {m['name']}")
        print()
    else:
        print("App not found among installed apps (already removed or renamed).\n")

    if result["bundle_ids"]:
        print("IDs matched: " + ", ".join(f"`{b}`" for b in result["bundle_ids"]))
    if result["vendors"]:
        print("Vendors inferred: " + ", ".join(f"`{v}`" for v in result["vendors"]))
    print()

    if result["vendor_uninstallers"]:
        print("## Vendor Uninstaller Found (Prefer This First)")
        for u in result["vendor_uninstallers"]:
            print(f"- `{u}`")
        print()

    if result["sibling_apps"]:
        print("## Sibling Apps From Same Vendor (Shared Folders Protected)")
        for s in result["sibling_apps"]:
            print(f"- {s['name']} (`{s['bundle_id']}`)" if s["bundle_id"] else f"- {s['name']} (vendor `{s['vendor']}`)")
        print()

    if result["running_processes"]:
        print("## Running Processes (Quit Before Removing)")
        for p in result["running_processes"]:
            print(f"- PID {p['pid']}: `{p['comm']}`")
        print()

    findings = result["findings"]
    if not findings:
        print("No leftover files found.")
        if not result["bundle_ids"]:
            print("Tip: if the app uses a non-obvious bundle ID, re-run with `--bundle-id <id>` or `--vendor <name>`.")
    else:
        s = result["summary"]
        print(
            f"## Candidate Files ({s['total_count']} items, {s['total_human']} total; "
            f"{s['high_count']} HIGH = {s['high_human']}, {s['medium_count']} MEDIUM, {s['low_count']} LOW)\n"
        )
        print("| # | Conf | Owner | Size | Category | Path | Notes |")
        print("|---|------|-------|------|----------|------|-------|")
        for idx, f in enumerate(findings, 1):
            notes = "; ".join(f["notes"]) if f["notes"] else f["reason"]
            path_cell = f["path"] if f["path"].startswith("Registry:") else f"`{f['path']}`"
            print(
                f"| {idx} | {f['confidence']} | {f['owner']} | {f['size_human']} | "
                f"{f['category']} | {path_cell} | {notes} |"
            )
        print()

    if result["pkg_receipts"]:
        print("## Installer / Package Receipts")
        for r in result["pkg_receipts"]:
            print(f"- {r}")
        print()

    if result["skipped_protected_dirs"]:
        print("## Skipped (Permission Denied)")
        for d in result["skipped_protected_dirs"]:
            print(f"- `{d}`")
        print()


# ---------------------------------------------------------------------------
# trash execution
# ---------------------------------------------------------------------------

def trash_paths(platform: Platform, raw_paths: Sequence[str]) -> int:
    moved = 0
    freed = 0
    errors = 0
    for raw in raw_paths:
        if raw.startswith("Registry:"):
            print(f"SKIP  {raw} -> registry keys are not moved to Trash; delete manually with admin rights", file=sys.stderr)
            errors += 1
            continue
        target = Path(raw).expanduser()
        ok, msg = platform.is_safe_to_trash(target)
        if not ok:
            print(f"SKIP  {target} -> {msg}", file=sys.stderr)
            errors += 1
            continue
        size = dir_size(target)
        try:
            ok, msg = platform.trash_one(target)
        except Exception as exc:
            ok, msg = False, str(exc)
        if ok:
            moved += 1
            if size > 0:
                freed += size
            print(f"TRASH {target} -> {msg}")
        else:
            print(f"ERROR {target} -> {msg}", file=sys.stderr)
            errors += 1
    print(f"\nMoved {moved} item(s) to trash ({fmt_bytes(freed)} reclaimed). Errors/skipped: {errors}.")
    return 0 if errors == 0 else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="crumbs-pleco — cross-platform app leftover scanner and safe Trash mover.")
    parser.add_argument("--platform", choices=["auto", "macos", "windows", "linux"], default="auto",
                        help="Force an OS profile (default: auto-detect; override is for testing/fixtures)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Dry-run scan for app residual files (never deletes)")
    p_scan.add_argument("app_name", help="App name (e.g. 'Spotify', 'Zoom', 'Visual Studio Code')")
    p_scan.add_argument("--bundle-id", action="append", default=[], help="Extra id hint, repeatable (bundle id, desktop id, folder id)")
    p_scan.add_argument("--vendor", action="append", default=[], help="Extra vendor/publisher hint, repeatable")
    p_scan.add_argument("--include-system", action="store_true", help="Include OS-owned entries (com.apple.*, Microsoft Windows*)")
    p_scan.add_argument("--include-apple", dest="include_system", action="store_true", help=argparse.SUPPRESS)
    p_scan.add_argument("--json", action="store_true", help="Output JSON instead of Markdown")

    p_trash = sub.add_parser("trash", help="Move explicitly approved user paths to Trash / Recycle Bin")
    p_trash.add_argument("paths", nargs="+", help="Exact paths to move to Trash")

    sub.add_parser("where", help="Show scan roots and installed-app count for this machine")

    args = parser.parse_args(argv)
    platform = get_platform(args.platform)

    if args.command == "scan":
        result = scan_app(platform, args.app_name, args.bundle_id, args.vendor,
                          include_system=args.include_system)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print_report(result)
        return 0
    if args.command == "trash":
        return trash_paths(platform, args.paths)
    if args.command == "where":
        print(f"platform: {platform.label} ({platform.key})")
        print(f"home: {platform.home}")
        print(f"installed apps discovered: {len(platform.discover_installed())}")
        print("scan roots:")
        for sd in platform.scan_dirs:
            exists = "ok" if sd.path.is_dir() else "missing"
            rec = "recurse-vendor" if sd.recurse_vendor else "flat"
            print(f"  [{sd.category}] {sd.path}  ({exists}, {rec})")
        if platform.bin_dirs:
            print("bin dirs:")
            for cat, d in platform.bin_dirs:
                print(f"  [{cat}] {d}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
