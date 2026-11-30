# 06 · 移植、分发与复用

目标：**一份包，任意文件型 agent 可装；换机不丢数据；改模型不改行为。**

## 1. 四种装法

| 平台 | 安装位置 | 触发方式 | 备注 |
|---|---|---|---|
| 豆包 / 本工作台 | `<workspace>/.user_skills/fitcoach-portable/` | 自动或 `$fitcoach-portable` | 需 `agents/doubao.yaml` 的 `interface.display_name` |
| Claude Code | `~/.claude/skills/fitcoach-portable/` 或项目 `.claude/skills/` | 自动匹配 description；`/fitcoach-portable` | 保留目录名与 `SKILL.md` 一致 |
| Codex | `~/.codex/skills/fitcoach-portable/` | 在 `AGENTS.md` 写一行指向 `SKILL.md` | 无自动发现时用显式指针 |
| claude.ai（Skills 上传） | 上传 zip（根目录含 `SKILL.md`） | 对话中提及训练/饮食 | zip 根目录不要多套一层文件夹 |

共同要求：

- 目录名 = frontmatter `name`，ASCII hyphen-case。
- `description` 写清“做什么 + 何时用”，这是唯一触发机制。
- 不依赖第三方包；`coach.py` 只用标准库，Python ≥3.9。
- 用户数据放 `fitcoach-data/`，**不放进技能目录**，否则升级会覆盖或被迫提交隐私数据。

## 2. 包结构（发布形态）

```
fitcoach-portable/
├── SKILL.md                 # 路由 + 硬规则 + 工作流
├── README.md                # 分享包索引
├── QUICKSTART.md            # 5 分钟装好、10 分钟建档
├── SHARE-AND-USE.md         # 分享方法与使用方式
├── CHANGELOG.md             # 版本与变更
├── SECURITY.md              # 隐私、安全、事件响应
├── README-iOS.md            # iOS 分享包使用说明
├── README-Android.md        # 安卓分享包使用说明
├── VERSION                  # 技能版本，如 1.6.0
├── update.json              # 远端仓库/资产配置
├── RELEASE.json             # 发布时自动生成：逐文件 SHA256
├── LICENSE                  # 代码 MIT；文档/自建数据 CC BY 4.0
├── agents/
│   ├── doubao.yaml          # 中文显示名/默认提示
│   └── openai.yaml
├── scripts/
│   ├── coach.py             # 确定性引擎（唯一算数入口）
│   ├── migrate.py           # 旧库迁移
│   ├── serve.py             # 可选 HTTP 兼容层
│   ├── sources.py           # 多来源检索路由/接口检查/证据记录（不联网）
│   ├── build_android_panel.py  # 可选：把单文件 HTML 打成安卓 WebView APK（v2 签名）
│   ├── update.py            # GitHub Release 检查/校验/备份/更新/回滚
│   ├── selftest.py          # 端到端自检（24+ 项）
│   └── release.py           # 门禁 + 两种 zip + SHA256 + verify
├── references/              # 01–15：方法学/营养/安全/契约/证据/移植/设备/提问/面板/检索/对标/生命周期/质量/更新
├── schema/                  # profile/goals/plan/event/bundle/update JSON Schema
├── data/
│   ├── exercises.json       # 动作库 + 容量地标
│   └── foods.json           # 食物参考值
├── examples/                # 建档 / 日常+周复盘 / 分享
└── assets/
    ├── seed/                # 空白档案/目标/计划模板 + 基础计划模板 + sources.json
    ├── panel.html           # 离线训练卡（可选，单文件）
    └── android-panel/       # 可选安卓面板：template.html、install.html、base.apk、fitcoach-panel.apk
                             # 构建密钥 panel-key.p12 不发布
```

发布包不要包含：`__pycache__`、用户 `fitcoach-data/`、token、导出包、个人截图、`panel-key.p12` 签名私钥、`dist/`。
`release.py` 已默认排除；手工打包时按 `references/14` 的 G2 逐项检查。

安卓面板的 APK 只申请 `VIBRATE` + `INTERNET`；HTML 在 `assets/index.html`，不打包用户数据。通用 APK 由 `assets/android-panel/base.apk` 重打包，构建脚本见 `scripts/build_android_panel.py`，新手说明见 `references/10-android-panel.md`。

## 3. 双入口（借用同类项目的最佳实践）

同一个技能要服务两类请求，SKILL.md 里用“开工协议 + 命令表”分流，不靠猜：

- **规划入口**：建档、开计划、改计划、问“今天练什么”。
- **记录入口**：训练组、体重、饮食照片、睡眠、疼痛。

两类请求共享同一份 `log.jsonl` 与同一套 `metrics`，避免“规划 agent 和记录 agent 各有一套数字”。

## 4. 可复用骨架（本次逆向调研的共识）

1. **文件即状态**：`profile/goals/plan/state/log` 五个文件足够；不引入数据库、不依赖云。
2. **确定性工具**：模型只负责理解语言与选择命令，所有算术在脚本里；脚本可拒绝。
3. **append-only + 投影**：记录不删改，纠错追加；导出即备份。
4. **提案-批准-版本**：任何结构改动留痕、可回滚、可审计。
5. **渐进披露**：SKILL.md 保留主流程与硬规则（当前约 350 行），方法学/安全/契约/检索拆到 `references/`，用到才读。
6. **安全前置**：筛查、红旗、疼痛红绿灯写在最显眼处，优先于训练偏好。
7. **零依赖**：`coach.py` 单文件可跑，降低“装不上”的失败率。
8. **可迁移**：JSONL + JSON bundle，任何语言都能读；迁移脚本只读旧库。

参考对象（只学结构，不抄文本/代码）：`npapatheodorou/personal-trainer-skill`（双入口 + 文件记忆）、`danilogj/fitcoach-pro`（确定性工具 + 拒绝语义 + 渐进披露）、`nikitavovch/claude-gym-coach`（skills/subagents/hooks + stats 脚本 + 测试）、`Yuvasee/trainer`（自包含 + append-only + 证据分级）、`felixrieseberg/claude-coach`（skill + 导出文件格式的打包思路）。详细对照与许可边界见项目报告，不在技能内重复。

## 5. 秘密与隐私

- `coach.py init` 自动生成 `token.txt` / `token_read.txt`（600 权限）与 `.gitignore`。
- 永不分发 token；截图中若含 token/二维码/姓名，先打码。
- 服务默认只监听 `127.0.0.1`；要公网必须自己加隧道与额外鉴权，技能不替用户暴露端口。
- 健康数据属于敏感个人信息：备份到私有仓库前确认仓库可见性；不要贴公开 issue。

## 6. 版本

| 变更 | 版本动作 |
|---|---|
| 只改文档/措辞 | patch +1（如 1.5.1） |
| 新增命令/字段，向后兼容 | minor +1（1.6.0） |
| 事件 schema 或计划结构不兼容 | major +1（2.0.0），附迁移脚本 |

升级流程固定为：`export → 替换技能目录 → init → import → validate → doctor → selftest → metrics report`。不要直接覆盖 `fitcoach-data/`；major 先读 `CHANGELOG.md` 的迁移说明。

## 7. 发布检查清单

```bash
python3 scripts/release.py            # py_compile + selftest + 结构门禁 + 打包
python3 scripts/release.py --verify dist/fitcoach-portable-1.6.0.zip
python3 scripts/update.py check       # 远端 release 可发现
python3 scripts/update.py apply --dry-run  # 下载/校验/解压通过，不写入
```

`release.py` 会生成：

- `dist/fitcoach-portable-<ver>.zip`：顶层 `fitcoach-portable/`，适合发文件夹/手动安装。
- `dist/fitcoach-portable-<ver>-flat.zip`：`SKILL.md` 在根，适合 claude.ai 等上传入口。
- `dist/RELEASE-<ver>.json`：逐文件 SHA256。
- `dist/SHA256SUMS`：两个 zip 的校验和。

它会在以下情况拒绝发布：缺必需文件、frontmatter 含非约定字段、`selftest` 失败、包内出现 `fitcoach-data/` / token / 私钥 / `__pycache__`、体积 >10 MB。

- [ ] `SKILL.md` frontmatter 只有 name/display_name/description
- [ ] `agents/doubao.yaml` 中文名 4–10 字，与标题一致
- [ ] 无 `__pycache__`、无 `.db`、无用户数据、无 token
- [ ] 无 `panel-key.p12` 签名私钥；APK 可用 `build_android_panel.py` 的 `verify()` 自检
- [ ] `data/foods.json` 与 `data/exercises.json` 有来源/许可说明
- [ ] `sources.py catalog/check` 可跑；`assets/seed/sources.json` 不含任何 API key
- [ ] 多来源规则写进 SKILL.md：改计划至少两条独立来源，其中一条指南/立场声明/系统综述
- [ ] `LICENSE` 与参考文献许可不冲突（wger 等 AGPL 项目只通过 API 使用，不复制代码）
- [ ] 新机器上从零跑通：`init --demo → log → metrics → report → export/import → doctor`
- [ ] GitHub Release 有 folder/flat zip + `SHA256SUMS`；`update.py check` 与 `apply --dry-run` 通过
- [ ] `updates/` 不在发布包/仓库中；更新备份不含 `fitcoach-data/`
- [ ] README/安装说明放在仓库根目录；面向收包人的 `README-iOS.md` / `README-Android.md` 可放在分享包根目录，不塞进 `references/`

## 8. 数据适配器（按需扩展）

| 来源 | 做法 | 注意 |
|---|---|---|
| 手机健康 App 截图 | 用户发图 → 你读数值 → `log add body/recovery` | 必须让用户核对；不要 OCR 后直接入库；iOS 细则见 `07-apple-watch-ios.md`，安卓见 `09-android-health.md` |
| Apple Watch 训练/睡眠/活动截图 | 先 `--preview` → 用户确认 → `session/recovery`（`source=apple_watch`） | 力量训练不含动作/组次；活动热量不当作加餐依据 |
| 安卓手表/健康 App 截图 | 先 `--preview` → 用户确认 → `session/recovery`（`source=android_watch`） | 华为/小米/OPPO/三星等字段名不同；力量训练不含组次 |
| Apple Health / Google Fit 导出 | 先导出 XML/CSV，写一次性转换脚本 → JSON bundle | 不申请账号权限，不代登录 |
| Garmin / Coros / WHOOP | 优先官方导出文件；API 需用户授权 | 不要把 token 写进技能 |
| wger | 只用其 REST API 取动作元数据（AGPL 代码不复制） | 动作数据 CC-BY-SA，需署名 |
| 旧 hub.db | `migrate.py` | 只读、幂等、迁移后 validate |
| 训练面板 | `serve.py` 兼容旧端点 | 只改 base URL + token |

### 8.1 研究/检索接口（可选）

| 来源 | 做法 | 注意 |
|---|---|---|
| 宿主网页搜索 | `host_web_search`；按能力找，不按工具名找 | 只发通用关键词，不上传健康数据 |
| 宿主网页/PDF 抓取 | `host_page_fetch`；引用前实际打开 | 只看摘要标 `abstract-only` |
| PubMed | E-utilities / MCP；`pubmed` 适配器 | 无 key 可用，限速 3 请求/秒 |
| Europe PMC / OpenAlex / Crossref | REST；交叉核对题录/DOI | 换库不等于第二条独立证据 |
| USDA FDC | REST；`FDC_API_KEY` 只放环境变量 | 中国食物优先本地 `foods.json` |
| Open Food Facts | REST；查包装食品条码/品牌 | 社区数据，必须回看官方标签 |
| wger | 只取动作元数据 | AGPL 代码不复制；数据 CC-BY-SA |
| 自定义只读 JSON | `custom_json`，只读 GET | 不放 token/健康数据；可用于面板计划导入 |

接口清单、配置检查、证据记录：

```bash
python3 scripts/sources.py catalog --json
python3 scripts/sources.py check --json
python3 scripts/sources.py plan --topic "…" --json
python3 scripts/sources.py record --set question=… --set source=… --set level=B --set takeaway=…
```

新增检索适配器时，先写“问题类型 → 来源 → 查询模板”，再写解析，再补 `selftest`；不要把所有来源都塞进 `coach.py`，更不要让脚本替 agent 伪造“已检索”。
