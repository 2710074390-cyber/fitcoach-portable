# 14 · 质量门禁与验收

> 目标：不靠“看起来没问题”，而是靠**可重复的检查**证明它没问题；并且知道失败时应该拒绝，而不是猜。

## 1. 测试金字塔

| 层 | 手段 | 覆盖 | 在哪里 |
|---|---|---|---|
| L1 静态 | `python -m py_compile scripts/*.py` | 语法、导入、明显缩进错误 | `release.py` 门禁 |
| L2 契约 | `schema/*.json` 可解析；bundle/profile/plan 结构 | 字段名、类型、必填 | `selftest` + 编辑器 |
| L3 业务 | 通过 CLI 跑确定性函数：targets/trend/rate/volume/expenditure/update | 算法口径、拒绝语义 | `selftest` 24+ 项 |
| L4 端到端 | 临时目录完整闭环：init→log→report→proposal→export→import→doctor | 文件状态、投影、版本 | `selftest` |
| L5 打包/分发 | `release.py` 生成 zip + 禁止项 + SHA256；GitHub Release + `update.py check` | 隐私、体积、结构、可更新 | 发布前 |
| L6 人工 | 三场景走查（新手/换机/最坏情况） | 文案、可用性、平台差异 | 每次 minor+ |

## 2. 必须验证的 13 个场景

1. **空目录**：`init` 后 `metrics targets` 退出码 2，`missing` 明确列出缺什么。
2. **演示闭环**：`init --demo` → `plan next` → 记录一组 → `volume` 计入。
3. **建档**：`profile/goals set` 落盘；`onboarded` 写入日期。
4. **首练**：无历史时给“计划起始重量/保守试重”，不编数字。
5. **双渐进**：全部正式组达上限且 RIR≤5 才加；否则保持。
6. **餐次**：`--preview` 不写库；入库后 `kcal/p/c/f` 合计**逐项等于**明细之和。
7. **截图**：缺日期/单位/动作时停下来问；确认后才入库。
8. **周复盘**：七段固定输出；只给一个改动；体重不按单日值决策。
9. **提案**：未批准不能 apply；approved 合并按 day.id + 动作名；版本末位 +1；hash 更新。
10. **导出/导入**：新目录导入后 `validate` 通过，事件按 id 去重，计划版本保持。
11. **doctor**：演示数据全绿；缺文件/坏日志/token 权限过宽能报错或告警。
12. **发布包**：`release.py --verify` 通过；无 `fitcoach-data/`、token、私钥、`__pycache__`。
13. **远端更新**：mock release 的 `check` 识别新版本；`apply --dry-run` 校验 SHA256/解压/版本；坏校验和退出 2；真实 `apply` 后 `fitcoach-data/` 字节不变，`rollback` 回旧版本。

## 3. 数据不变量（违反即不可信）

| # | 不变量 | 检查 |
|---|---|---|
| I1 | `log.jsonl` append-only，不物理删改 | 代码只 append；纠错用同键新事件 |
| I2 | 同唯一键取最后一条 | `project()`；set `(session,day,ex_idx,set_idx)`、body/recovery `(date,source)`、meal `meal_id` |
| I3 | 计划 hash 覆盖固定 8 键 | 手改 payload 会让 `validate` 失败 |
| I4 | 餐次合计 = 明细之和 | `calc_meal_items()` 用行值求和；`validate` 复核 |
| I5 | 有效组 = 非热身 且 RIR≤5 | `count_volume()`；RIR 缺失单列 unverified |
| I6 | 训练数字与饮食数字来自同一数据源 | `metrics` 只读 `log.jsonl` |
| I7 | 单位统一 kg/秒/ISO 日期 | `profile.units`；lb/英里必须换算并写过程 |
| I8 | 导出的 bundle 可独立导入 | schema + import 去重 + validate |
| I9 | 发布包不含用户数据/秘密 | `release.py` 结构门禁 |
| I10 | 无网络也能完成基础教练 | `coach.py` 零第三方依赖；检索缺失时降级并声明 |
| I11 | 自动更新永不碰用户数据 | `update.py` 复制/备份均排除 `fitcoach-data/`；更新后 `VERSION` 变、数据目录 hash 不变 |

## 4. 拒绝语义（必须测试）

- 数据不足：退出码 **2**，输出 `{"ok": false, "error": ..., "missing": [...]}`。
- 数据非法：退出码 **1**，`validate/doctor` 列出具体事件 id/字段。
- 不允许“用经验值补一个看起来合理的数字”。
- 不允许“默认假设单位/日期/动作名”。
- 不允许“只看摘要就当作已读全文”。

## 5. 兼容矩阵

| 维度 | 目标 | 备注 |
|---|---|---|
| Python | 3.9 – 3.13 | 只用标准库；不引入 `jsonschema` 运行时依赖 |
| 宿主 | 豆包工作台 / Claude Code / Codex / claude.ai | 两种 zip：folder / flat |
| 设备 | iPhone/Apple Watch；安卓手机/手表 | 截图流程分 07/09 |
| 数据规模 | 1 人、5 年、每日 20 事件 | JSONL 顺序读；`metrics` 窗口过滤 |
| 包体积 | <10 MB | 当前约 1.2 MB（含 APK） |
| 启动 | 单命令 <1 s（不含 LLM） | 纯本地 JSON 读写 |

## 6. 发布门禁（G0–G5）

| Gate | 检查 | 失败动作 |
|---|---|---|
| G0 源 | frontmatter、目录名、必需文件 | 阻断打包 |
| G1 测试 | `py_compile` + `selftest` 全绿 | 阻断打包 |
| G2 数据 | 无用户数据/token/私钥/缓存；schema 可解析 | 阻断打包 |
| G3 打包 | 两种 zip；SHA256；manifest；<10 MB | 阻断发布 |
| G4 分发 | 收包人按 QUICKSTART 独立安装并 `doctor`；Release 的 `update.py check` 与 `apply --dry-run` 通过 | 回滚/补文档 |
| G5 复盘 | 记录版本、变更、已知问题、回滚点 | 不进下一个 minor |

## 7. 手工验收脚本（每次 minor+ 至少走一遍）

### A. 纯新手（10 分钟）

1. 解压/安装 → 新开对话 → “按基础教练模式给我建档”。
2. 只回答 3 轮问题 → 得到一份 2–4 天计划。
3. 发一张饮食照片 → 先收到预览 → 确认后入库。
4. 发一张手表截图 → 先收到字段核对 → 确认后入库。
5. 问“今天练什么” → 得到具体重量/组次/观察点。

### B. 换机（15 分钟）

1. 旧机 `export` → 新机 `init` → `import` → `validate` → `doctor`。
2. `metrics brief` 的计划版本、事件数、最近训练与旧机一致。
3. 新机 `plan next` 轮转正确。

### C. 最坏情况（10 分钟）

1. 手改 `plan.json` 的 sets → `validate` 报 hash 不匹配。
2. 删掉 `log.jsonl` 一行中间事件 → `validate` 报非法/缺字段。
3. 餐次明细相加与合计不符 → `validate` 报“合计 ≠ 明细之和”。
4. 用量单位 lb 的截图 → 教练先问单位，不静默换算。

## 8. 已知取舍

- 不做浏览器端可视化：面板/HTML 只做可选记录，统计以 CLI/聊天为准。
- 不做自动云同步：服务档只提供 localhost 兼容层，公网需用户自己加隧道与鉴权。
- 不做医疗诊断：红旗与特殊人群只做转诊，不开处方。
- 不做“AI 生成计划直接生效”：生成只能进提案，必须用户批准。
