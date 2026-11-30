# 15 · 主动更新（GitHub Release）

本文件定义 `scripts/update.py` 的远端契约、命令、安全边界与回滚流程。改动更新器时，同时改本文件、`selftest.py`、`CHANGELOG.md`。

## 1. 它解决什么

技能包会持续迭代，但用户不应该重新下载、手动覆盖、再担心丢数据。`update.py` 做四件事：

1. **检查**：向公开 GitHub 仓库的 latest release 询问版本，不联网时不报假消息。
2. **校验**：只接受带 `SHA256SUMS` 或 asset `digest` 的 zip；没有校验和就拒绝。
3. **应用**：下载 → 解压 → 校验版本 → 备份当前技能 → 覆盖代码/文档/模板；**永远不碰 `fitcoach-data/`**。
4. **回滚**：更新后语法/体检失败，自动从备份恢复；也可手动 `rollback`。

它**不会静默自动更新**。用户必须显式运行 `check` / `apply`；教练 agent 也只能在用户明确要求时运行。

## 2. 远端契约

仓库根目录 `update.json`：

```json
{
  "schema": "fitcoach-update-config",
  "repo": "2710074390-cyber/fitcoach-portable",
  "api_base": "https://api.github.com",
  "asset_template": "fitcoach-portable-{version}.zip",
  "checksum_asset": "SHA256SUMS",
  "channel": "latest"
}
```

GitHub Release（tag `v<version>`）必须包含：

| 资产 | 必需 | 用途 |
|---|---|---|
| `fitcoach-portable-<version>.zip` | 是 | folder 布局；顶层 `fitcoach-portable/` |
| `fitcoach-portable-<version>-flat.zip` | 否 | claude.ai 等上传入口 |
| `SHA256SUMS` | 是（或 asset digest） | 更新器校验下载包 |
| `RELEASE-<version>.json` | 否 | 审计用逐文件清单 |

`update.py` 优先用 asset 的 `digest`（`sha256:...`）；没有就下载 `SHA256SUMS`，按文件名匹配。两样都没有 → 退出码 2，不更新。

## 3. 命令

```bash
# 只检查，不下载、不写入；默认写 updates/last-check.json
python3 scripts/update.py check
python3 scripts/update.py check --json

# 看上次检查缓存
python3 scripts/update.py status

# 下载、校验、解压，但不覆盖（推荐先跑）
python3 scripts/update.py apply --dry-run

# 正式更新；--home 用于更新后 doctor
python3 scripts/update.py apply --home ./fitcoach-data --verify

# 同版本重装（仅修复损坏安装时用）
python3 scripts/update.py apply --force

# 回滚到自动备份
python3 scripts/update.py rollback --backup updates/backups/fitcoach-portable-<old>-<ts>.zip
```

全局参数：

| 参数 | 说明 |
|---|---|
| `--repo owner/name` | 覆盖 `update.json` 的仓库；fork 用户必填 |
| `--api-base URL` | 覆盖 GitHub API 基址；默认 `https://api.github.com` |
| `--timeout N` | 网络超时秒数，默认 30 |
| `--json` | 机器可读输出 |

退出码：`0` 成功/已最新；`2` 拒绝（无 release、无资产、无校验和、校验失败、zip 不安全）；`1` 网络/内部错误。

### 3.1 首次从 1.5.0 升级（旧包没有 update.py）

1.5.0 尚未内置更新器，不能自己“点一下更新”。二选一：

- **推荐**：手动解压 `fitcoach-portable-1.6.0.zip`，用新目录替换旧技能目录（保留 `fitcoach-data/`），跑 `doctor`；之后就能用 `update.py`。
- **只取更新器**：从仓库下载 `scripts/update.py` 放进旧包的 `scripts/`（旧包没有 `update.json` 也能用默认仓库），先 `check`，再 `apply --dry-run`，确认后正式 `apply`。

从 1.6.0 起才支持“检查→校验→备份→更新→回滚”的完整链路；这是 bootstrap 的一次性动作，不是常规更新流程。

## 4. 应用流程与数据边界

`apply` 的固定顺序：

1. 读取本地 `VERSION`，请求 `releases/latest`。
2. 比较 SemVer；本地已最新且没 `--force` → `updated=false`，退出 0。
3. 选 folder zip；下载到临时目录，限制 20 MB。
4. 校验 SHA256；不匹配直接退出 2，不写任何文件。
5. 安全解压：拒绝绝对路径、`..`、符号链接、加密条目；解压后限制 50 MB。
6. 校验 zip 内 `VERSION` 与 release tag 一致。
7. 备份当前技能到 `updates/backups/`（排除 `fitcoach-data/`、`updates/`、`dist/`、token、私钥、缓存）。
8. 复制新文件到技能目录；**排除 `fitcoach-data/`、`updates/`、`dist/`、`.git`**。
9. `py_compile` 新 `coach.py` + `update.py`；`--verify --home` 再跑 `doctor`。
10. 任一步失败 → 自动 `restore_backup()`，原样回滚。

用户数据始终在 `fitcoach-data/`；更新器不读取、不复制、不删除它。备份 zip 也不含它。

## 5. 安全边界

- **只信 GitHub**：下载地址必须是 `https://*.github.com` / `https://*.githubusercontent.com`，或测试用的 `http://127.0.0.1`；其它 URL 拒绝。
- **下载回退**：优先 release 的 `browser_download_url`；被代理/网络重置时，回退到同一 release asset 的 API 地址（`Accept: application/octet-stream`），仍只走 GitHub。
- **校验和强制**：没有 `digest` 或 `SHA256SUMS` 就不更新；不靠 TLS 单独兜底。
- **不执行远端代码**：更新器只复制文件，不运行 release 里的脚本；`py_compile`/`doctor` 只针对已知入口。
- **不绕过认证**：公开仓库无需 token；需要 token 时只从 `GITHUB_TOKEN` / `GH_TOKEN` 环境变量读，不写入 `update.json`、不打印。
- **不自动更新**：没有 cron、没有启动时静默检查；`check` 只读，`apply` 才写。
- **可回滚**：每次 `apply` 前都有 `updates/backups/` 备份；回滚保留用户数据。
- **不把更新状态入库**：`updates/last-check.json` 只是缓存，不是训练事实，不参与 `validate` 的事件校验。

## 6. 版本与发布

| 变更 | 版本 |
|---|---|
| 只改文案/文档 | patch |
| 新增命令/字段，向后兼容 | minor |
| 事件/计划结构不兼容 | major（附迁移） |

发布流程：

```bash
python3 scripts/release.py
python3 scripts/release.py --verify dist/fitcoach-portable-<ver>.zip
# GitHub 建 tag v<ver> + release，上传 folder/flat zip + SHA256SUMS
python3 scripts/update.py check --repo <owner>/<repo>
```

发布后必须验证：

1. `check` 返回 `latest_version` 与新 tag 一致；
2. `apply --dry-run` 校验通过、`staged_version` 一致；
3. 在临时副本上跑一次 `apply`，确认 `VERSION` 变化、`fitcoach-data/` 未变；
4. `rollback` 能回到旧版本；
5. 删除 `updates/` 后 `check` 仍可重建缓存。

## 7. 常见失败

| 现象 | 原因 | 处理 |
|---|---|---|
| `远端没有可用的 release` | 仓库没有 release / tag 不是 latest | 先建 release；或 `--repo` 指错 |
| `GitHub API 返回 HTTP 403` | 共享 IP 匿名配额耗尽（60 次/小时） | 设置 `GITHUB_TOKEN`/`GH_TOKEN`，或等约 1 小时 |
| `release 没有 ... zip 资产` | 只传了源码 zip、没传构建包 | 上传 `fitcoach-portable-<ver>.zip` |
| `没有 SHA256SUMS 或 asset digest` | release 缺校验资产 | 上传 `SHA256SUMS`；不要绕过 |
| `SHA256 不匹配` | 包损坏/被替换/校验文件旧 | 重新下载；核对 release 资产 |
| `zip 含路径穿越` | 包结构异常 | 拒绝；重新用 `release.py` 打包 |
| `zip 内 VERSION 与 release 不一致` | tag 与包版本不一致 | 重新打 tag/包 |
| `更新后 py_compile 失败` | 新包语法错误 | 已自动回滚；看备份与 stderr |
| `更新后 doctor 失败` | 数据/权限问题 | 已自动回滚；先修数据再更新 |

## 8. 测试

`selftest.py` 覆盖：

- 版本比较（`v1.6.0` / `1.6.0` / 预发布）；
- 本地 mock GitHub API 的 `check`；
- `apply --dry-run` 的下载、SHA256、解压、版本一致性；
- 坏 `SHA256SUMS` 必须退出 2；
- `update.py status` 不联网也能读缓存。

发布前还要在临时副本上跑一次**真实 apply + rollback**：确认 `VERSION` 变化、`fitcoach-data/` 字节不变、备份存在、回滚回旧版本。`selftest` 的 dry-run 不能代替这一步。

真实 release 还应验证 `browser_download_url` 失败时的 API asset 回退（`Accept: application/octet-stream`）。

发布门禁 G3 要求这些用例全绿，且 `release.py` 的 `REQUIRED` 含 `scripts/update.py`、`update.json`。
