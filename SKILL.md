---
name: crumbs-pleco
description: "Use when cleaning up leftover files from removed apps."
version: 0.3.0
author: laalaasaur, Hermes Agent
license: MIT
platforms: [macos, windows, linux]
metadata:
  hermes:
    tags: [cleanup, uninstall, apps, residuals, cross-platform, macos, windows, linux]
    related_skills: []
---

# Crumbs Pleco

A pleco is the bottom-feeder that cleans what settles at the bottom of the tank. This skill does the same for an uninstalled app: it sweeps the places apps leave crumbs on **macOS, Windows and Linux**, lists every candidate with confidence, size, owner and risk notes, and moves only the files the user explicitly picks to the OS Trash / Recycle Bin.

**Iron rule:** a scan never deletes. Always list all leftovers first and let the user decide which to remove. Never trash a path the user did not explicitly approve.

## When to Use

- User gives an app name and wants leftover/residual files found and removed (macOS, Windows or Linux)
- User already uninstalled the app (dragged to Trash, Settings > Apps, apt/flatpak/snap remove) and wants a complete cleanup
- User wants to scan folders like Library / AppData / Program Files / Program Files (x86) / ProgramData / Documents / user home for an app's remnants
- User does not know which app left the files, or asks for a "full scan" / 「全扫描」 / 「孤儿残留」: run the orphan scan (`scripts/orphan_scan.py`), which flags scan-root entries that match no installed app or CLI tool, then review/confirm/trash them with the exact same rules as a named-app scan
- **Don't use for:** removing OS built-in apps (Safari, Edge, Windows Store, GNOME system apps), generic disk cleanup (emptying dev/CLI caches with no app-leftover target — the orphan scan keeps those in a LOW info bucket), or iOS/Android

## Prerequisites

- **Python 3.9+** standard library only (no pip packages, no Homebrew). Works on macOS, Windows, Linux.
- Helper scripts bundled at `~/.hermes/skills/system/crumbs-pleco/scripts/`: `crumbs_pleco.py` (named-app scan + trash), `orphan_scan.py` (no-app-name orphan scan, read-only, reuses the same roots/matcher helpers), `selftest.py`
- Trash mechanics used by the script:
  - macOS -> `~/.Trash`
  - Linux -> FreeDesktop trash `~/.local/share/Trash/{files,info}` (writes `.trashinfo`)
  - Windows -> Recycle Bin via built-in PowerShell `Microsoft.VisualBasic.FileIO.FileSystem`
- No admin rights needed for user-owned files; system locations (macOS `/Library`, Linux `/opt` `/etc` `/usr`, Windows `Program Files` / `ProgramData`) are flagged for sudo / Administrator.
- Self-test: `python3 ~/.hermes/skills/system/crumbs-pleco/scripts/selftest.py` builds throwaway fixture trees for all three OS profiles and never touches real user files.

## Procedure

### 1. Identify the app, its IDs, and its vendor

The script auto-detects the app if it is still installed:

- **macOS** — reads `Contents/Info.plist` of `.app` bundles in `/Applications`, `~/Applications`, `/System/Applications` (plus nested helpers) for `CFBundleIdentifier`.
- **Windows** — reads registry uninstall keys (`HKCU`/`HKLM` + `WOW6432Node` `...\CurrentVersion\Uninstall`) for DisplayName, InstallLocation, DisplayIcon, Publisher.
- **Linux** — parses `.desktop` files in `~/.local/share/applications`, `/usr/share/applications`, `/usr/local/share/applications`, Flatpak/Snap exports; plus `/opt` folders and installed dpkg/rpm/pacman package names.

If the app is already gone, pass hints explicitly:

- macOS non-obvious IDs: `Arc` -> `company.thebrowser.Browser`, `Discord` -> `com.hnc.Discord`, `Zoom` -> `us.zoom.xos`, `VS Code` -> `com.microsoft.VSCode`
- Windows: publisher/vendor (`--vendor spotify`), or folder/exe name; registry DisplayName works as the app name
- Linux: desktop id (`--bundle-id com.spotify.Client`, `--bundle-id spotify`), flatpak/snap id

**Done when:** you have the app name plus any non-obvious `--bundle-id` / `--vendor` hints ready.

### 2. Dry-run scan first (pass 1 never deletes)

Run the bundled scanner through `terminal`:

```bash
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/crumbs_pleco.py scan "<App Name>"
```

Useful flags:

- `--bundle-id <id>` / `--vendor <vendor>` (repeatable) when the app is gone or uses a non-obvious id
- `--json` for machine-readable output
- `--include-system` to also include OS-owned entries (off by default)
- `where` subcommand shows every scan root that exists on this machine plus installed-app count

Inspect the report sections:

- **Still Installed** — app bundle / install dir / desktop entry found. Uninstall the app itself first or handle it deliberately; findings include the installed location as HIGH with a note.
- **IDs matched / Vendors inferred** — what the matcher actually searched for
- **Vendor Uninstaller Found** (macOS) — prefer running it first for VPNs, virtualizers, Adobe, antivirus, kernel/system extensions
- **Sibling Apps From Same Vendor** — shared vendor folders (`Google`, `Microsoft`, `Adobe`, `JetBrains`, `SpotifyAB`...) are protected; the scanner recurses one level into them to find the specific app's child folder
- **Running Processes** — quit before touching files
- **Candidate Files** — grouped `HIGH` / `MEDIUM` / `LOW`; shows owner (`user` / `root` / `system`), size, category, full path, and risk notes
- **Installer / Package Receipts** — macOS `pkgutil`, Windows registry uninstall entry, Linux package/flatpak
- **Skipped (Permission Denied)** — TCC / ACL protected dirs reported instead of crashing

If the scan returns 0 or suspiciously few items for a deleted app, add `--bundle-id` / `--vendor`, or run `where` and confirm the folders you expect exist; then re-run.

**Done when:** every candidate path is listed with confidence, size, ownership, and risk notes.

### 2b. Orphan scan when there is no app name ("全扫描" / 「孤儿残留」)

When the user cannot name the app (or wants everything cleaned at once), skip step 1 and run the reverse matcher. It reuses the same scan roots, sizes, owner labels and trash helper, and **never deletes**:

```bash
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/orphan_scan.py --known "<still-used-cli-name>" --json /tmp/orphans.json
```

- It enumerates every top-level entry in the scan roots (skips `Documents`, iCloud `Mobile Documents`, and OS-owned names: `com.apple.*`, `group.*.apple*`, UUID sandbox dirs, Apple daemon dirs, `org.cups.*`...) and matches each against installed apps' bundle ids / names / vendors, CLI binaries in the bin dirs, and known dev caches.
- `--known NAME` (repeatable) marks data dirs still used by a CLI tool as in use (e.g. `Antigravity` for the `agy` CLI, `~/.cache/antigravity`) — pass the ones the user confirms are still used, or mention them as excluded.
- Confidence: `HIGH` = reverse-DNS/bundle-id-style name (`liren.project-graph`) or a LaunchAgent plist whose `Label` matches no installed app; `MEDIUM` = plain-name folder not tied to any installed app/CLI; `LOW` = CLI/dev caches (`ms-playwright`, `electron`, `uv`, `gh`… listed only with `--include-low`, info only — not app orphans).
- `--include-system` adds `/Library`, `/etc`, `ProgramData`... (off by default; OS noise there is high and needs sudo). Flag `--platform` is the same test-only hook as in `crumbs_pleco.py`.
- Before presenting, inspect the candidates' contents to identify the removed app (e.g. a `.fcproj` Auto-Save file means user project data, `config.toml`/logs name the tool, `liren.project-graph` = LiRenTech Project Graph, `craft-*`/`FilmCraft` = ArtCraft suite). Report identity + warning per row.
- Review + confirmation + trash exactly as in step 3/4; `crumbs_pleco.py trash` accepts these paths because they are children of scan roots.

**Done when:** candidates are grouped HIGH/MEDIUM/LOW with identities/warnings, and the user picked the exact paths to trash.

### 3. Present the review table and get explicit confirmation

Present the scan results to the user grouped by confidence (`HIGH`, `MEDIUM`, `LOW`) with paths, sizes, owners, and warnings:

- running processes to quit first
- root / system-owned files needing sudo or Administrator
- shared-vendor folders and sibling apps (never delete blindly)
- `Documents` hits — user files may be inside
- iCloud `Mobile Documents` (macOS) — user files may live there
- registry keys (Windows) — not moved to Trash, must be deleted manually after export
- drivers / kernel extensions / HAL / audio plug-ins — prefer vendor uninstaller

Then ask what they want to remove (e.g. all `HIGH` items, `HIGH` + selected `MEDIUM` items, specific numbered items, or cancel). Use `clarify` or a concise direct prompt.

Never delete `LOW` items, iCloud `Mobile Documents`, shared vendor folders, system/kernel extensions, registry keys, or personal files inside `Documents` without the user explicitly naming them.

**Done when:** the user explicitly approves the exact set of paths/actions.

### 4. Clean up safely in order

Execute only what the user approved, in this exact order:

1. **Quit running processes** (if any, ask first):
   - macOS: `osascript -e 'tell application "<App>" to quit'`
   - Windows: close the app normally; if it hangs, `taskkill /IM <exe> /F` (approved)
   - Linux: `pkill -TERM <name>` (approved)
2. **Unload background agents BEFORE deleting their files:**
   - macOS user LaunchAgent: `launchctl bootout gui/$(id -u) <plist>`; system daemon: `sudo launchctl bootout system <plist>`
   - Linux user unit: `systemctl --user disable --now <unit>`; system unit: `sudo systemctl disable --now <unit>`
   - Windows: remove/disable Startup folder shortcut, or Settings > Apps > Startup / Task Scheduler / Services (`sc stop` + `sc delete` only if user approved)
3. **Move approved user-owned files to Trash** with the helper (reversible — never `rm -rf` user files):
   ```bash
   python3 ~/.hermes/skills/system/crumbs-pleco/scripts/crumbs_pleco.py trash "<path1>" "<path2>" ...
   ```
   The helper enforces an allowlist (only children/grandchildren of scan roots), refuses protected names, refuses scan roots/system dirs, and refuses root-owned POSIX files (use sudo step below).
4. **Clear in-memory preference cache** (macOS, if a bundle ID / plist was cleaned): `defaults delete <bundle-id> 2>/dev/null || true` — for a legacy plain-name plist (`MiniLauncher.plist`) the domain is the filename stem (`defaults delete MiniLauncher`).
5. **Remove approved root-/admin-owned files and receipts** (only if present and approved):
   - macOS/Linux: `sudo rm -rf <exact-approved-path>`; macOS receipts `sudo pkgutil --forget <pkg-id>`
   - Windows: elevated PowerShell `Remove-Item -LiteralPath '<exact path>' -Recurse -Force`; uninstall leftovers from Program Files may need admin
   - Linux package-managed files: prefer `sudo apt remove --purge`, `rpm -e`, `pacman -Rns`, `flatpak uninstall --delete-data`, `snap remove --purge` so the package DB stays clean
   - Registry keys (Windows): user must export first (`reg export <key> <file>`), then delete via `reg delete` / Regedit; the script never touches registry
6. **Optional reminders** (only if relevant):
   - macOS: `tccutil reset All <bundle-id>`, System Settings > General > Login Items & Extensions, Keychain Access
   - Windows: Settings > Apps > Installed apps / Startup, Task Scheduler, Defender exclusions
   - Linux: check `~/.config/autostart`, `~/.config/systemd/user`, dconf/gsettings if mentioned

**Done when:** all approved items are trashed/removed, active agents unloaded, and errors (if any) reported.

### 5. Re-scan to verify clean state

Re-run the same `scan` command and flags. Confirm no approved items remain.

- Report: items moved to Trash + total space reclaimed, any root/admin/registry/manual items remaining (Keychain, Login Items, registry keys), and remind the user to empty Trash / Recycle Bin once satisfied.
- **Done when:** re-scan output confirms 0 approved items remain.

## Quick Reference

```bash
# 1. Dry-run scan by app name (macOS, Windows, Linux)
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/crumbs_pleco.py scan "App Name"

# 2. Scan with explicit ids / vendor (app already deleted)
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/crumbs_pleco.py scan "Arc" --bundle-id company.thebrowser.Browser --vendor thebrowser

# 3. JSON output for programmatic inspection
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/crumbs_pleco.py scan "App Name" --json

# 4. List scan roots for this machine
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/crumbs_pleco.py where

# 5. Move approved user-owned leftovers to Trash / Recycle Bin
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/crumbs_pleco.py trash "$HOME/Library/Caches/com.example.app" "$HOME/Library/HTTPStorages/com.example.app"

# 6. Self-test the scanner against throwaway fixture trees (any OS)
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/selftest.py

# 7. Orphan scan: entries in the scan roots tied to no installed app (read-only)
python3 ~/.hermes/skills/system/crumbs-pleco/scripts/orphan_scan.py --known <still-used-cli-dir> --json /tmp/orphans.json
```

## Pitfalls

- **Short app names (`Arc`, `Zed`, `OBS`, `R`):** naive substring search causes dangerous false positives (`archive`, `search`, `jobs`). The script uses boundary/token matching, skips OS ids, and downgrades short names unless backed by an id — always verify `MEDIUM`/`LOW` rows before approving.
- **Non-obvious ids after deletion:** pass `--bundle-id` (macOS bundle id, Linux desktop id / flatpak id) or `--vendor` (Windows publisher, macOS team). Folder-name inference covers the rest.
- **Shared vendor folders:** Google, Microsoft, Adobe, JetBrains, Spotify AB etc. share `Program Files\<Vendor>`, `AppData\...\<Vendor>`, `Group Containers`, `Application Support/<Vendor>`. Check the sibling-app warning; the scanner only recurses one level into a shared vendor folder and protects the vendor dir itself as `LOW`.
- **Preferences resurrecting (macOS):** deleting a `.plist` alone can be undone by `cfprefsd`. Run `defaults delete <bundle-id>` after trashing it.
- **Active LaunchAgents / systemd units / Startup shortcuts:** deleting the plist/unit without `bootout` / `disable --now` leaves the process running or respawning until reboot.
- **Windows registry & MSIX:** registry keys are reported as `Registry:` rows and are never auto-removed — export first, delete manually. `AppData\Local\Packages` hits are `MEDIUM` (MSIX/Store data) — verify in Settings > Apps.
- **Windows system locations:** `Program Files`, `Program Files (x86)`, `ProgramData` need Administrator; the Recycle Bin step reports failure rather than silently deleting.
- **Linux package managers:** files owned by apt/rpm/pacman/flatpak/snap will come back or leave broken entries if removed by hand — prefer the package manager's purge command.
- **Docs and user folders:** `Documents` hits are capped at `MEDIUM` with a warning — never assume a folder named after the app is garbage.
- **iCloud `Mobile Documents` (macOS):** always `LOW` — user files may live there.
- **TCC / ACL protected dirs:** `~/Library/Cookies`, some `Containers` may be unreadable; the script lists them under Skipped instead of crashing. Do not probe `Desktop`/`Documents` beyond the configured single-level scan.
- **System/kernel extensions, VPNs, virtualizers, antivirus:** never manually `rm -rf` `/Library/Extensions`, `/Library/SystemExtensions`, Windows drivers, or `ParrotAudioPlugin`-style HAL drivers — use the vendor's official uninstaller or `systemextensionsctl`.
- **`--platform` is a test hook:** the script auto-detects the OS; `--platform macos|windows|linux` exists only for fixture/self-tests. Do not use it to scan one OS with another OS's rules.
- **CLI tools sharing app data:** e.g. Antigravity's `agy` CLI keeps credentials in `~/Library/Application Support/Antigravity` even without the desktop app — check whether a CLI is still installed before deleting a HIGH hit.
- **Approved CLI/package paths outside the trash allowlist:** `crumbs_pleco.py trash` only accepts children/grandchildren of its configured scan roots, so global package dirs (e.g. `~/.local/lib/node_modules/<pkg>`) are rejected — move approved user-owned paths reversibly into the OS Trash (collision-safe rename into `~/.Trash` on macOS) instead of falling back to `rm -rf`.
- **Editor and agent config leftovers:** removing a CLI or coding agent often leaves references in editor configs (e.g. `~/.config/zed/settings.json`), skills, or memory — strip only the removed tool's entry while preserving sibling vendor settings (such as unrelated API or completion configs).
- **Verifying trashes on macOS:** `ls ~/.Trash` can return `Operation not permitted` even after the helper moved files successfully — verify with the helper's `TRASH …` lines plus a follow-up `scan`, not by listing `~/.Trash`.
- **Demo / screenshot runs:** to show scan output in docs without exposing real data, point the script at a throwaway fixture tree (`HOME=…` plus `--platform linux|windows` and the matching `USERPROFILE`/`APPDATA`/`XDG_*` overrides), keep fixture paths short, and caption generated visuals as demo-fixture runs.
- **Orphan scan noise:** macOS system dirs share the Library roots (`AddressBook`, `Animoji`, `CloudKit`, `GeoServices`, `familycircled`, `group.com.apple.*`, UUID folders in `Application Scripts`, `/Library/Application Support/Logic`) — `orphan_scan.py` ignores a curated `SYSTEM_NAMES` set + `com.apple`/`group.`-stripped id patterns; extend `SYSTEM_NAMES` when a new OS folder shows up instead of reporting it. `~/Library/Cookies` is TCC-blocked and lands in Skipped (expected, verify via the helper's output, not `ls`).
- **Orphan scan dev caches are not app orphans:** `~/Library/Caches/{ms-playwright,electron,typescript,bun,pip}`, `~/.cache/{uv,huggingface}`, `~/.config/{gh,zed,…}` belong to CLI/dev tooling — keep them in the LOW bucket (`--include-low`, info only) unless the user says the tool is gone.
- **Orphan candidates may belong to a STILL-INSTALLED vendor suite:** e.g. `FilmCraft`, `Craft Fonts`, `craft-anything` all come from ArtCraft while `ArtCraft Launcher` remains installed — check the vendor/app relationship and warn; leftover app data can also contain user content (`FilmCraft/Auto-Save/*.fcproj` = user project) that must be called out and never trashed without explicit approval.
- **Orphan scan identity check before trashing:** peek at each candidate (`config.toml`, logs, `settings.json`, `defaults read <plist>` / `plutil -p`) and a quick web search of reverse-DNS names (`liren.project-graph` = LiRenTech Project Graph, `MiniLauncher` = sasogu/minilauncher) so the user knows what app the orphan came from.

## Verification

A cleanup is complete when:
1. Initial dry-run scan was reviewed and explicitly approved by the user.
2. Approved user-owned items were moved to the OS Trash / Recycle Bin (not hard-deleted) and active LaunchAgents / systemd units / startup entries were unloaded first.
3. A follow-up `scan` confirms all approved items are gone, with exact count and reclaimed size reported. For an orphan cleanup, re-run `orphan_scan.py` with the same flags and confirm `Candidates: 0` (only OS-owned / TCC-skipped rows remain).

See `references/platform-paths.md` for the full list of scan roots per OS, ID sources, and trash/safety mechanics.
