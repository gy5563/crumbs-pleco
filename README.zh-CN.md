<h1 align="center">crumbs-pleco</h1>

<p align="center">
  <b>沿着已卸载 App 留下的痕迹，只清理你选中的文件。</b><br>
  跨平台 Agent Skill：扫描 macOS、Windows 和 Linux 上的 App 残留文件，按可信度分级，并把明确批准的路径移到系统废纸篓/回收站。
</p>

<p align="center">
  <a href="./README.md">English</a> · <b>简体中文</b>
</p>

<p align="center">
  <a href="#安装"><img src="https://img.shields.io/badge/Agent_Skills-open_standard-18181b?style=flat-square" alt="Agent Skills open standard"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/Python-%E2%89%A5_3.9-18181b?style=flat-square" alt="Python 3.9 or later"></a>
  <a href="#展示"><img src="https://img.shields.io/badge/Platforms-macOS_%C2%B7_Windows_%C2%B7_Linux-16a34a?style=flat-square" alt="macOS, Windows and Linux"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-18181b?style=flat-square" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#展示">展示</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#使用">使用</a> ·
  <a href="#工作原理">工作原理</a> ·
  <a href="#安装">安装</a> ·
  <a href="#可以尝试的提示词">可以尝试的提示词</a>
</p>

<p align="center">
  <img src="./assets/demo.gif" width="820" alt="Terminal demo: crumbs_pleco.py scans a removed Spotify app and lists 10 leftovers ranked HIGH and MEDIUM with sizes and risk notes" />
</p>

<p align="center">
  <sub><b>真实扫描</b> — 在一次性 demo fixture 上运行 <code>python3 scripts/crumbs_pleco.py scan "Spotify" --bundle-id com.spotify.client</code>。<br>一条命令列出每条残留的可信度、大小、归属和风险提示，不会修改任何文件。</sub>
</p>

---

## 展示

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="./assets/scan-macos.webp"><img src="./assets/scan-macos.webp" width="400" alt="macOS scan report with 10 leftover rows ranked HIGH and MEDIUM" /></a><br>
      <b>macOS — Library 扫描</b><br>
      <sub>Application Support、Caches、plists、LaunchAgents、Group Containers 和 Documents 均被分类并统计大小。</sub>
    </td>
    <td width="50%" valign="top">
      <a href="./assets/scan-windows.webp"><img src="./assets/scan-windows.webp" width="400" alt="Windows scan report listing AppData, Program Files, ProgramData and Packages leftovers" /></a><br>
      <b>Windows — AppData + Program Files</b><br>
      <sub>Roaming/Local AppData、Program Files、ProgramData、Startup 和 MSIX Packages；系统级条目会标注需要管理员权限。</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="./assets/scan-linux.webp"><img src="./assets/scan-linux.webp" width="400" alt="Linux scan report listing XDG, Flatpak, autostart and systemd user unit leftovers" /></a><br>
      <b>Linux — XDG + Flatpak + systemd</b><br>
      <sub>XDG config、cache、share、state、Flatpak、autostart、systemd 用户单元、/opt 和 /usr/share。</sub>
    </td>
    <td width="50%" valign="top">
      <a href="./assets/trash-verify.webp"><img src="./assets/trash-verify.webp" width="400" alt="Terminal showing two approved paths moved to Trash and a follow-up scan reporting fewer leftovers" /></a><br>
      <b>移到废纸篓 → 验证</b><br>
      <sub>明确批准的路径会移到系统废纸篓或回收站，随后再次扫描确认剩余内容。</sub>
    </td>
  </tr>
</table>

---

## 快速开始

需要 **Python 3.9+**（只用标准库，无需安装任何依赖）。

用 Skills CLI 安装 skill：

```sh
npx skills add gy5563/crumbs-pleco
```

然后对 Agent 说：

```text
"Clean up the leftover files from an app I already uninstalled"
```

或者 clone 后直接运行扫描脚本：

```sh
git clone https://github.com/gy5563/crumbs-pleco.git
python3 crumbs-pleco/scripts/crumbs_pleco.py scan "Spotify"
```

要安装到 Hermes Agent？见[安装](#安装)——如果 skill 目录已经存在，请使用那里的更新命令，不要直接覆盖 clone。

常用命令：

| 命令 | 作用 |
| --- | --- |
| `crumbs_pleco.py scan "App Name"` | 试运行报告——列出每个候选文件，从不删除 |
| `crumbs_pleco.py scan "App" --bundle-id <id> --vendor <name>` | App 已被删除时补充 id/vendor 线索 |
| `crumbs_pleco.py scan "App" --include-system` | 同时包含操作系统拥有的路径（默认关闭） |
| `crumbs_pleco.py scan "App" --json` | 机器可读的报告 |
| `crumbs_pleco.py trash "<path1>" "<path2>"` | 把明确批准的路径移到废纸篓/回收站 |
| `crumbs_pleco.py where` | 列出本机实际存在的扫描根目录 |
| `orphan_scan.py --json /tmp/orphans.json` | 无 App 名称可搜索时，只读扫描孤儿残留 |
| `python3 scripts/selftest.py` | 使用一次性 fixture 测试 macOS、Windows、Linux 三种配置 |

## 使用

### 1. 扫描指定 App（试运行）

```sh
python3 scripts/crumbs_pleco.py scan "Recordly"
```

报告会把候选文件分组：

- **Still Installed** — App bundle 或安装记录仍然存在；先卸载它，或有意识地把它一起移走。
- **IDs matched / Vendors inferred** — 本次匹配使用的标识符和厂商线索。
- **Candidate Files** — 按 `HIGH` / `MEDIUM` / `LOW` 分级，并显示 owner、大小、类别、完整路径和风险提示。
- **Skipped (Permission Denied)** — 进程无法读取的路径（例如 macOS TCC 保护的 `~/Library/Cookies`）。
- 视情况还会出现 **Running Processes**、**Sibling Apps From Same Vendor**、**Vendor Uninstaller Found** 和 **Installer / Package Receipts**。

App 已被删除或 ID 不明显时使用线索参数：

```sh
python3 scripts/crumbs_pleco.py scan "Arc" --bundle-id company.thebrowser.Browser --vendor thebrowser
python3 scripts/crumbs_pleco.py scan "Spotify" --bundle-id com.spotify.client --json > /tmp/spotify.json
```

`--platform macos|windows|linux` 只是测试/fixture 钩子；正常使用会自动识别当前系统。

### 2. 检查并确认精确路径

移动任何文件前先检查表格。`HIGH` 是最安全的一级但仍值得核对；`MEDIUM`/`LOW` 需要额外小心（Documents、iCloud 数据、共享厂商目录、CLI/dev 缓存）。`Documents` 命中最高只标为 `MEDIUM`，iCloud `Mobile Documents` 和风险较高的插件保持 `LOW`。

### 3. 把批准路径移到废纸篓

```sh
python3 scripts/crumbs_pleco.py trash \
  "/Applications/Recordly.app" \
  "$HOME/Library/Application Support/Recordly" \
  "$HOME/Library/Logs/Recordly" \
  "$HOME/Library/Preferences/dev.recordly.app.plist"
```

`trash` 只接受精确路径，并强制白名单：必须是扫描根目录的子目录或孙目录；会拒绝扫描根目录本身、受保护的系统名称和 root 拥有的 POSIX 文件。macOS 上如果删除了 plist，记得清理偏好缓存：

```sh
defaults delete <bundle-id> 2>/dev/null || true
```

### 4. 验证

```sh
python3 scripts/crumbs_pleco.py scan "Recordly"
```

干净的结果会显示没有残留文件。如果 App 仍在 `/Applications`，扫描会把 bundle 标为 `HIGH`——请先卸载它，或把它包含在批准的路径中。

### 孤儿扫描（不知道 App 名称）

使用 `orphan_scan.py` 列出扫描根目录中不匹配任何已安装 App 或 CLI 工具的条目。它只读，并沿用同一套检查/trash 规则：

```sh
python3 scripts/orphan_scan.py --json /tmp/orphans.json
python3 scripts/orphan_scan.py --known Antigravity --known agy --include-low
```

- `--known NAME` 把仍被 CLI 使用的数据目录标记为使用中；可重复。
- `--include-system` 额外扫描 `/Library` 等系统目录（只读）。
- `--include-low` 显示 CLI/dev 缓存（`ms-playwright`、`electron`、`uv`、`gh`…），仅供信息参考。
- 孤儿扫描会跳过 `Documents`、iCloud `Mobile Documents` 和系统拥有的名称；移动前先查看候选目录内容确认来源。

## 工作原理

完整的分步 Agent 流程见 [SKILL.md](./SKILL.md)，所有扫描根目录、ID 来源和废纸篓机制见 [references/platform-paths.md](./references/platform-paths.md)。

- **铁律：扫描从不删除** — 每次运行都是只读的检查表格；`trash` 只接受你明确指定的精确路径。
- **识别仍安装的 App** — macOS 读取 `Info.plist` bundle，Windows 读取注册表卸载项，Linux 解析 `.desktop`、dpkg/rpm/pacman、Flatpak 和 Snap，避免把已安装 App 误报为残留。
- **可信度 + 风险提示** — HIGH / MEDIUM / LOW 三级；共享厂商目录受保护，`Documents` 命中最多 MEDIUM，iCloud 数据、kext/驱动/HAL 插件为 LOW，Windows 注册表项只报告、从不自动删除。
- **无名称孤儿扫描** — `orphan_scan.py` 枚举扫描根目录下不匹配已安装 App、CLI 二进制或已知 dev 缓存的顶层条目，并把 CLI/dev 工具标为 LOW 仅供参考。
- **各平台可逆、按顺序清理** — macOS 移到 `~/.Trash`，Linux 使用 FreeDesktop `.trashinfo`，Windows 通过 PowerShell 移到回收站；白名单会拒绝扫描根目录、受保护系统名和 root 拥有的 POSIX 文件。清理前先退出进程并卸载 LaunchAgent/systemd 单元；Windows 注册表项需手动导出后再删除。
- **零依赖** — Python 3.9+ 标准库脚本；自测会用临时 fixture 覆盖三种系统配置。

## 安装

本仓库遵循开放的 [Agent Skills](https://agentskills.io) 格式（`SKILL.md` + 随附的 `scripts/` 和 `references/`）。

| Agent | 安装命令 |
| --- | --- |
| **Skills CLI** | `npx skills add gy5563/crumbs-pleco` |
| **Hermes Agent** | `git clone https://github.com/gy5563/crumbs-pleco.git ~/.hermes/skills/system/crumbs-pleco` |
| **Claude Code** | `git clone https://github.com/gy5563/crumbs-pleco.git ~/.claude/skills/crumbs-pleco` |
| **Codex** | `git clone https://github.com/gy5563/crumbs-pleco.git ~/.agents/skills/crumbs-pleco` |
| **通用 / 本地** | `git clone https://github.com/gy5563/crumbs-pleco.git <your-skills-dir>/crumbs-pleco` |

> **更新已有安装：** `git clone` 到已存在的目录会报 `destination path ... already exists`。如果 `~/.hermes/skills/system/crumbs-pleco` 已经是 git clone，用 `git -C ~/.hermes/skills/system/crumbs-pleco pull` 更新。如果只是普通拷贝（或上面的 clone 因目录已存在而失败），用下面的命令刷新：

```sh
git clone https://github.com/gy5563/crumbs-pleco.git /tmp/crumbs-pleco
cp -R /tmp/crumbs-pleco/. ~/.hermes/skills/system/crumbs-pleco/
rm -rf /tmp/crumbs-pleco
```

## 可以尝试的提示词

```text
扫描我的 Mac 上某个已经卸载的 App 留下的残留文件，先给我看清单。
清理 Spotify 在 Windows 的 AppData、Program Files 和 Documents 里的残留。
找出 Zoom 在 Linux 上留下的所有文件，让我选择要移到废纸篓的内容。
找出不属于任何已安装 App 的残留，先给我看孤儿文件列表再决定是否清理。
```

## 架构

<details>
<summary><strong>仓库结构与工作流</strong></summary>

```text
crumbs-pleco/
├── SKILL.md                        # Agent 流程：扫描 → 检查 → 批准 → 移入废纸篓 → 验证
├── scripts/
│   ├── crumbs_pleco.py             # 跨平台扫描器 + 安全废纸篓移动器（只用标准库）
│   ├── orphan_scan.py              # 只读孤儿残留扫描（无 App 名称）
│   └── selftest.py                 # macOS、Windows、Linux 配置的 fixture 测试
├── references/
│   └── platform-paths.md           # 扫描根目录、ID 来源、可信度规则、废纸篓机制
└── assets/                         # 本 README 使用的 demo GIF 和扫描报告截图
```

</details>

<details>
<summary><strong>各平台扫描范围</strong></summary>

| 平台 | 扫描根目录 |
| --- | --- |
| **macOS** | `~/Library`（Application Support、Caches、Preferences、Containers、Group Containers、LaunchAgents、Logs、WebKit、HTTPStorages、Audio plug-ins…）、`/Library`、`~/Documents`、`~/Applications`、`~/.config` / `~/.cache` / `~/.local`、CLI bin 目录、home dotfiles |
| **Windows** | AppData（Roaming、Local、Programs、Packages）、ProgramData、Program Files、Program Files (x86)、Documents、Startup 目录、home dotfiles、`HKCU`/`HKLM` Software 注册表键（只报告） |
| **Linux** | `~/.config`、`~/.cache`、`~/.local/{share,state,bin}`、`~/Documents`、`~/.config/autostart`、systemd 单元、Flatpak `~/.var/app`、Snap、`/opt`、`/usr/share`、`/etc`、`/var/cache` |

`orphan_scan.py` 使用相同的根目录（但排除 `Documents` 和 iCloud `Mobile Documents`），跳过系统拥有的名称，只报告不匹配任何已安装 App、CLI 二进制或已知 dev 缓存的条目。

</details>

<details>
<summary><strong>故障排查</strong></summary>

- **已删除的 App 扫描结果很少或为空：** 加上 `--bundle-id <id>`（macOS bundle id、Linux desktop id 或 Flatpak id）或 `--vendor <name>`（Windows publisher），然后重新运行。
- **不知道文件是哪个 App 留下的：** 运行 `python3 scripts/orphan_scan.py --json /tmp/orphans.json`（只读），检查候选文件后只 trash 你批准的精确路径。用 `--known <name>` 标记仍在使用的 CLI 数据；用 `--include-low` 查看标为 LOW 的 CLI/dev 缓存。
- **某路径因 root-owned / 系统位置被跳过：** 该项需要 `sudo` 或管理员 shell——SKILL 流程包含这一步；`trash` 会故意拒绝。
- **`~/Library/Cookies` 或其他目录显示为 skipped：** macOS TCC 阻止了读取；给 Full Disk Access 或手动清理该目录。
- **删除 plist 后偏好设置又回来了（macOS）：** 删除后运行 `defaults delete <bundle-id>`。
- **想在本机验证脚本：** 运行 `python3 scripts/selftest.py`——它在临时目录创建一次性 fixture，不会触碰真实用户文件。

</details>

## 许可证

本项目基于 MIT License 发布，详情见 [LICENSE](./LICENSE)。

使用 [readme-craft](https://github.com/gy5563/readme-craft) 打造 👻
