# crumbs-pleco

A pleco is the bottom-feeder that cleans what settles at the bottom of the tank. `crumbs-pleco` does the same for an uninstalled app: it sweeps the places apps leave crumbs across **macOS, Windows and Linux**, lists every candidate with confidence, size, owner and risk notes, then moves only the files you explicitly approve to the OS Trash / Recycle Bin.

It ships as a [Hermes Agent](https://github.com/NousResearch/hermes-agent) skill (`SKILL.md`) plus a dependency-free Python 3.9+ stdlib CLI (`scripts/crumbs_pleco.py`).

## Iron rule

**A scan never deletes.** `scan` is always a dry run; `trash` only moves exact paths you name. Every scan is printed as a review table first so you decide what goes.

## Quick start

```bash
# dry-run scan (macOS, Windows, Linux)
python3 scripts/crumbs_pleco.py scan "Spotify"

# app already removed / non-obvious id
python3 scripts/crumbs_pleco.py scan "Arc" --bundle-id company.thebrowser.Browser --vendor thebrowser

# machine-readable output / list scan roots
python3 scripts/crumbs_pleco.py scan "Spotify" --json
python3 scripts/crumbs_pleco.py where

# move approved leftovers to Trash / Recycle Bin
python3 scripts/crumbs_pleco.py trash "<path1>" "<path2>"

# self-test against throwaway fixture trees (any OS)
python3 scripts/selftest.py
```

Install as a Hermes skill:

```bash
cp -R . ~/.hermes/skills/system/crumbs-pleco
```

## What it scans

| OS | Roots |
|----|-------|
| **macOS** | `~/Library` (Application Support, Caches, Preferences, Containers, Group Containers, LaunchAgents, Logs, WebKit, HTTPStorages, Audio plug-ins…), `/Library`, `~/Documents`, `~/Applications`, `~/.config` / `~/.cache` / `~/.local`, CLI bin dirs, home dotfiles |
| **Windows** | `AppData` (Roaming / Local / Programs / Packages), `ProgramData`, `Program Files`, `Program Files (x86)`, `Documents`, Startup folders, home dotfiles, registry keys under `HKCU`/`HKLM Software` (reported only, never auto-deleted) |
| **Linux** | `~/.config`, `~/.cache`, `~/.local/{share,state,bin}`, `~/Documents`, `~/.config/autostart`, systemd user/system units, Flatpak `~/.var/app`, Snap, `/opt`, `/usr/share`, `/etc`, `/var/cache` |

Installed apps are auto-detected (macOS `Info.plist`, Windows registry uninstall keys, Linux `.desktop` / dpkg / rpm / pacman / Flatpak / Snap) so they are not reported as leftovers. Shared vendor folders (`Google`, `Microsoft`, `Spotify AB`…) are protected and recursed one level for the specific app child.

## Confidence levels

- **HIGH** — bundle/desktop id match, exact app name (≥4 chars), reverse-DNS segment, multi-token phrase, install location of a still-installed app
- **MEDIUM** — short names, single-token matches, vendor-level matches, CLI binaries, `Documents`, MSIX `Packages`, registry keys, Temp
- **LOW** — shared vendor folders, shared Group Containers, iCloud `Mobile Documents`, kexts / drivers / HAL plug-ins

Risk notes are attached per finding (unload startup entry first, root/Administrator needed, registry backup, Documents caution, vendor uninstaller preferred).

## Trash mechanics

| OS | Destination |
|----|-------------|
| macOS | `~/.Trash` |
| Linux | `~/.local/share/Trash/{files,info}` with `.trashinfo` |
| Windows | Recycle Bin via built-in PowerShell |

A safety allowlist refuses scan roots, protected system folder names, and root-owned POSIX files (handle those with an explicit sudo step).

## Repository layout

```
SKILL.md                    Hermes skill: procedure, pitfalls, verification
scripts/crumbs_pleco.py     scanner + trash mover (stdlib only)
scripts/selftest.py         fixture tests for all three OS profiles
references/platform-paths.md  scan roots, ID sources, safety rules per OS
```

## License

MIT
