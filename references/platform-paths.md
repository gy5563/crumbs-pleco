# crumbs-pleco — platform map

Reference for what `scripts/crumbs_pleco.py` scans on each OS, how it finds installed apps, and how trashing stays safe.

Run `python3 scripts/crumbs_pleco.py where` on a machine to see which of these roots exist right now.

## Scan roots

### macOS

User Library: `Application Support`, `Caches` (recurse one level into shared vendor folders), `Preferences`, `Preferences/ByHost`, `Containers`, `Group Containers`, `Saved Application State`, `HTTPStorages`, `WebKit`, `Application Scripts`, `Cookies`, `LaunchAgents`, `Logs`, `QuickLook`, `Services`, `PreferencePanes`, `Screen Savers`, `Input Methods`, `Audio/Plug-Ins/{Components,VST,VST3}`, `Developer`, `Mobile Documents` (iCloud -> always LOW), plus `~/Documents`, XDG-style `~/.config`, `~/.cache`, `~/.local/share`, `~/.local/state`.

System Library: `/Library/Application Support`, `Caches`, `Preferences`, `LaunchAgents`, `LaunchDaemons`, `PrivilegedHelperTools`, `Logs`, `PreferencePanes`, `QuickLook`, `Frameworks`, `ScriptingAdditions`, `Internet Plug-Ins`, `Audio/Plug-Ins/{Components,VST,VST3,HAL}`, `Extensions` (kext -> LOW).

Also: home top-level dotfiles (`~/.<app>`) and folders matching the app name; CLI bin dirs `~/.local/bin`, `/usr/local/bin`, `/opt/homebrew/bin` (symlinks into `.app` bundles or matching binary names); installed `.app` bundles in `/Applications`, `~/Applications`, `/System/Applications`.

### Windows

%APPDATA% (Roaming), %LOCALAPPDATA%, %LOCALAPPDATA%\Programs, %LOCALAPPDATA%\Packages (MSIX, capped MEDIUM), %LOCALAPPDATA%\Temp (capped MEDIUM), %PROGRAMDATA%, %PROGRAMFILES% (e.g. `C:\Program Files`), %PROGRAMFILES(X86)% (e.g. `C:\Program Files (x86)`), %USERPROFILE%\Documents, Startup folders (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup` and `%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs\Startup`), home top-level dotfiles/folders.

Plus registry leftovers (read-only, reported as `Registry:` rows): top-level keys under `HKCU\Software`, `HKLM\Software`, `HKLM\Software\WOW6432Node` matching the app name. These are never trashed — export first, delete manually.

### Linux

XDG: `~/.config`, `~/.cache`, `~/.local/share`, `~/.local/state` (recurse one level into shared vendor dirs), `~/.config/autostart`, `~/.config/systemd/user`, `~/.local/share/applications`, `~/.var/app` (Flatpak), `~/snap`, `~/Documents`; home top-level dotfiles/folders; CLI bin dirs `~/.local/bin`, `~/bin`, `/usr/local/bin`, `/usr/bin`, `/snap/bin`.

System: `/opt`, `/usr/share`, `/usr/share/applications`, `/usr/share/icons`, `/usr/share/pixmaps`, `/usr/local/share`, `/etc/systemd/system`, `/usr/lib/systemd/system`, `/etc/xdg/autostart`, `/var/lib/flatpak/app`, `/var/lib/snapd/desktop/applications`, `/var/cache`, `/etc`.

## Installed-app sources (so installed apps are not flagged as leftovers)

| OS | Sources |
|----|---------|
| macOS | `Contents/Info.plist` of `.app` bundles (+ nested helpers) in `/Applications`, `~/Applications`, `/System/Applications`; `pkgutil --pkgs` receipts; reverse-DNS entries in Library for id inference |
| Windows | Registry `...\CurrentVersion\Uninstall` under HKCU, HKLM, WOW6432Node (DisplayName, InstallLocation, DisplayIcon, Publisher) |
| Linux | `.desktop` files (Name, Exec, Icon, StartupWMClass, file stem id) in user/system/Flatpak/Snap applications dirs; `/opt` folders; `dpkg-query`, `rpm -qa`, `pacman -Qq` |

## Confidence and risk rules

- HIGH: bundle/desktop id match, team-id-prefixed id, exact app name (>=4 compact chars), reverse-DNS segment, multi-token phrase, `.app`/install dir of a still-installed app
- MEDIUM: short app name (<4 chars), single long token match, vendor-level match with no installed sibling, CLI binaries, `Documents` hits, MSIX Packages, registry keys, Temp, short-name `.plist` matches
- LOW: shared vendor folders, Group Containers shared with siblings, iCloud `Mobile Documents`, kext/driver/HAL/audio extensions, vendor matches when siblings exist
- Notes are attached for: unload/disable startup entries, root/Administrator ownership, user Documents caution, registry backup, MSIX verify, iCloud user data, driver/vendor uninstaller preference

## Trash mechanics

| OS | Destination | Notes |
|----|-------------|-------|
| macOS | `~/.Trash/<name>` (timestamp suffix on collision) | `shutil.move`; refuses root-owned files (use sudo step) |
| Linux | `$XDG_DATA_HOME/Trash/files/<name>` + `info/<name>.trashinfo` | FreeDesktop Trash spec (Path URL-encoded, DeletionDate); handles cross-device move |
| Windows | Recycle Bin | PowerShell `Microsoft.VisualBasic.FileIO.FileSystem.DeleteFile/DeleteDirectory(..., SendToRecycleBin)`; fails loudly with hint when elevation is needed |

## Trash safety allowlist

A path can be trashed only when ALL are true:

1. it exists and is not a symlink-escaped path;
2. its name is not a protected system/vendor folder name (Library, AppData, Program Files, Windows, Documents, Desktop, ...);
3. the path itself is not a scan root, app root, bin dir, home directory, or system root;
4. its parent is an allowed root (scan root, bin dir, app root, home) OR its grandparent is a recursive-vendor scan root (e.g. `~/Library/Application Support/Google/Chrome` or `C:\Program Files\Google\Chrome`).

On POSIX, root-owned paths are refused by `trash` (`SKIP ... root-owned file — requires sudo`) — handle those with the explicit sudo step in SKILL.md.

## Subcommands

```
crumbs_pleco.py scan <app> [--bundle-id ID]... [--vendor V]... [--include-system] [--json]
crumbs_pleco.py trash <path>...
crumbs_pleco.py where
```

`--platform macos|windows|linux` (before the subcommand) forces an OS profile — only for fixture tests, never for normal use.
