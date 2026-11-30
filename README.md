# 可移植健身教练 · 1.6.0

循证、可移植、可跨对话续接的健身教练技能包。数据存本地文件，所有数字由确定性脚本计算，计划修改必须经用户逐条批准。

- **5 分钟装好**：看 [`QUICKSTART.md`](QUICKSTART.md)
- **要发给别人**：看 [`SHARE-AND-USE.md`](SHARE-AND-USE.md)
- **要改代码/发版**：看 [`references/13-skill-lifecycle.md`](references/13-skill-lifecycle.md) 与 [`references/14-quality-gates.md`](references/14-quality-gates.md)

## 它解决什么

| 你的问题 | 它怎么答 |
|---|---|
| 今天练什么？ | `plan next`：按上次训练轮转，给组次/上次重量/建议重量；没历史就写“保守试重” |
| 吃多少？ | `metrics targets`：BMR/TDEE/宏量；数据够时可用 `--use-expenditure` 走自适应估算 |
| 练得够不够？ | `metrics volume`：按肌群对照 MEV/MAV/MRV；RIR 缺失单列，不冒充有效容量 |
| 这周要不要改？ | `metrics report`：七段复盘，只给一个改动 |
| 改了会不会乱？ | `proposal → approve → apply`：版本 +1、hash 更新、写审计 |
| 换手机会不会丢？ | `export` / `import`：JSON bundle，事件按 id 去重 |
| 数据是不是真的？ | `doctor` + `validate`：计划 hash、事件结构、餐次合计、备份新鲜度 |

## 1.6.0 新增

- `scripts/update.py`：向公开 GitHub 仓库的 latest release 检查更新；强制 SHA256 校验、zip 防穿越、更新前备份、失败自动回滚。
- `update.json`：远端仓库/资产配置；fork 后改这一处即可。
- `references/15-update.md`：更新契约、命令、安全边界、发布后验证。
- 自检从 23 项扩到 24 项：mock Release 的 `check`、`apply --dry-run`、坏校验和阻断。

> 1.5.0 旧包还没有 `update.py`，需先手动换到 1.6.0 一次；之后才能用 `update.py check/apply/rollback`。详见 `references/15-update.md`。

## 1.5.0 新增

- `metrics expenditure`：透明能量平衡（摄入均值 − 体重斜率×7700），带区间/覆盖率/置信度。
- `coach.py doctor`：环境、数据、权限、备份、计划完整性体检。
- `scripts/release.py`：一键门禁 + 两种 zip + SHA256 + 可验证清单。
- `schema/`：profile/goals/plan/event/bundle 机器可读契约。
- 餐次“合计 = 明细逐项之和”写入代码与校验。
- `references/12–14`：成熟项目对标、技能包生命周期、质量门禁。

## 先看哪份

| 你是谁 | 先读 |
|---|---|
| 新用户 | `QUICKSTART.md` → `references/08-intake-questions.md` |
| iPhone / Apple Watch | `QUICKSTART.md` → `references/07-apple-watch-ios.md` |
| 安卓 / 安卓手表 | `QUICKSTART.md` → `references/09-android-health.md`；面板见 `10` |
| 想分享给别人 | `SHARE-AND-USE.md` |
| 想更新到新版本 | `references/15-update.md`；先 `scripts/update.py check` |
| 维护者 / 二次开发 | `references/12` → `13` → `14` → `06` |
| 关心隐私 | `SECURITY.md` |

## 包里有什么

```
fitcoach-portable/
├── SKILL.md                 # 教练主流程与硬规则
├── QUICKSTART.md            # 5 分钟上手
├── SHARE-AND-USE.md         # 分享方法与使用方式
├── CHANGELOG.md / VERSION / update.json  # 变更、版本与远端更新配置
├── RELEASE.json             # 自动生成：逐文件 SHA256（发布时写入）
├── SECURITY.md / LICENSE    # 隐私、安全、许可
├── README-iOS.md / README-Android.md
├── agents/                  # 豆包/OpenAI 宿主显示名
├── references/01–15         # 方法学 / 安全 / 契约 / 证据 / 设备 / 对标 / 生命周期 / 质量 / 更新
├── scripts/
│   ├── coach.py             # 确定性引擎（唯一算数入口）
│   ├── selftest.py          # 24 项端到端自检
│   ├── release.py           # 发布器
│   ├── update.py            # GitHub Release 自更新/回滚
│   ├── sources.py           # 多来源路由/证据记录
│   ├── migrate.py / serve.py / build_android_panel.py
├── schema/                  # JSON Schema
├── data/                    # 动作库 + 食物参考值
├── assets/seed/             # 空白档案 / 基础计划模板
├── assets/android-panel/    # 可选安卓面板（APK + 安装页）
└── examples/                # 建档 / 日常+周复盘 / 分享
```

## 三条循环

1. **日**：`metrics brief` → `plan next` → 记录（截图/照片先 `--preview`）。
2. **周**：`metrics report` → 只选一个改动 → 提案 → 批准 → `apply`。
3. **月/阶段**：减载评估、阶段转换、`export` 备份、`doctor` 体检。

## 验证与发布

```bash
python3 scripts/coach.py doctor
python3 scripts/selftest.py
python3 scripts/release.py
python3 scripts/release.py --verify dist/fitcoach-portable-1.6.0.zip
python3 scripts/update.py check
python3 scripts/update.py apply --dry-run
```

`release.py` 会拒绝：缺必需文件、frontmatter 不合规、自检失败、包内出现 `fitcoach-data/` / token / 私钥 / 缓存、体积 >10 MB。`update.py` 会拒绝：没有 release/zip、没有 `SHA256SUMS`/digest、SHA256 不匹配、zip 路径穿越/符号链接、包内版本与 tag 不一致。

## 隐私

- 用户数据默认在 `fitcoach-data/`，**不随包发布**；`updates/` 只存检查缓存与自动备份，也不含用户数据。
- 不建云账号；服务档只监听 `127.0.0.1`。
- 截图/照片先预览再入库；检索只发通用关键词。
- 详见 `SECURITY.md`。

## 许可

代码 MIT；文档 CC BY 4.0；自建动作/食物数据 CC BY 4.0。外部数据只做可选查询，不整包复制。详见 `LICENSE` 与 `references/12-benchmarks.md` 第 5 节。

> 本技能做运动与营养教育，不做医疗诊断、处方或用药方案。
