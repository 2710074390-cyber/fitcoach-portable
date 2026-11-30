# 12 · 成熟项目对标：开源、商业与开放数据

> 目的：把成熟项目的**产品结构、数据流和边界**拆出来，只学结构与原则，不抄代码、不抄文案、不复制数据库。
> 复核日期：2026-11-30。产品功能会变，引用以各自公开文档为准。

## 0. 结论先行

本技能最后选择的是**“文件即状态 + 确定性引擎 + 提案批准流 + 可解释自适应”**，而不是做一个聊天版商业 App。原因：

1. 商业产品的核心壁垒在**算法与数据规模**（Fitbod 400M+ 训练记录、MacroFactor 自适应消耗模型），个人技能包复制不了，也不应该假装复制。
2. 开源产品（wger、workout.cool、FitTrackee）证明：**结构化动作库 + 计划/记录/统计 + 自托管/可导出**已经能覆盖大多数个人需求；复杂度主要来自多用户、社交和商业化，不是训练本身。
3. 对单个用户真正有价值的闭环是：**今天练什么 → 记下来 → 每周只看一个改动 → 改动可追溯**。这正好适合文件型 agent。

## 1. 开源项目：可借鉴的是“结构”

| 项目 | 许可 | 核心机制 | 本技能借鉴 | 明确不借鉴 |
|---|---|---|---|---|
| **wger** | 代码 AGPL-3.0+；初始动作/食材数据 CC-BY-SA 3.0 | Django Web + REST API；routine 有 iteration、slot、superset；统计含 volume、set count、Brzycki e1RM | 动作元数据结构（primary/secondary/pattern/equipment）；容量与 e1RM 口径；只读 API 适配 | 不复制 AGPL 代码；不把其数据库整包搬进技能；不要求用户自建服务器 |
| **workout.cool** | MIT | Next.js + TypeScript + Prisma + PostgreSQL；计划编排、动作库（视频/肌群/CSV 导入）、进度追踪；Docker 自托管 | “模板 + 动作库 + CSV 导入”的产品路径；计划与记录的分离 | 不引入 Node/Postgres 依赖；不打包视频；不做多用户后台 |
| **FitTrackee** | AGPL-3.0-only | Flask 自托管；GPX/文件导入；地图与统计；文件即数据 | 文件导入/导出、离线优先、自托管可选 | 不做户外 GPS/地图；不复制代码 |
| **free-exercise-db** | Unlicense（公共领域） | 800+ 动作 JSON + 图片；可浏览前端 | 可选的动作元数据补充来源；保留来源标记 | 不把它当作医学/教学审核过的动作处方 |
| **Open Food Facts** | 数据库 ODbL；内容 DbCL；图片 CC-BY-SA | 包装食品条码/营养/配料，社区共建 | 可选条码查询；署名与 share-alike | 不批量抓取入库；不把 ODbL 数据与闭源数据混合后闭源分发 |
| **USDA FoodData Central** | CC0 1.0（公共领域） | 美国食物成分数据；Foundation/SR Legacy/FNDDS/Branded | 可选通用食物查询；建议署名 | 不做逐条搬运；中国食物仍以本地 `foods.json` 为主 |

关键事实（用于判断复杂度该花在哪）：

- wger 的 routine API 把“天/槽位/动作/迭代/渐进规则”拆开，说明**计划不是一张表，而是可版本化的结构**；本技能用 `plan.json + hash + proposal` 表达同一件事，但更轻。
- wger 的统计按 day/week/iteration/whole routine、按上下肢/肌群/动作拆分，说明**统计必须先统一口径**；本技能把口径写死在 `count_volume()`，避免每个 agent 各算一套。
- workout.cool 用 PostgreSQL 和 Prisma 解决多用户与并发；个人场景不需要，**JSONL + 投影**足够，且更容易导出和审计。
- FitTrackee 的“文件导入 + 自托管”证明**数据可带走**是产品价值，不是附属功能。

## 2. 商业产品：可借鉴的是“闭环”

| 产品 | 公开机制 | 本技能借鉴 | 明确不借鉴 |
|---|---|---|---|
| **Fitbod** | Exercise Selector + Capability Recommender；按肌群恢复度 0–100% 选动作；动态 1RM；换动作/器械反馈；800+ 动作 | “器械约束 + 目标 + 历史”共同决定今天练什么；动作可替换；首练保守 | 不做自动恢复百分比（无法从日志可靠推出）；不做 800 动作视频库；不假装有 400M 训练数据 |
| **RP Hypertrophy** | MEV/MAV/MRV 容量地标；4–6 周积累 + 减载；按泵感/酸痛/表现反馈调容量；RIR 逐周下降 | MEV/MAV/MRV 表；周复盘按肌群判 low/ok/high；减载提案 | 不自动每周加组；不把主观泵感当唯一信号；不复制其课程/表格 |
| **Juggernaut AI** | 0–100 readiness、每组 RPE、按 set/day/week/block 调整；力量/峰值专项 | RIR/RPE 记录；双渐进；按表现调整；周/阶段复盘 | 不采用自评 readiness 直接改计划；不做 powerlifting 峰值/试举顾问 |
| **Alpha Progression** | 估算 10RM；RIR 可选；按实际器械重量档位给下一组目标；周期化/减载 | 每动作可用 `progression_kg` 覆盖默认加重；按真实重量档位取整；RIR 可缺省 | 不做每组实时推荐；不复制其 795 动作库 |
| **MacroFactor** | 由“摄入 + 体重趋势”估能量消耗；每周 check-in 调整热量/宏量；adherence-neutral；不惩罚漏记 | 新增 `metrics expenditure`：透明能量平衡 + 区间 + 置信度；只在数据够时用于 targets | 不复刻其贝叶斯/专利级模型；不承诺“精准 TDEE”；不做 1.36M 食物库 |
| **Hevy / Strong** | 2-tap 记组、休息计时、RPE、历史 Prefill、CSV 导出；Hevy Trainer 为规则算法而非生成式 AI | 记组要快；上一组 Prefill；CSV/JSON 可带走；规则透明 | 不做社交/排行榜/徽章；不把“AI 生成”当卖点 |
| **Trainerize / TrueCoach** | 教练端编程、客户端执行、习惯打卡、每周 check-in、消息、支付；按客户规模扩展 | “教练给计划 → 用户执行 → 每周检查 → 只改一件事”；习惯与依从性优先 | 不做支付/客户 CRM/多教练后台；不把用户锁在云里 |

一个重要的交叉观察：据 2026-10 的公开对比，Juggernaut AI、RP Hypertrophy、Alpha Progression、MacroFactor Workouts **都没有公开声称用可穿戴 HRV/睡眠自动改训练计划**；Juggernaut 的 readiness 也主要来自用户自评。这个观察支持本技能现有的硬口径：**HRV、ACWR 不自动改计划**，只作为讨论信号。

## 3. 共识 → 本技能落地

| 成熟项目共识 | 本技能落点 | 状态 |
|---|---|---|
| 计划是结构，不是聊天记录 | `plan.json` + `plan_version` + `hash` | 已有 |
| 记录是事实，不能改历史 | `log.jsonl` append-only + 唯一键投影 | 已有 |
| 所有数字由确定性引擎算 | `scripts/coach.py`，模型不心算 | 已有 |
| 训练量按肌群/周统计 | `metrics volume` + MEV/MAV/MRV | 已有 |
| 渐进要尊重真实器械档位 | `progression_kg` + 0.5/2.5 kg 取整 | 1.5.0 修复 |
| 自适应热量要用“摄入 + 体重趋势” | `metrics expenditure`（透明能量平衡） | 1.5.0 新增 |
| 每周复盘只改一件事 | `metrics report` + 单条提案 | 已有 |
| 结构改动要审批与版本 | `proposal → approve → apply → bump` | 已有 |
| 数据必须可导出/可迁移 | bundle v2 + schema + `migrate.py` | 已有，1.5.0 补 schema |
| 设备数据先预览再入库 | `--preview` + 截图五步 | 已有 |
| 计划/记录/证据分开 | `plan.json` / `log.jsonl` / `evidence.jsonl` | 已有 |
| 动作库要标注肌群与模式 | `data/exercises.json` 64 动作 + 地标 | 已有 |

## 4. 明确不采纳（以及为什么）

| 不采纳 | 原因 |
|---|---|
| 自动肌群恢复百分比 | 需要训练强度、动作、个体恢复速度的完整模型；日志不足时会制造“精确的错觉”。保留轮转 + 容量 + 疼痛红绿灯。 |
| 每日 readiness 分数自动改计划 | 自评分数可受情绪/睡眠/工作影响；没有可复现的个体校准。保留为讨论信号，不自动落地。 |
| HRV / ACWR 自动调容量 | 证据与个体校准不足；商业产品也未公开这样做。 |
| AI 生成计划直接覆盖 | 计划需要审批、版本和回滚；生成式模型不适合做唯一决策者。 |
| 社交、排行榜、支付、客户 CRM | 不属于个人教练闭环；增加隐私面与维护成本。 |
| 800+ 动作视频库 | 体积、版权、审核成本高；动作名 + 要领 + 替代已够用。 |
| 云账号与默认同步 | 健康数据敏感；默认本地，服务档只提供 localhost 兼容层。 |

## 5. 许可与合规边界

| 来源 | 许可 | 本技能做法 |
|---|---|---|
| wger 代码 | AGPL-3.0+ | 只通过公开 REST API 读取动作元数据；不复制代码；不把 AGPL 代码并入 MIT 包 |
| wger 初始动作/食材数据 | CC-BY-SA 3.0 | 不整包复制；如引用单条，署名 + share-alike |
| workout.cool | MIT | 只参考产品结构；未复制代码/文案 |
| FitTrackee | AGPL-3.0-only | 只参考文件导入/自托管思路 |
| free-exercise-db | Unlicense | 可选；保留来源与“非医学审核”声明 |
| Open Food Facts | ODbL / DbCL / 图片 CC-BY-SA | 只做查询适配；公开使用需署名；衍生数据库需 share-alike |
| USDA FoodData Central | CC0 1.0 | 可用；建议署名 USDA FDC |
| 商业产品文档 | 各自版权/商标 | 只读公开文档做对标；不抓取、不复制、不逆向 |

`data/exercises.json` 与 `data/foods.json` 是**自建参考数据**：动作-肌群映射为项目自建；食物值为公开常见值整理，不保证与任何商业数据库逐条一致。详见 `LICENSE`。

## 6. 参考链接（按文中顺序）

- wger 功能：https://wger.de/bg/software/features
- wger 文档与许可：https://wger.readthedocs.io/en/2.5/
- wger routine API：https://wger.readthedocs.io/en/latest/api/routines.html
- workout.cool 仓库：https://github.com/Snouzy/workout-cool
- workout.cool 部署与许可分析：https://hysenlabs.com/projects/snouzy-workout-cool
- FitTrackee：https://pypi.org/project/fittrackee/1.2.1/
- free-exercise-db：https://github.com/yuhonas/free-exercise-db
- Open Food Facts 数据许可：https://world.openfoodfacts.org/data
- USDA FoodData Central：https://fdc.nal.usda.gov/
- Fitbod 算法：https://fitbod.me/blog/fitbod-algorithm/
- Fitbod 帮助中心：https://help.fitbod.me/hc/en-us/articles/360004429814-How-Fitbod-Creates-Your-Workout
- RP 容量地标：https://www.renaissanceperiodization.com/blogs/articles/training-volume-landmarks-muscle-growth
- RP 周期化：https://help.rpstrength.com/hc/en-us/articles/32433083158295-Biceps
- Juggernaut AI：https://www.juggernautai.app/
- Alpha Progression 对比：https://alphaprogression.com/en/blog/best-ai-strength-training-apps
- MacroFactor 算法：https://macrofactor.com/algorithm-accuracy/
- Hevy 对比（含 Trainer 规则算法）：https://www.hevyapp.com/compare/fitbod/
- Trainerize vs TrueCoach：https://www.trainerize.com/blog/trainerize-vs-truecoach-personal-trainers/
- TrueCoach 功能：https://truecoach.co/fitness-coach-app-for-trainers/
- 四款产品是否用 HRV/睡眠：https://www.sensai.fit/blog/juggernaut-ai-vs-rp-hypertrophy-vs-alpha-progression-2026

## 7. 下次复核怎么查

1. 只看官方产品文档/帮助中心/许可页；第三方对比只用于发现问题，不作为功能事实。
2. 任何“自动化决策”都要问三件事：输入是什么、失败时怎么拒绝、用户能否导出与回滚。
3. 任何外部数据都要记录：许可、署名要求、share-alike、是否允许批量缓存。
4. 对标结论落到 `references/13-skill-lifecycle.md` 的“设计输入”，不要只停在文档里。
