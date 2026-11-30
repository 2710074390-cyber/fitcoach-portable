# CHANGELOG

> 版本规则：文档/措辞改 patch；新增命令/字段且向后兼容改 minor；事件 schema 或计划结构不兼容改 major。
> 更早版本未保留逐条记录；1.4.0 为本轮改造前的基线。

## 1.6.0 · 2026-11-30

### 新增能力

- **主动更新** `scripts/update.py`：从公开 GitHub Release 检查新版本；强制 `SHA256SUMS`/asset digest 校验；zip 防路径穿越/符号链接；更新前备份、失败自动回滚；支持 `check` / `apply --dry-run` / `apply` / `rollback` / `status`。
- **下载回退**：release 的 `browser_download_url` 被代理重置时，自动改用同一 asset 的 GitHub API 地址（`Accept: application/octet-stream`），仍不绕过 SHA256。
- **远端配置** `update.json`：仓库、API 基址、资产模板、校验和资产；fork 后只改这一处。
- **更新文档** `references/15-update.md`：契约、命令、安全边界、发布后验证、失败表。
- **Schema** `schema/update.schema.json`。

### 测试

- `selftest.py` 从 23 项扩到 24 项：mock GitHub API 的 `check`、`apply --dry-run`、坏 `SHA256SUMS` 阻断。
- 更新器自身零第三方依赖，Python 3.9+。

## 1.5.0 · 2026-11-30

### 新增能力

- **自适应能量消耗** `metrics expenditure`：用“摄入均值 − 体重斜率 × 7700”做透明估算，输出区间、覆盖率、置信度与 `usable`；`metrics targets --use-expenditure` 可在数据充足时替代公式 TDEE。
- **体检命令** `coach.py doctor`：检查 Python 版本、数据目录、必需文件、计划 hash、事件结构、token 权限、备份新鲜度、磁盘空间、未识别动作。
- **发布器** `scripts/release.py`：一键跑 `py_compile` + `selftest` + 结构门禁，生成 folder/flat 两种 zip、`RELEASE.json`、`SHA256SUMS`，并可 `--verify` 检查禁止项。
- **机器可读契约** `schema/`：profile/goals/plan/event/bundle 五份 JSON Schema。
- **示例** `examples/`：建档、日常、周复盘、分享四个真实流程。

### 修复与加固

- **餐次合计硬口径**：`calc_meal_items()` 改为按已四舍五入的行值求和，保证“合计 = 明细逐项之和”；`validate` 增加复核，差异超阈值直接报错。
- **每动作渐进**：`plan next` 现在真正使用 `progression_kg`（此前文档有、代码忽略）；默认上肢 2.5 kg、下肢/铰链 5 kg，按 0.5/2.5 kg 档位取整。
- `validate` 重构为 `collect_validation()`，供 `doctor` 复用；新增未识别动作、餐次分解缺失等警告。
- `metrics brief` 增加 `expenditure` 摘要（仅数据可用时）。

### 文档

- 新增 `references/12-benchmarks.md`：开源（wger/workout.cool/FitTrackee/free-exercise-db/OFF/USDA）与商业（Fitbod/RP/Juggernaut/Alpha Progression/MacroFactor/Hevy/Trainerize/TrueCoach）对标，含采纳/不采纳与许可边界。
- 新增 `references/13-skill-lifecycle.md`：使用者 10 站 + 维护者 8 站、数据状态机、版本策略、交接/退役、Definition of Done。
- 新增 `references/14-quality-gates.md`：测试金字塔、12 个验收场景、10 条数据不变量、G0–G5 门禁、兼容矩阵。
- 新增 `QUICKSTART.md`、`SHARE-AND-USE.md`、`SECURITY.md`、`CHANGELOG.md`。
- `references/02-nutrition.md` 增加自适应消耗章节；`04-data-contract.md` 增加餐次不变量与 schema 说明；`06-porting.md` 更新发布结构与版本流程。
- `README.md` 重写为分享包索引；`SKILL.md` 增加 `doctor`/`expenditure`/发布流程入口。

### 自检

- `scripts/selftest.py` 从 20 项扩展到 23 项：新增自适应消耗正/反用例、餐次合计阻断、doctor + schema。
- 全量自检通过（Python 3.12，临时目录，不碰真实用户数据）。

## 1.4.0 · 基线（2026-11）

- 文件即状态：`profile/goals/plan/state/log.jsonl`，append-only + 投影。
- 确定性引擎：BMR/TDEE、体重趋势、e1RM、容量审计、周复盘、提案批准流。
- 设备截图：Apple Watch/iPhone 与安卓健康 App 五步解析；先 `--preview`。
- 多来源检索：`sources.py` 路由、接口检查、证据记录；改计划至少两条独立来源。
- 可选安卓面板：通用 APK + 个性化构建；数据只存手机。
- 迁移：旧 `hub.db` → 本技能；`serve.py` 兼容 HTTP。
