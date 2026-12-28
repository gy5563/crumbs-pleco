#!/usr/bin/env python3
"""
orphan_scan.py — find "orphan" leftovers: entries under the crumbs-pleco scan
roots that cannot be tied to any installed app (or installed CLI tool).

Read-only: this script NEVER deletes or moves anything.

It reuses crumbs_pleco.py's platform discovery, scan roots, size and ownership
helpers, and adds a reverse matcher: every top-level entry (and one vendor level
deep in recurse-vendor roots) is checked against

  * installed app bundle ids / CFBundleName / app name / vendor,
  * CLI binary names in the platform bin dirs,
  * macOS / Linux / Windows OS-owned names and patterns (skipped as noise).

Anything unmatched is reported as a candidate orphan with a reason, size,
owner, last-modified date and a confidence level.

Usage:
    python3 orphan_scan.py                     # human report
    python3 orphan_scan.py --json out.json     # also write JSON
    python3 orphan_scan.py --known Antigravity # keep extra names (CLI data dirs)
    python3 orphan_scan.py --include-low       # list CLI/dev leftovers too
    python3 orphan_scan.py --include-system    # include /Library, /opt, ProgramData...
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import plistlib
import re
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crumbs_pleco as cp  # noqa: E402

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

# macOS OS-owned support names (not apps, never orphans)
SYSTEM_NAMES = {
    "addressbook", "animoji", "callhistorydb", "callhistorytransactions", "categories",
    "clouddocs", "crashreporter", "differentialprivacy", "diskimages", "facetime",
    "familycircled", "fileprovider", "homeenergyd", "icdd", "icloud", "intelligenceflow",
    "knowledge", "locationaccessstored", "networkserviceproxy", "amsdatamigratortool",
    "cloudkit", "gamekit", "geoservices", "passkit", "contextstoreagent",
    "diagnostics_agent", "localizationswitcherd", "loginwindow", "mbuseragent", "pbs",
    "sharedfilelistd", "tokenbucketratelimiter", "appanalytics", "baseband",
    "diagnosticreports", "discrecording.log", "privacypreservingmeasurement", "databases",
    "no_backup", "desktop pictures", "textcompletions", "suggestions", "spotlight",
    "identityservices", "corespotlight", "applemedia", "keychains", "mobilesync",
    "syncservices", "appstore", "assistant", "calendarcache", "cookies", "mail",
    "messages", "metadata", "safari", "photolibrary", "sounds", "spelling",
    "preferences", "application support", "launchagents", "launchdaemons",
    "default.store", "default.store-shm", "default.store-wal", "byhost",
    "group.com.apple", "group.is.workflow", "group.tvappservices",
    "globalpreferences", "globalpreferences_m", "logic", "ilifemediabrowser",
    "btserver", "systemconfiguration", "opendirectory", "mcxtools.log",
    "lkdc-setup.log", "siritts",
}

_SYSTEM_COMPACT = {cp.compact(s) for s in SYSTEM_NAMES}


# CLI / dev tool data that lives in the same roots but is not a removed GUI app
DEV_CACHE_NAMES = {
    "bun", "electron", "ms-playwright", "next-swc", "pip", "typescript", "node-gyp",
    "yarn", "npm", "uv", "pypoetry", "pipenv", "deno", "go-build", "cargo", "rustup",
    "jest", "babel", "esbuild", "vite", "webpack", "playwright", "puppeteer",
    "huggingface", "torch", "triton", "numba", "matplotlib", "cython", "mypy", "ruff",
    "black", "pre-commit", "node", "homebrew", "hermes", "gh", "man", "tirith",
    "browser-harness", "zed", "code", "cursor", "antigravity", "nextjs-nodejs",
}


def fmt_date(ts: float) -> str:
    try:
        return _dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    except Exception:
        return "?"


def strip_group(stem: str) -> str:
    """group.com.foo.bar -> com.foo.bar; 243LU875E5.groups.com.apple.x -> com.apple.x."""
    low = stem.lower()
    low = re.sub(r"^[a-z0-9]{10}\.", "", low)
    low = re.sub(r"^(system)?groups?\.", "", low)
    return low


class Matcher:
    def __init__(self, platform: cp.Platform, known: Iterable[str] = ()):
        self.platform = platform
        self.ids: Set[str] = set()
        self.names: Set[str] = set()
        self.vendors: Set[str] = set()
        self.domains: Set[str] = set()
        self.bins: Set[str] = set()
        self.known: Set[str] = {cp.compact(k) for k in known if k and cp.compact(k)}

        for info in platform.discover_installed():
            for i in info.ids:
                if i:
                    self.ids.add(i.lower())
                    v = cp.extract_vendor_from_id(i)
                    if v:
                        self.vendors.add(v)
            for n in [info.name, *info.names]:
                c = cp.compact(n or "")
                if len(c) >= 3:
                    self.names.add(c)
            if info.vendor:
                self.vendors.add(cp.compact(info.vendor))
        for _, d in platform.bin_dirs:
            if not d.is_dir():
                continue
            try:
                for e in os.scandir(d):
                    c = cp.compact(cp.strip_suffixes(e.name))
                    if len(c) >= 3:
                        self.bins.add(c)
            except OSError:
                pass
        for i in self.ids:
            core = strip_group(i)
            parts = core.split(".")
            if len(parts) >= 2 and parts[0] in cp.REVERSE_PREFIXES:
                self.domains.add(".".join(parts[:2]))
                if len(parts) >= 3 and parts[1] in cp.GENERIC_VENDOR_TOKENS:
                    self.domains.add(".".join(parts[:3]))

    # -- helpers ---------------------------------------------------------------
    @staticmethod
    def is_os_owned(name: str) -> bool:
        low = name.lower()
        if UUID_RE.match(name):
            return True
        stem = cp.strip_suffixes(name)
        core = strip_group(stem)
        if core.startswith("com.apple") or core.startswith("apple.") or ".apple." in core:
            return True
        if core.startswith("is.workflow") or core.startswith("tvappservices") \
           or core.startswith("org.cups") or core.startswith("siri"):
            return True
        if core.startswith(".globalpreferences"):
            return True
        if core.startswith(".") and cp.compact(core.lstrip(".")) in SYSTEM_NAMES:
            return True
        for cand in (low, stem.lower(), core.lower()):
            if cand in SYSTEM_NAMES or cp.compact(cand) in _SYSTEM_COMPACT:
                return True
        return False

    def match(self, entry_name: str) -> Tuple[str, str]:
        """-> (bucket, reason); bucket: installed | vendor | known | orphan | noise"""
        stem = cp.strip_suffixes(entry_name)
        if not cp.compact(stem):
            return ("noise", "")
        core = strip_group(stem)
        low = core.lower()
        comp = cp.compact(core)
        # bundle ids
        for bid in self.ids:
            if low == bid or low.startswith(bid + ".") or low.startswith(bid + "-") \
               or low.startswith(bid + "_") or comp == cp.compact(bid):
                return ("installed", f"bundle-id:{bid}")
        if "." in core and (cp.is_reverse_dns(core) or core.split(".")[0] in cp.REVERSE_PREFIXES):
            parts = core.split(".")
            if len(parts) >= 2 and parts[0] in cp.REVERSE_PREFIXES:
                dom = ".".join(parts[:2])
                if dom in self.domains:
                    return ("vendor", f"vendor-domain:{dom}")
            for p in parts:
                pc = cp.compact(p)
                if len(pc) >= 4 and pc in self.names:
                    return ("vendor", f"id-token:{p}")
                if len(pc) >= 4 and pc in self.bins:
                    return ("vendor", f"cli-token:{p}")
            return ("orphan", "unknown bundle id / reverse-DNS name")
        # plain names
        if comp in self.known:
            return ("known", "user-kept name")
        if comp in self.names or comp in self.vendors:
            return ("installed", f"name:{core}")
        for t in cp.tokenize(core):
            if len(t) >= 4 and (t in self.names or t in self.vendors):
                return ("vendor", f"name-token:{t}")
        for n in self.names | self.vendors:
            if len(n) >= 5 and (n in comp or comp in n):
                return ("vendor", f"name-substring:{n}")
        for b in self.bins:
            if len(b) >= 4 and (b == comp or comp.startswith(b) or b.startswith(comp) and len(comp) >= 4):
                return ("vendor", f"cli:{b}")
        if comp in {cp.compact(x) for x in DEV_CACHE_NAMES}:
            return ("dev", f"dev/CLI name:{core}")
        return ("orphan", "no installed app / CLI name matches")


def scan(platform: cp.Platform, known: Iterable[str] = (), include_system: bool = False,
         include_low: bool = False) -> Dict:
    m = Matcher(platform, known)
    findings: List[Dict] = []
    low_findings: List[Dict] = []
    skipped: List[str] = []
    counts: Dict[str, int] = {}

    for sd in platform.scan_dirs:
        cat = sd.category
        low_cat = cat.lower()
        if cat == "Documents" or "mobile documents" in low_cat:
            continue  # never guess about user files
        is_system_root = cat.startswith("System ") or cat in ("PrivilegedHelperTools",)
        if is_system_root and not include_system:
            continue
        d = sd.path
        if not d.is_dir():
            continue
        try:
            entries = list(os.scandir(d))
        except PermissionError:
            skipped.append(str(d))
            continue
        except OSError:
            continue
        for e in entries:
            name = e.name
            if name.lower() in cp.GLOBAL_IGNORE or name.lower() in platform.protected:
                continue
            if Matcher.is_os_owned(name):
                counts["os"] = counts.get("os", 0) + 1
                continue
            bucket, reason = m.match(name)
            if bucket in ("installed", "vendor", "noise", "known"):
                counts[bucket] = counts.get(bucket, 0) + 1
                continue
            p = Path(e.path)
            # LaunchAgents: consult the plist Label as a second chance
            if cat == "LaunchAgents" and name.endswith(".plist"):
                try:
                    with open(p, "rb") as fh:
                        lbl = str(plistlib.load(fh).get("Label", ""))
                    if lbl:
                        b2, r2 = m.match(lbl)
                        if b2 in ("installed", "vendor"):
                            counts[b2] = counts.get(b2, 0) + 1
                            continue
                        reason = f"launchd Label `{lbl}` not tied to an installed app"
                except Exception:
                    pass
            try:
                st = os.lstat(p)
                size = cp.dir_size(p) if e.is_dir(follow_symlinks=False) else st.st_size
                mtime = st.st_mtime
            except OSError:
                size, mtime = -1, 0.0
            # confidence
            base = cp.strip_suffixes(strip_group(name))
            looks_id = "." in base and not base.startswith(".")
            if bucket == "dev":
                conf = "LOW"
            elif looks_id or cat == "LaunchAgents":
                conf = "HIGH"
            else:
                conf = "MEDIUM"
            notes: List[str] = []
            if cat in ("Preferences",) and name.startswith("."):
                notes.append("Apple/system preference file naming — verify before removing")
            if bucket == "dev":
                notes.append("dev/CLI cache — safe to clear only if the tool is no longer used")
            if platform.is_privileged(p):
                notes.append("root-owned — needs sudo")
            if any(k in low_cat for k in ("kext", "extensions (kext)", "hal", "driver")):
                notes.append("driver / kernel or HAL extension — use the vendor uninstaller, never rm -rf")
            if cat.startswith("System "):
                notes.append("system location — needs sudo / Administrator")
            if cat.startswith("XDG"):
                notes.append("CLI config/data (not necessarily a GUI app)")
                conf = "LOW"
            row = {
                "path": str(p), "name": name, "category": cat, "bucket": bucket,
                "confidence": conf, "reason": reason, "notes": notes,
                "size_bytes": size, "size_human": cp.fmt_bytes(size) if size >= 0 else "unknown",
                "mtime": fmt_date(mtime), "owner": platform.owner_label(p),
                "is_dir": bool(e.is_dir(follow_symlinks=False)),
            }
            (low_findings if conf == "LOW" else findings).append(row)

    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda r: (order[r["confidence"]], -r["size_bytes"], r["path"]))
    low_findings.sort(key=lambda r: (r["category"], -r["size_bytes"], r["path"]))
    total_bytes = sum(r["size_bytes"] for r in findings if r["size_bytes"] > 0)
    low_bytes = sum(r["size_bytes"] for r in low_findings if r["size_bytes"] > 0)
    return {
        "platform": platform.key,
        "installed_apps": len(platform.discover_installed()),
        "counts": counts,
        "skipped_protected_dirs": sorted(set(skipped)),
        "findings": findings,
        "low_findings": low_findings,
        "summary": {
            "candidate_count": len(findings),
            "high_count": sum(1 for r in findings if r["confidence"] == "HIGH"),
            "medium_count": sum(1 for r in findings if r["confidence"] == "MEDIUM"),
            "candidate_bytes": total_bytes,
            "candidate_human": cp.fmt_bytes(total_bytes),
            "low_count": len(low_findings),
            "low_bytes": low_bytes,
            "low_human": cp.fmt_bytes(low_bytes),
        },
    }


def print_report(res: Dict, include_low: bool = False) -> None:
    s = res["summary"]
    print(f"# Orphan Residual Scan ({res['platform']}) — {res['installed_apps']} installed apps matched\n")
    c = res["counts"]
    print(f"Matched to installed apps: {c.get('installed', 0)}   vendor/shared: {c.get('vendor', 0)}   "
          f"OS-owned skipped: {c.get('os', 0)}   CLI/dev caches: {c.get('dev', 0)}\n")
    print("## Candidate orphans (not tied to any installed app)\n")
    if not res["findings"]:
        print("_none_\n")
    for i, r in enumerate(res["findings"], 1):
        tag = "DIR " if r["is_dir"] else "FILE"
        print(f"{i:2d}. [{r['confidence']}] {r['path']}")
        print(f"    {tag}  {r['size_human']:>9s}  owner={r['owner']}  modified={r['mtime']}  category={r['category']}")
        print(f"    why: {r['reason']}")
        for n in r["notes"]:
            print(f"    note: {n}")
    print(f"\nCandidates: {s['candidate_count']} (HIGH {s['high_count']}, MEDIUM {s['medium_count']}), "
          f"{s['candidate_human']}")
    if include_low:
        print("\n## Low-confidence / CLI & dev leftovers (info only, not app orphans)\n")
        for r in res["low_findings"]:
            print(f"- {r['path']}  ({r['size_human']}, modified {r['mtime']}, {r['category']}) — {r['reason']}")
        print(f"\nLow-confidence total: {s['low_count']} items, {s['low_human']}")
    if res["skipped_protected_dirs"]:
        print("\n## Skipped (permission denied)\n")
        for d in res["skipped_protected_dirs"]:
            print(f"- {d}")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only orphan residual scan (never deletes).")
    ap.add_argument("--json", metavar="FILE", help="write full results as JSON")
    ap.add_argument("--known", action="append", default=[], help="extra names to treat as in-use (CLI data dirs), repeatable")
    ap.add_argument("--include-system", action="store_true", help="also scan /Library and other system roots (read-only)")
    ap.add_argument("--include-low", action="store_true", help="print CLI/dev low-confidence leftovers too")
    ap.add_argument("--platform", choices=["auto", "macos", "windows", "linux"], default="auto")
    args = ap.parse_args(argv)
    t0 = time.time()
    plat = cp.get_platform(args.platform)
    res = scan(plat, known=args.known, include_system=args.include_system, include_low=args.include_low)
    res["elapsed_s"] = round(time.time() - t0, 1)
    print_report(res, include_low=args.include_low)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=1))
        print(f"\nJSON written to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
