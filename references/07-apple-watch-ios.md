# 07 · iPhone / Apple Watch 截图记录

目标：**让 iOS 用户只做两件事——训练、截图；解析、核对、入库由教练完成。**

适用：iPhone + Apple Watch（Series 4 及以上；睡眠阶段需要 Series 6/SE 2 及以上并开启“睡眠”）。所有数据都在 iPhone 的“健康”App 里，不需要账号、不需要导出 XML。

## 1. 一次性设置（只做一次，2 分钟）

让用户确认，不要替他改设置：

1. 健康 App → 右上角头像 → “健康记录” → 单位：体重 **kg**、身高 **cm**、距离 **km**。
2. 健康 App → “浏览” → “活动” → 打开“健身记录”的“在 iPhone 上显示”。
3. Apple Watch → 设置 → 睡眠 → 开启“使用 Apple Watch 跟踪睡眠”（没有此选项就说明该机型/系统不支持阶段数据）。
4. 健康 App → “浏览” → “心脏” → “心率” → 确认能看到“静息心率”。
5. 若用体脂秤：确认秤的数据已同步到健康 App 的“体重/体脂率”，否则每次手动报数。

设置完把 `profile` 落盘：

```bash
coach.py profile set --set units=kg --set timezone=Asia/Shanghai \
  --set watch_model="Apple Watch Series 9" --set sleep_tracking=1
```

## 2. 截什么图（每次 1–6 张，按需）

| # | 页面 | 要读的字段 | 入库去向 |
|---|---|---|---|
| 1 | 健身记录摘要（活动环） | 移动 kcal、锻炼分钟、站立小时、当日步数 | `recovery`（`source=apple_watch`） |
| 2 | 体能训练列表 / 单次训练详情 | 训练类型、日期与开始时间、时长、活动 kcal、总 kcal、平均心率、最大心率 | `session`（`source=apple_watch`） |
| 3 | 心率 | 静息心率、步行平均心率、当日范围（可选） | `recovery`（`resting_hr`） |
| 4 | 睡眠 | 睡眠时长、入睡/醒来时间、深睡/核心/REM、腕温（可选） | `recovery`（`sleep_h/deep_h/rem_h/sleep_start/sleep_end/wrist_temp_c`） |
| 5 | 体重 / 体脂率 | 体重、体脂率、测量时间 | `body`（`source=apple_health`） |
| 6 | 器械屏幕 / 手写训练本 | 动作、重量、次数、组数、RIR | `set`（见 §5） |

**不要**要求用户截“全部健康数据”长图；字段越多越容易读错，一次只截一个页面。

## 3. 标准解析流程（严格的 5 步）

1. **先归类**：这张图是活动环、训练、睡眠、体重还是器械屏幕？一张图只做一类事。
2. **读字段并标置信度**：`0.9` 清晰可读；`0.7` 有遮挡/反光；`<0.5` 看不清就重截，不猜。
3. **所有写入先 `--preview`**，把“字段 → 数值”原样给用户核对；确认后再去掉 `--preview` 入库。
4. **缺关键字段就停下来问一个**：哪一天、哪次训练、单位是 kg 还是 lb、是否含热身。
5. 入库后一句复述：“已记 11-26 力量训练 68 分钟、活动 320 kcal、平均心率 128”。

> 截图里的日期可能只显示“今天/昨天”。遇到相对日期，先用日期计算工具换成具体日期，再让用户确认，不要心算。

## 4. 命令模板

### 4.1 训练摘要（Apple Watch 的“力量训练/体能训练”）

```bash
coach.py log add session --preview \
  --set date=2026-11-26 --set day_id=full_a \
  --set source=apple_watch --set workout_type=力量训练 \
  --set duration_min=68 --set active_kcal=320 --set avg_hr=128 --set max_hr=165 \
  --set source_detail="Apple Watch Series 9"
```

- `day_id` 必须对应当前计划的某一天；对不上就问“这次算 A 日还是 B 日”，不要新建 day。
- 如果用户只做了有氧、没有按计划练：`day_id` 留空、`source=apple_watch`、`workout_type=坡度快走`，照样记 session，但**不冒充计划完成**。
- 没有动作/重量时，session 只代表“训练发生”，容量审计仍按 `set` 计算。

### 4.2 恢复与日常活动

```bash
coach.py log add recovery --preview \
  --set date=2026-11-26 --set source=apple_watch \
  --set sleep_h=7.2 --set sleep_start=23:40 --set sleep_end=06:55 \
  --set resting_hr=55 --set hrv_ms=42 --set steps=8200 \
  --set active_kcal=310 --set exercise_min=35 --set stand_h=11
```

- 睡眠阶段有就填 `deep_h/rem_h`；没有就只填总时长，不编阶段。
- `stress` 不用 Apple 的“心理状态”冒充；没有就是没有。
- 同一天多次截图：同 `(date, source)` 后写覆盖前写，最后一次要包含全部字段。

### 4.3 体重 / 体脂

```bash
coach.py log add body --preview \
  --set date=2026-11-26 --set source=apple_health \
  --set weight_kg=70.2 --set bodyfat_pct=18.4 \
  --set measured_condition=晨起空腹
```

- 体重每天同一条件（晨起、排空、同一秤）；条件不同要在 `measured_condition` 写明。
- 体脂率只作趋势参考，单日波动不作为决策依据（见 `01-methodology.md`）。

## 5. 力量训练的动作与组次

Apple Watch 原生“力量训练”只记录时长、心率和热量，**不记录动作、重量、次数**。所以：

- 用户口述/打字：“卧推 60 kg 8 次 3 组 RIR 2” → 拆成 `set` 事件（见 SKILL.md §2）。
- 用户只发器械屏幕照片 → 按 §3 预览核对后写 `set`。
- 只说“练了腿”而没有任何重量/次数 → 只能记 session，不要编 set，也不要把容量算满。

## 6. 单位、日期与设备差异

| 情况 | 处理 |
|---|---|
| 截图单位是 lb | 请用户把健康 App 改成 kg；改不了就用计算工具换算（1 lb = 0.45359237 kg），并在回复里写出换算过程，禁止心算 |
| 截图是英里 | 同上，1 mi = 1.609344 km |
| 截图只显示“昨天” | 用日期工具换算成具体日期，再让用户确认 |
| 用户在国外/时区不同 | 以 `profile.timezone` 为准；跨时区训练按本地日期归档，并在 note 写原时区 |
| Apple Watch 未佩戴 | 睡眠/心率会缺失，明确说“这次没有数据”，不要用前一天的值顶替 |
| 活动热量与总热量 | `active_kcal` 是活动热量，`total_kcal` 是总消耗；不要混用 |

## 7. 热量与饮食的口径

- Apple 的“活动热量”是模型估算，误差可达 ±20%；**不作为加餐依据**，最多在长期趋势里参考。
- 每日摄入目标仍以 `metrics targets` 为准；训练日不自动加 300 kcal，除非用户目标是增肌且连续两周体重不涨（走提案）。
- 用户发饮食照片时按 SKILL.md §4C 走，和 Apple Watch 数据互不替代。

## 8. 隐私

- 截图前让用户裁掉姓名、头像、通知、设备序列号、二维码。
- 不把完整健康截图贴到公开文档、群聊或第三方平台。
- `media_ref` 只写本地文件名或“用户上传”，不要写云端公开链接。

## 9. 读图失败时

| 现象 | 动作 |
|---|---|
| 数字模糊/过小 | 请用户放大重截该页面，或直接口述数值 |
| 图表没有数值 | 只读有数字的部分；趋势图不给具体数就不入库 |
| 页面是英文/其他语言 | 按字段位置读，单位按 §6 处理；不确定就问 |
| 一张图里有多天数据 | 拆成多条，逐日确认，不要取平均值入库 |

## 10. 验收口径

一次合格的 Apple Watch 记录必须满足：

- [ ] `source=apple_watch` 或 `apple_health`，不是 `manual`。
- [ ] 日期是具体 ISO 日期，不是“昨天”。
- [ ] 数值经过 `--preview` 用户确认。
- [ ] 缺失字段留空，没有编造。
- [ ] 训练 session 与计划 `day_id` 的关系说清楚（完成/部分完成/额外有氧）。
