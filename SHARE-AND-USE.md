# SHARE-AND-USE · 怎么分享，以及对方怎么用

> 适用版本：1.6.0。本文分两部分：**分享方法**（你发给别人）与**使用方式**（别人拿到后怎么跑）。
> 一句话：发**不含任何个人数据**的技能包 zip；对方解压/安装后，先 `doctor`，再 `init`，然后建档。

## 1. 你手里应该有什么

运行 `python3 scripts/release.py` 后，`dist/` 里会有：

| 文件 | 用途 | 给谁 |
|---|---|---|
| `fitcoach-portable-1.6.0.zip` | 顶层是 `fitcoach-portable/` 文件夹 | 直接发文件、手动拷目录、豆包上传文件夹 |
| `fitcoach-portable-1.6.0-flat.zip` | `SKILL.md` 在 zip 根目录 | claude.ai 等“上传 zip”入口 |
| `RELEASE-1.6.0.json` | 文件清单 + 每个文件 SHA256 | 留档/审计 |
| `SHA256SUMS` | 两个 zip 的校验和 | 发给对方核对 |

分享前自检：

```bash
python3 scripts/release.py --verify dist/fitcoach-portable-1.6.0.zip
```

必须看到 `"ok": true`、`"has_skill": true`、`"forbidden": []`。

**绝对不要发**：`fitcoach-data/`、`token*.txt`、`exports/`、个人截图、`panel-key.p12`、任何 `backup-*.json`。
`release.py` 已默认排除这些；手工打包时也要自己检查。

## 2. 三种分享方式

### A. 直接发给朋友（最常用）

1. 发 `fitcoach-portable-1.6.0.zip` + `SHA256SUMS`。
2. 附一段话（可直接复制）：

```text
这是「可移植健身教练」技能包 1.6.0，不含任何人的健康数据。
用法：
1) 解压后把 fitcoach-portable 文件夹放到你的技能目录（或按 README 上传）；
2) 先跑 python3 scripts/coach.py doctor；
3) 新开对话说“按基础教练模式给我建档”；
4) 之后每天发饮食照片/训练记录，每周说“做周复盘”。
先读 QUICKSTART.md。校验和见 SHA256SUMS。
```

3. 对方核对校验和：

```bash
shasum -a 256 fitcoach-portable-1.6.0.zip
# Windows: certutil -hashfile fitcoach-portable-1.6.0.zip SHA256
```

4. 传输渠道：飞书/微信文件、邮件附件、私有网盘。**不要发公开群/公开链接**；健康类技能包即使不含数据，也容易被误传成“带个人档案”的版本。

### B. 传到技能平台

| 平台 | 传什么 | 注意 |
|---|---|---|
| 豆包工作台 | 解压后的 `fitcoach-portable` 文件夹，或平台支持的 zip | 根目录必须有 `SKILL.md`；手机端通常不能管理自定义技能，用桌面端 |
| claude.ai | `-flat.zip` | 不要再套一层文件夹 |
| 其它支持 Skills 的宿主 | 优先 `-flat.zip`；看平台是否要求 `SKILL.md` 在根 | 目录名保持 `fitcoach-portable` |

平台上传后，用一句显式触发验证：`$fitcoach-portable 给我做一次 doctor 体检`。

### C. 放到 Git 仓库 / 团队分发

适合持续维护，不适合直接发“最终用户”。

```bash
cd fitcoach-portable
git init
git add .
git commit -m "fitcoach-portable 1.6.0"
```

- 公开仓库前确认 `LICENSE` 与外部数据许可（见 `references/12-benchmarks.md` 第 5 节）。
- 仓库根 `.gitignore` 应包含：`fitcoach-data/`、`token*.txt`、`exports/`、`dist/`、`__pycache__/`、`panel-key.p12`、`*.bak`。
- 团队用可以打 tag：`git tag v1.6.0`；发版说明直接引用 `CHANGELOG.md`。
- **不要**把真实用户数据作为“示例”提交；示例用 `assets/seed/` 与 `examples/`。

## 3. 对方怎么安装（四种宿主）

### 豆包工作台

1. 解压 zip。
2. 技能页 → `+ 添加` → 上传技能 → 选 `fitcoach-portable` 文件夹。
3. 新开对话：`$fitcoach-portable 按基础教练模式给我建档`。

### Claude Code

```bash
mkdir -p ~/.claude/skills
cp -R fitcoach-portable ~/.claude/skills/
```

项目级：放到 `<项目>/.claude/skills/`。新对话直接说训练/饮食/体重即可自动匹配，或 `/fitcoach-portable`。

### Codex

```bash
mkdir -p ~/.codex/skills
cp -R fitcoach-portable ~/.codex/skills/
```

在 `AGENTS.md` 写：

```text
健身/饮食/体重/训练计划相关请求，先读 ~/.codex/skills/fitcoach-portable/SKILL.md
```

### claude.ai

上传 `fitcoach-portable-1.6.0-flat.zip`；对话中提到训练、饮食、体重、体脂即可触发。

## 4. 对方第一次用（按顺序，不要跳）

```bash
cd fitcoach-portable
python3 scripts/coach.py doctor          # 1. 体检：Python/目录/权限/备份
python3 scripts/coach.py init            # 2. 建数据目录（默认 ./fitcoach-data）
```

然后在新对话里说：

```text
按基础教练模式给我建档。先问必要问题，不要一次问完。
```

agent 会按 `references/08-intake-questions.md` 分 2–3 批问；答完后落盘。最后导入模板：

```bash
python3 scripts/coach.py plan import --file assets/seed/plan-basic-gym.json --version 1.0
# 或 plan-basic-home.json
```

第一次“今天练什么”：

```bash
python3 scripts/coach.py plan next
```

## 5. 日常怎么用（三个循环）

### 日循环（2 分钟）

1. `metrics brief --json`：看周数、上次训练、缺口、待批提案。
2. `plan next`：今天练什么、上次重量、建议重量。
3. 训练后口述/面板导入：组次、重量、RIR。
4. 饮食照片：先 `--preview` 核对，再入库。
5. 手表截图：先归类，再预览，再入库。

### 周循环（10 分钟）

```bash
python3 scripts/coach.py metrics report
```

- 只看一个改动：加组、减组、调热量、减载、换动作。
- 改动必须走 `proposal → approve → apply`；不要手改 `plan.json`。
- 体重只看 7 日均值与 ≥14 天斜率。

### 月/阶段循环（30 分钟）

- 每 4–6 周考虑减载；每 8–12 周评估阶段转换（增肌/减脂/维持）。
- `metrics expenditure --exp-days 28` 看自适应消耗；数据覆盖 <70% 时不要用它改热量。
- `export` 备份；`doctor` 体检；换机按第 6 节。

## 6. 升级、备份、迁移、卸载

### 备份（每周/每月）

```bash
python3 scripts/coach.py export --out backup-$(date +%F).json
```

备份含完整健康数据，只放私有位置；不要进公开仓库/群聊。

### 升级（优先自动）

```bash
python3 scripts/update.py check
python3 scripts/update.py apply --dry-run
python3 scripts/update.py apply --home ./fitcoach-data --verify
```

只接受公开 GitHub Release，必须有 `SHA256SUMS`/digest；更新前备份到 `updates/backups/`，不碰 `fitcoach-data/`。失败自动回滚；手动回滚用 `update.py rollback --backup ...`。

> 如果旧包是 1.5.0：它还没有 `update.py`，先手动解压 1.6.0 覆盖一次（保留 `fitcoach-data/`），之后才能自动更新。详见 `references/15-update.md`。

#### 手动升级（无网络/大版本）

```bash
# 旧版
python3 scripts/coach.py export --out before-upgrade.json
# 替换技能目录（不要覆盖 fitcoach-data/）
# 新版
python3 scripts/coach.py init
python3 scripts/coach.py import --file before-upgrade.json
python3 scripts/coach.py validate
python3 scripts/coach.py doctor
python3 scripts/selftest.py
```

patch/minor 向后兼容；major 先读 `CHANGELOG.md` 的迁移说明。

### 换机

同上：export → 新机 init → import → validate → brief。计划版本、事件数、最近训练应一致。

### 卸载

先 `export`，再删技能目录；`fitcoach-data/` 若不再需要再单独删除。不要先删数据。

## 7. 隐私红线（分享双方都适用）

1. 不发 `fitcoach-data/`、token、exports、截图、backup。
2. 不把健康数据贴到公开 issue/群聊/第三方搜索；检索只发通用关键词。
3. 服务档默认只监听 `127.0.0.1`；公网必须自己加隧道与额外鉴权。
4. `sources.json` 不放 API key；key 只从环境变量读。
5. 截图中含姓名/二维码/token 先打码。
6. 发布包签名私钥 `panel-key.p12` 永远留在构建者本机。

## 8. 排错

| 现象 | 处理 |
|---|---|
| `doctor` 报缺文件 | `coach.py init`；若已有数据，先 `import` 备份 |
| `validate` 报 hash 不匹配 | 手改过计划；重新 `plan import` 或走提案 |
| `metrics targets` 退出码 2 | 缺体重/身高/年龄；按 `missing` 补齐 |
| `metrics expenditure` 退出码 2 | 体重或饮食记录不足；先补 14–28 天 |
| 餐次合计 ≠ 明细 | 重新 `log add meal` 覆盖同日同餐；不要手改日志 |
| 截图数值不确定 | 重截/补日期/确认单位；不要猜 |
| 平台找不到技能 | 用 `-flat.zip`；确认 `SKILL.md` 在根；目录名不改 |
| APK 装不上 | Android 7+；允许未知来源；Play 保护选“仍然安装” |

## 9. 分享话术模板（短版）

```text
给你一个本地优先的健身教练技能包（1.6.0），不含任何个人数据。
解压后按 QUICKSTART.md 装；先跑 doctor，再 init，然后说“按基础教练模式给我建档”。
它会把计划/训练/饮食/体重存成本地文件，所有数字由脚本算，改计划需要你批准。
每周说“做周复盘”即可。校验和见 SHA256SUMS。
```

## 10. FAQ

**Q：对方没有 Python 能用吗？**
A：基础对话可以，但确定性计算、导出、体检需要 Python 3.9+。没有 Python 时只能当“聊天教练”，不建议。

**Q：能把我的档案一起发吗？**
A：不要。档案是敏感健康数据。要交接，单独发 `export` bundle，并先取得本人同意。

**Q：能发到公开 GitHub 吗？**
A：可以发**不含数据**的技能包；先读 `LICENSE` 与 `references/12` 的许可边界。不要发 `fitcoach-data/`。

**Q：手机能装吗？**
A：技能安装通常在桌面端/有文件权限的宿主完成；手机端用于日常对话与发截图。安卓可选面板见 `references/10`。

**Q：版本怎么选？**
A：优先最新 minor；major 升级先看 `CHANGELOG.md` 的迁移说明。
