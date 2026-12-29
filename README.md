<h1 align="center">crumbs-pleco</h1>

<p align="center">
  <b>Follows the crumbs an uninstalled app leaves behind — and trashes only what you pick.</b><br>
  A cross-platform Agent Skill that scans macOS, Windows and Linux for an app's leftover files, ranks every hit by confidence, and moves approved paths to the OS Trash or Recycle Bin.
</p>

<p align="center">
  <b>English</b> · <a href="./README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/Agent_Skills-open_standard-18181b?style=flat-square" alt="Agent Skills open standard"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-%E2%89%A5_3.9-18181b?style=flat-square" alt="Python 3.9 or later"></a>
  <a href="#showcase"><img src="https://img.shields.io/badge/Platforms-macOS_%C2%B7_Windows_%C2%B7_Linux-16a34a?style=flat-square" alt="macOS, Windows and Linux"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-18181b?style=flat-square" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#showcase">Showcase</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="#install">Install</a> ·
  <a href="#prompts-to-try">Prompts to Try</a>
</p>

<p align="center">
  <img src="./assets/demo.gif" width="820" alt="Terminal demo: crumbs_pleco.py scans a removed Spotify app and lists 10 leftovers ranked HIGH and MEDIUM with sizes and risk notes" />
</p>

<p align="center">
  <sub><b>Real scan run</b> — <code>python3 scripts/crumbs_pleco.py scan "Spotify" --bundle-id com.spotify.client</code> against a throwaway demo fixture.<br>One command lists every leftover with confidence, size, owner and risk notes before anything is touched.</sub>
</p>

---

## Showcase

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="./assets/scan-macos.webp"><img src="./assets/scan-macos.webp" width="400" alt="macOS scan report with 10 leftover rows ranked HIGH and MEDIUM" /></a><br>
      <b>macOS — Library sweep</b><br>
      <sub>Application Support, Caches, plists, LaunchAgents, Group Containers and Documents — classified and sized.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="./assets/scan-windows.webp"><img src="./assets/scan-windows.webp" width="400" alt="Windows scan report listing AppData, Program Files, ProgramData and Packages leftovers" /></a><br>
      <b>Windows — AppData + Program Files</b><br>
      <sub>Roaming/Local AppData, Program Files, ProgramData, Startup and MSIX Packages; system rows flagged for Administrator.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="./assets/scan-linux.webp"><img src="./assets/scan-linux.webp" width="400" alt="Linux scan report listing XDG, Flatpak, autostart and systemd user unit leftovers" /></a><br>
      <b>Linux — XDG + Flatpak + systemd</b><br>
      <sub>XDG config, cache, share, state, Flatpak, autostart, systemd user units, /opt and /usr/share.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="./assets/trash-verify.webp"><img src="./assets/trash-verify.webp" width="400" alt="Terminal showing two approved paths moved to Trash and a follow-up scan reporting fewer leftovers" /></a><br>
      <b>Trash → verify</b><br>
      <sub>Approved paths move to the OS Trash or Recycle Bin, then a second scan shows what remains.</sub>
    </td>
  </tr>
</table>

---

## Quick Start

Requires **Python 3.9+** (standard library only — nothing to install).

Install the skill with the Skills CLI:

```sh
npx skills add gy5563/crumbs-pleco
```

Then ask your agent:

```text
"Clean up the leftover files from an app I already uninstalled"
```

Or clone and run the scanner directly:

```sh
git clone https://github.com/gy5563/crumbs-pleco.git
python3 crumbs-pleco/scripts/crumbs_pleco.py scan "Spotify"
```

Installing into Hermes Agent? See [Install](#install) — if the skill folder already exists, use the update commands there instead of cloning over it.

Common commands:

| Command | What it does |
| --- | --- |
| `crumbs_pleco.py scan "App Name"` | Dry-run report — lists every candidate, never deletes |
| `crumbs_pleco.py scan "App" --bundle-id <id> --vendor <name>` | Adds id/vendor hints when the app is already gone |
| `crumbs_pleco.py scan "App" --include-system` | Also includes OS-owned locations (off by default) |
| `crumbs_pleco.py scan "App" --json` | Machine-readable report |
| `crumbs_pleco.py trash "<path1>" "<path2>"` | Moves explicitly approved paths to Trash / Recycle Bin |
| `crumbs_pleco.py where` | Lists the scan roots that exist on this machine |
| `orphan_scan.py --json /tmp/orphans.json` | Read-only scan for leftovers with no app name to search by |
| `python3 scripts/selftest.py` | Runs the scanner against throwaway fixture trees (macOS, Windows, Linux profiles) |

## Usage

### 1. Scan a named app (dry run)

```sh
python3 scripts/crumbs_pleco.py scan "Recordly"
```

The report groups candidates into:

- **Still Installed** — the app bundle or install entry is still present; uninstall it first or move it deliberately.
- **IDs matched / Vendors inferred** — the identifiers and vendor hints used for the match.
- **Candidate Files** — `HIGH` / `MEDIUM` / `LOW` tiers with owner, size, category, full path and risk notes.
- **Skipped (Permission Denied)** — paths the process could not read (for example macOS TCC-protected `~/Library/Cookies`).
- **Running Processes**, **Sibling Apps From Same Vendor**, **Vendor Uninstaller Found** and **Installer / Package Receipts** when relevant.

Use hints when the app is already removed or uses a non-obvious ID:

```sh
python3 scripts/crumbs_pleco.py scan "Arc" --bundle-id company.thebrowser.Browser --vendor thebrowser
python3 scripts/crumbs_pleco.py scan "Spotify" --bundle-id com.spotify.client --json > /tmp/spotify.json
```

`--platform macos|windows|linux` is a test/fixture hook; normal runs auto-detect the OS.

### 2. Review and confirm the exact paths

Review the table before moving anything. `HIGH` is the safest tier but still worth checking; `MEDIUM`/`LOW` need extra care (Documents, iCloud data, shared vendor folders, CLI/dev caches). `Documents` hits are capped at `MEDIUM`, and iCloud `Mobile Documents` and risky plug-ins stay at `LOW`.

### 3. Move approved paths to Trash

```sh
python3 scripts/crumbs_pleco.py trash \
  "/Applications/Recordly.app" \
  "$HOME/Library/Application Support/Recordly" \
  "$HOME/Library/Logs/Recordly" \
  "$HOME/Library/Preferences/dev.recordly.app.plist"
```

`trash` accepts exact paths only and enforces an allowlist: children/grandchildren of scan roots; it refuses scan roots, protected system names and root-owned POSIX files. On macOS, clear cached preferences if you removed a plist:

```sh
defaults delete <bundle-id> 2>/dev/null || true
```

### 4. Verify

```sh
python3 scripts/crumbs_pleco.py scan "Recordly"
```

A clean result reports no leftover files. If the app is still in `/Applications`, the scan flags the bundle as `HIGH` — uninstall it first or include it in the approved paths.

### Orphan scan (no app name)

Use `orphan_scan.py` to list scan-root entries that match no installed app or CLI tool. It is read-only and uses the same review/trash rules:

```sh
python3 scripts/orphan_scan.py --json /tmp/orphans.json
python3 scripts/orphan_scan.py --known Antigravity --known agy --include-low
```

- `--known NAME` marks data directories still used by a CLI as in-use; repeatable.
- `--include-system` adds `/Library` and other system roots (read-only).
- `--include-low` shows CLI/dev caches (`ms-playwright`, `electron`, `uv`, `gh`…) for information only.
- The orphan scan skips `Documents`, iCloud `Mobile Documents` and OS-owned names; inspect any candidate's contents before trashing it.

## How It Works

See [SKILL.md](./SKILL.md) for the full step-by-step agent procedure and [references/platform-paths.md](./references/platform-paths.md) for every scan root, ID source and trash mechanic.

- **Iron rule: scan never deletes** — every run is a dry-run review table; `trash` only accepts exact paths you name.
- **Notices what's still installed** — macOS `Info.plist` bundles, Windows registry uninstall keys, Linux `.desktop` files, dpkg/rpm/pacman, Flatpak and Snap, so installed apps aren't reported as leftovers.
- **Confidence + risk notes** — HIGH / MEDIUM / LOW tiers; shared vendor folders are protected, `Documents` hits are capped at MEDIUM, iCloud data and kext/driver/HAL plug-ins at LOW, Windows registry keys are reported but never auto-deleted.
- **Orphan scan for unknowns** — `orphan_scan.py` enumerates top-level scan-root entries that match no installed app, CLI binary or known dev cache, and marks CLI/dev tools as LOW info-only.
- **Reversible, ordered cleanup** — `~/.Trash` on macOS, FreeDesktop `.trashinfo` on Linux, Recycle Bin via PowerShell on Windows; behind an allowlist that refuses scan roots, protected system names and root-owned POSIX files. Quit processes and unload LaunchAgents/systemd units before trashing their files; Windows registry keys are exported and deleted manually.
- **Zero dependencies** — Python 3.9+ stdlib scripts; a self-test exercises all three OS profiles against temporary fixtures.

## Install

This repository follows the open [Agent Skills](https://agentskills.io) format (`SKILL.md` + bundled `scripts/` and `references/`).

| Agent | Install Command |
| --- | --- |
| **Skills CLI** | `npx skills add gy5563/crumbs-pleco` |
| **Hermes Agent** | `git clone https://github.com/gy5563/crumbs-pleco.git ~/.hermes/skills/system/crumbs-pleco` |
| **Claude Code** | `git clone https://github.com/gy5563/crumbs-pleco.git ~/.claude/skills/crumbs-pleco` |
| **Codex** | `git clone https://github.com/gy5563/crumbs-pleco.git ~/.agents/skills/crumbs-pleco` |
| **Generic / Local** | `git clone https://github.com/gy5563/crumbs-pleco.git <your-skills-dir>/crumbs-pleco` |

> **Updating an existing install:** `git clone` into a folder that already exists fails with `destination path ... already exists`. If `~/.hermes/skills/system/crumbs-pleco` is already a git clone, update it with `git -C ~/.hermes/skills/system/crumbs-pleco pull`. If it is a plain copy (or the clone above failed for that reason), refresh it with:

```sh
git clone https://github.com/gy5563/crumbs-pleco.git /tmp/crumbs-pleco
cp -R /tmp/crumbs-pleco/. ~/.hermes/skills/system/crumbs-pleco/
rm -rf /tmp/crumbs-pleco
```

## Prompts to Try

```text
Scan my Mac for leftover files from an app I already uninstalled, show me the list first.
Clean up the remnants of Spotify across AppData, Program Files and Documents on Windows.
Find everything the Zoom app left behind on Linux and let me choose what to trash.
Find leftovers that don't belong to any installed app, and show me the orphans before trashing anything.
```

## Architecture

<details>
<summary><strong>Repository layout &amp; workflow</strong></summary>

```text
crumbs-pleco/
├── SKILL.md                        # Agent procedure: scan → review → approve → trash → verify
├── scripts/
│   ├── crumbs_pleco.py             # Cross-platform scanner + safe Trash mover (stdlib only)
│   ├── orphan_scan.py              # Read-only orphan residual scan (no app name)
│   └── selftest.py                 # Fixture tests for macOS, Windows and Linux profiles
├── references/
│   └── platform-paths.md           # Scan roots, ID sources, confidence rules, trash mechanics
└── assets/                         # Demo GIF and scan-report cards used in this README
```

</details>

<details>
<summary><strong>What each scan covers</strong></summary>

| Platform | Roots |
| --- | --- |
| **macOS** | `~/Library` (Application Support, Caches, Preferences, Containers, Group Containers, LaunchAgents, Logs, WebKit, HTTPStorages, Audio plug-ins…), `/Library`, `~/Documents`, `~/Applications`, `~/.config` / `~/.cache` / `~/.local`, CLI bin dirs, home dotfiles |
| **Windows** | AppData (Roaming, Local, Programs, Packages), ProgramData, Program Files, Program Files (x86), Documents, Startup folders, home dotfiles, `HKCU`/`HKLM` Software registry keys (reported only) |
| **Linux** | `~/.config`, `~/.cache`, `~/.local/{share,state,bin}`, `~/Documents`, `~/.config/autostart`, systemd units, Flatpak `~/.var/app`, Snap, `/opt`, `/usr/share`, `/etc`, `/var/cache` |

`orphan_scan.py` uses the same roots (except `Documents` and iCloud `Mobile Documents`), skips OS-owned names, and reports only entries that match no installed app, CLI binary or known dev cache.

</details>

<details>
<summary><strong>Troubleshooting</strong></summary>

- **Scan returns few or no hits for a deleted app:** add `--bundle-id <id>` (macOS bundle id, Linux desktop id or Flatpak id) or `--vendor <name>` (Windows publisher), then re-run.
- **Don't know which app left the files:** run `python3 scripts/orphan_scan.py --json /tmp/orphans.json` (read-only), inspect the candidates, then trash only the exact paths you approve. Use `--known <name>` for CLI data still in use and `--include-low` to see CLI/dev caches marked LOW.
- **A path is skipped as root-owned / system location:** that item needs `sudo` or an Administrator shell — the SKILL procedure covers that step; `trash` deliberately refuses it.
- **`~/Library/Cookies` or another folder is listed as skipped:** macOS TCC blocked reading it; grant Full Disk Access or clean that folder manually.
- **Preferences come back after trashing a plist (macOS):** run `defaults delete <bundle-id>` after trashing it.
- **Need to verify the script on your machine:** run `python3 scripts/selftest.py` — it builds throwaway fixtures in a temp directory and never touches real user files.

</details>

## License

Distributed under the MIT License. See [LICENSE](./LICENSE) for details.

Crafted with [readme-craft](https://github.com/gy5563/readme-craft) 👻
