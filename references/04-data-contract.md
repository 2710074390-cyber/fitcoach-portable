# 04 · 数据契约

目标：任何能读文件的 agent 都能接手，任何一次迁移都不丢事件、不重复计数。

## 目录

1. 三层结构
2. 事件表
3. 投影与纠错
4. 计划与哈希
5. 提案流
6. 导出包
7. 兼容 HTTP
8. 迁移映射
9. 版本与校验
10. 证据记录 `evidence.jsonl`（可选，不属于训练事实）
11. 餐次合计与审计
12. 自适应消耗与 `doctor`（派生）
13. Schema 与发布边界

## 1. 三层结构

```
配置层（可覆盖写）  profile.json / goals.json / plan.json / state.json
事实层（append-only） log.jsonl（每行一个事件，含 id）
派生层（随时可重建） brief / report / volume / trend / serve 响应
```

事实层是唯一真相。配置层可以改，但计划改动必须留下 `plan_change` 事件；派生层不落盘（导出除外）。

## 2. 事件表

每条：`{"v":1,"id":"evt-<12hex>","ts":"ISO-8601","type":"...","data":{...}}`

`id = sha256(ts + type + canonical(data))[:12]`，同内容同时间去重；导入时按 id 去重。

| type | 必填 | 可选 | 语义 |
|---|---|---|---|
| `session` | session_id, date | day_id, plan_version, source, started_at, finished_at, duration_min, feel, notes | 一次训练 |
| `set` | session_id, day_id, ex_idx, set_idx | date, exercise, weight_kg, reps, reps_done, rir, rpe, set_type, done | 一组；唯一键四元组 |
| `meal` | meal_id, date | meal_type, source, media_ref, items[], kcal, protein_g, carb_g, fat_g, fiber_g, confidence, note, food_db | 一餐；meal_id 默认 date-meal_type |
| `body` | date | source, weight_kg, bodyfat_pct, muscle_kg, bone_kg, visceral_fat, bmi, water_pct, protein_pct, lean_kg, measured_condition, confidence, raw | 体成分；唯一键 (date, source) |
| `recovery` | date | source, sleep_h, sleep_score, deep_h, rem_h, resting_hr, stress, hrv_ms, spo2_pct, workout, confidence | 恢复；唯一键 (date, source) |
| `note` | text | — | 自由笔记/安全事件 |
| `proposal` | id, change | date, evidence[], patch, status | 计划修改提案 |
| `proposal_decision` | id, decision | note | approved / rejected / applied |
| `plan_change` | to, hash | from, reason, payload | 计划版本变更审计 |

`set` 的 `reps` 是处方字符串（`"6–8"`、`"10"`、`"30分钟"`），`reps_done` 是实际完成次数（数字）。两者不要混用。

设备字段（全部可选，不影响计划轮转与容量口径）：

- `session`：`workout_type`、`active_kcal`、`total_kcal`、`avg_hr`、`max_hr`、`distance_km`、`source_detail`。用于 Apple Watch / 安卓手表 / 其他手表的训练摘要；`source=apple_watch` 或 `android_watch`。
- `recovery`：`active_kcal`、`exercise_min`、`stand_h`、`stand_count`、`mvpa_min`、`steps`、`wrist_temp_c`、`vo2max`、`sleep_start`、`sleep_end`。用于活动环、睡眠与日常活动；`source=apple_watch` 或 `android_watch`。
- `body`：`source=apple_health` / `android_health` 表示来自手机健康 App 或体脂秤同步；同 `(date, source)` 唯一键。

`meal.items[]` 每项：

```json
{"name":"米饭","grams":200,"conf":0.9,"note":"","kcal":233,"p":5.2,"c":51.8,"f":0.6,"fib":0.6,"matched":"米饭","flags":[]}
```

`flags` 由脚本产生：`grams_missing` / `grams_out_of_range` / `unknown_food` / `kcal_out_of_range`。

### 面板 JSON 导入（`log import --file`）

手机面板导出的 payload 是**四类事件的批量包装**，不是新的事实格式：

```json
{
  "sessions": [{"session_id":"2026-11-27-full_a","date":"2026-11-27","day_id":"full_a","plan_version":"1.0",
                "source":"panel","duration_min":52,"started_at":"2026-11-27T18:00:00+08:00",
                "finished_at":"2026-11-27T18:52:00+08:00","notes":"手机面板导出"}],
  "sets": [{"session_id":"2026-11-27-full_a","date":"2026-11-27","day_id":"full_a","ex_idx":0,"set_idx":0,
            "exercise":"腿举","weight_kg":100,"reps":"10–12","reps_done":10,"rir":2,"set_type":"work","done":true}],
  "body": [{"date":"2026-11-27","source":"panel","weight_kg":75.2,"measured_condition":"晨起空腹"}],
  "recovery": [{"date":"2026-11-27","source":"panel","sleep_h":7.2,"resting_hr":55}]
}
```

- `sessions` → `session`；`sets` → `set`；`body` → `body`；`recovery` → `recovery`。
- `body`/`recovery` 走各自的 `(date, source)` 唯一键；同一天重复导入会覆盖，不会翻倍。
- `ts` 缺省：session 用 `started_at`，set 用 `date + 12:00`，body 用 `date + 07:00`，recovery 用 `date + 07:00`。
- 面板是用户手填，不是截图识别：导入前检查日期、动作、单位；有歧义先问，不静默改。RIR 空着的组仍按 `unverified` 计。
- 兼容旧 payload：只有 `sessions`/`sets` 也能导入；`body`/`recovery` 缺省为空。

## 3. 投影与纠错

投影规则：同唯一键取**最后一条**事件。

| 类型 | 唯一键 |
|---|---|
| set | (session_id, day_id, ex_idx, set_idx) |
| session | session_id |
| meal | meal_id |
| body | (date, source) |
| recovery | (date, source) |
| proposal | id（decision 事件改状态） |

纠错流程：不改旧行，追加新事件覆盖。例：

```bash
# 原记录 100kg×6 写错成 105，追加同键事件
coach.py log add set --set date=2026-11-22 --set day_id=push --set ex_idx=0 --set set_idx=0 \
  --set weight_kg=100 --set reps=6 --set reps_done=6 --set rir=2
```

日志永不物理删除；`validate` 会检查 id、必填字段、日期、数值类型。要“清空重来”只能新建数据目录并重新导入，不要在旧日志里删行。

## 4. 计划与哈希

`plan.json` 顶层：

```json
{"plan_version":"3.6","phase":"bulk","phase_title":"增肌期 · 精瘦增长",
 "effective_from":"2026-11-22","weight_semantics":{},"nutrition":{},"notes":"",
 "source":"...","days":[...],"hash":"<sha256>"}
```

哈希只覆盖固定 8 个键：`phase, phase_title, weight_semantics, nutrition, days, notes, source, effective_from`。新增元数据（如 `rpe`、`extracted_at`）不影响哈希；**手改这些键**会让 `validate` 失败。正确改法：改源文件 → `plan import` → 或走提案 `apply`。

每个动作导入时补：`muscle[]`、`secondary[]`、`pattern`、`equipment`。可选保留 `start_weight_kg`（无历史时 `plan next` 的起始建议）、`progression_kg`、`tempo`、`notes`。动作库在 `data/exercises.json`；未识别动作保留原样并在 `volume.unknown_exercises` 列出。

## 5. 提案流

```
proposal(pending) → proposal_decision(approved) → proposal_decision(applied)
                 ↘ proposal_decision(rejected)
```

`apply` 只处理 approved 且带 `patch` 的提案；按 `day.id` 合并天、按动作名合并动作，未提到的原样保留；版本号末位 +1；写 `plan_change` 审计。

`patch` 示例：

```json
{"nutrition":{"kcal":"3000-3100"},
 "days":[{"id":"legs","exercises":[{"n":"杠铃深蹲","sets":4},{"n":"腿举","sets":3}]}]}
```

## 6. 导出包

`export` 生成：

```json
{"schema":"fitcoach-bundle","version":2,"exported_at":"...",
 "profile":{},"goals":{},"plan":{},"state":{},
 "events":[ ... ]}
```

`import` 校验 schema，覆盖配置层，事件按 id 去重追加。整包可用于换机、换 agent、备份到私有仓库（注意 .gitignore 排除 token）。

## 7. 兼容 HTTP（可选）

`serve.py` 用标准库实现，默认 127.0.0.1，鉴权 `Authorization: Bearer <token>`；写操作需 `token.txt`，读操作可用 `token_read.txt`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 无鉴权存活检查 |
| GET | `/plan/current` | 计划 payload + 版本 + hash |
| GET | `/brief` | 与 `metrics brief` 同构 |
| GET | `/metrics?days=` | body/recovery 列表 + 7 日摘要 |
| GET | `/nutrition/summary?days=` | 饮食汇总 |
| GET | `/history?day_id=&ex_idx=&days=` | 动作历史与 e1RM/PR |
| GET | `/backup` | 整包 JSON |
| POST | `/sessions` | 批量 session + set |
| POST | `/body_metrics` | 批量体成分 |
| POST | `/recovery` | 批量恢复 |
| POST | `/nutrition` | 批量餐次 |
| POST | `/export` | 保存客户端导出 |

旧面板迁移只需改 `hub_url` 与 token；字段名保持旧版兼容（`p/c/f/fib` 在 nutrition 入参）。

## 8. 迁移映射（旧 hub.db → 本技能）

| 旧表 | 新事件/文件 | 说明 |
|---|---|---|
| `plan` | `plan.json` + `plan_change` | 取 `created_at` 最新一条；payload 重新规范化并计算 hash |
| `session` | `session` | `started_at` 作 ts |
| `set_log` | `set` | `reps_done`、`rir`、`set_type` 原样；`done=0` 保留标记 |
| `body_metrics` | `body` | `(date, source)` 唯一；raw 可选保留 |
| `recovery` | `recovery` | `workout_json` 存为 `workout` |
| `meals` | `meal` | `items_json` 转 `items[]`；保留已算的总量 |
| `coach_state` | `state.json` | 中文阶段名存 `phase_label`，不覆盖 `phase` |
| `coach_review` | `proposal` + `proposal_decision` | 每条建议一个 `pr-legacy-*`；已并版的标 applied |

迁移只读旧库，重复执行按事件 id 去重；先 `--dry-run` 核对条数，再正式写。迁移后必须 `validate`，并跑一次 `metrics volume` 看 `unknown_exercises`。

## 9. 版本与校验

三个版本号不要混：

- `skill version`：技能包版本（发布用，见 `VERSION`）。
- `plan_version`：用户计划版本，提案 `apply` 时末位 +1。
- `data schema`：事件里的 `v` 与 bundle 的 `version`；升级要写迁移脚本，不兼容就拒绝导入。

交付前自检：

```bash
coach.py validate
python3 scripts/selftest.py
```

`validate` 失败即数据不可信，不要在此基础上给建议。

## 10. 证据记录 `evidence.jsonl`（可选，不属于训练事实）

多来源检索的来源卡片单独放 `fitcoach-data/evidence.jsonl`，append-only，**不要混进 `log.jsonl`**。它不参与 `metrics` 计算，只用于跨对话复查“当时凭什么改计划”。

字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `question` | 是 | 这次回答的问题 |
| `source` | 是 | 机构/作者/文章名 |
| `level` | 是 | A/B/C/D |
| `takeaway` | 是 | 一句话结论 |
| `url` / `doi` | 否 | 至少一个可追溯标识 |
| `year` | 否 | 发表年份 |
| `population` | 否 | 研究人群 |
| `applies_to` | 否 | 适用于用户的哪一部分 |
| `accessed_at` | 否 | 访问日期，默认记录时 |
| `notes` | 否 | 摘要级/局限/利益冲突 |

命令：

```bash
python3 scripts/sources.py record --set question=… --set source=… --set level=B --set takeaway=…
python3 scripts/sources.py list --json
```

同一问题两条独立来源记两条。`export` 导出整包时，`evidence.jsonl` 由用户另行备份；不要把带个人信息的证据记录提交到公开仓库。

## 11. 餐次合计与审计

`meal` 事件同时存明细与合计。硬口径：

```
meal.kcal      == Σ items[].kcal
meal.protein_g == Σ items[].p
meal.carb_g    == Σ items[].c
meal.fat_g     == Σ items[].f
meal.fiber_g   == Σ items[].fib
```

实现方式：

- `calc_meal_items()` 先算每项（四舍五入到 1 位/整数），再**用行值求和**得到合计；不再用未舍入值单独算合计。
- `validate` 复核每个 meal 事件；差异超过 `max(容差, 合计×5%)` 直接报错，小于则警告。
- 旧迁移数据若 `items` 缺少分解值，只警告“跳过合计校验”，不阻断。
- 纠错方式：同日同餐重新 `log add meal` 覆盖（`meal_id=date-meal_type`），不要手改 JSONL。

## 12. 自适应消耗与 `doctor`（派生）

- `metrics expenditure` 是**派生结果，不落盘**：由 `body` 与 `meal` 事件即时计算，公式见 `02-nutrition.md` §7。
- 输出含 `usable`/`confidence`；`metrics targets --use-expenditure` 只在 `usable=true` 时使用。
- `coach.py doctor` 是运行体检，不写事件；检查 Python、必需文件、计划 hash、事件结构、token 权限、备份新鲜度、磁盘、未识别动作。
- `doctor` 的 `warning` 不阻断使用；`error` 退出码 1，先修再训练/发布。

## 13. Schema 与发布边界

- `schema/` 是机器可读的结构契约：`profile/goals/plan/event/bundle`。
- Schema 只表达结构；业务不变量（hash、合计、版本、唯一键）仍由 `coach.py validate` 负责。
- 发布包（`dist/*.zip`）只含技能代码/文档/模板，**不含** `fitcoach-data/`、token、exports、截图、`panel-key.p12`。
- 版本三件套：`VERSION`（技能包）、`plan_version`（用户计划）、事件 `v` / bundle `version`（数据 schema）。升级时分别处理，不要混。
