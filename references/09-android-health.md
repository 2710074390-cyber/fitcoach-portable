# 09 · 安卓手机 / 安卓手表截图记录

目标：安卓用户不需要导出、不需要账号授权，只发健康 App 截图，教练解析后入库。与 iOS 版共用同一套 `log`/`metrics` 口径，只是 App 名称和字段位置不同。

## 1. 常见 App 对照

| 品牌 / 生态 | 健康 App | 体脂秤去向 | 备注 |
|---|---|---|---|
| 华为 / 荣耀 | 华为运动健康（HUAWEI Health）/ 荣耀运动健康 | 华为体脂秤 → 运动健康 | 首页有活动环、“活动热量”“锻炼时长”“站立次数” |
| 小米 / Redmi | 小米运动健康（Mi Fitness）/ Zepp Life | 小米体脂秤 → 小米运动健康 | 首页有步数、卡路里、活动时长 |
| OPPO / 一加 | OPPO 健康（OHealth） | 欧姆龙/沃莱等 → 各自 App 或健康 Connect | 首页有每日活动、睡眠、心率 |
| vivo / iQOO | vivo 健康 | vivo 体脂秤 → vivo 健康 | 页面结构接近 OPPO |
| 三星 | Samsung Health | 三星体脂秤 / BIA → Samsung Health | 有 Activity、Sleep、Heart rate、Body composition |
| 原生 / Pixel | Fitbit（原 Google Fit） | 支持 Health Connect 的秤 | Google Fit 旧版逐步退场，优先 Fitbit |
| 佳明 / 高驰 / Zepp | Garmin Connect / COROS / Zepp | 各自 App | 训练数据最全，但字段名不同 |

> Android 的 **Health Connect** 只是数据中转站，不是给人看的仪表盘；不要指望截 Health Connect 的图，按上面各品牌 App 截图。

## 2. 一次性设置（2 分钟）

1. App 内单位设为 **kg / cm / km**（设置 → 单位）。
2. 手表与手机先同步一次：打开健康 App，下拉刷新，确认当天数据已出现。
3. 睡眠监测：华为/小米/OPPO/三星都需在手表或 App 里开启“睡眠监测/连续心率”。
4. 体脂秤：确认称重后 App 里有体重、体脂率，再截图。
5. 记录到档案：

```bash
coach.py profile set --set units=kg --set timezone=Asia/Shanghai \
  --set watch_model="华为 Watch GT 4" --set health_app="华为运动健康"
```

## 3. 截什么图（每次 1–5 张）

| # | 页面 | 要读的字段 | 入库去向 |
|---|---|---|---|
| 1 | 健康 App 首页 / 每日活动 | 步数、活动热量、锻炼/中高强度分钟、站立次数 | `recovery`（`source=android_watch`） |
| 2 | 运动记录列表 / 单次详情 | 运动类型、日期与开始时间、时长、活动 kcal、平均/最大心率、距离/配速 | `session`（`source=android_watch`） |
| 3 | 睡眠详情 | 总睡眠时长、入睡/醒来时间、深睡/浅睡/REM、睡眠评分 | `recovery`（`sleep_h/deep_h/rem_h/sleep_score`） |
| 4 | 心率 | 静息心率、平均心率、最高心率 | `recovery`（`resting_hr`） |
| 5 | 体重 / 体脂 | 体重、体脂率、肌肉量、水分、内脏脂肪 | `body`（`source=android_health`） |
| 6 | 器械屏幕 / 训练本 | 动作、重量、次数、组数、RIR | `set`（见 §6） |

各品牌首页叫法不同：华为“活动热量/总热量”，小米“卡路里”，OPPO“消耗”，三星“活动热量/总消耗”。**先问清是“活动”还是“总”，不要混用。**

## 4. 解析流程（与 iOS 相同的 5 步）

1. **归类**：活动 / 运动详情 / 睡眠 / 心率 / 体重 / 器械屏幕，一张图只做一类。
2. **读字段并标置信度**：0.9 清晰；0.7 有遮挡；<0.5 重截或让用户口述。
3. **所有写入先 `--preview`**，把“字段 → 数值”给用户核对。
4. **缺关键字段就停下来问 1–2 个**：哪一天、哪次运动、活动还是总热量、单位。
5. 确认后去掉 `--preview` 入库，并用一句话复述。

> 安卓截图常见“今天/昨天”与“11月26日”混用；相对日期先用日期工具换算，再让用户确认，不要心算。

## 5. 命令模板

### 5.1 运动摘要（含力量训练/跑步/骑行）

```bash
coach.py log add session --preview \
  --set date=2026-11-27 --set day_id=full_a \
  --set source=android_watch --set workout_type=力量训练 \
  --set duration_min=62 --set active_kcal=280 --set avg_hr=126 --set max_hr=158 \
  --set source_detail="华为运动健康 / Watch GT 4"
```

- `day_id` 必须对应计划中的某一天；对不上就问“算 A 日还是 B 日”，不要新建 day。
- 只做有氧、没按计划练：`day_id` 留空，`workout_type=跑步/坡度走/单车`，照样记 session，但不冒充计划完成。
- 没有动作/重量时，session 只代表“训练发生”；容量仍按 `set` 计算。

### 5.2 每日活动与恢复

```bash
coach.py log add recovery --preview \
  --set date=2026-11-27 --set source=android_watch \
  --set sleep_h=7.0 --set sleep_start=23:50 --set sleep_end=06:50 \
  --set deep_h=1.6 --set rem_h=1.5 --set sleep_score=82 \
  --set resting_hr=56 --set steps=8500 --set active_kcal=290 \
  --set exercise_min=32 --set stand_count=9
```

- 华为“站立次数”填 `stand_count`，不要硬塞进 `stand_h`（小时）。
- 小米/三星的“中高强度分钟”可填 `exercise_min`，并在 note 说明是 MVPA。
- 同一天多次截图：同 `(date, source)` 后写覆盖前写，最后一次要包含全部字段。

### 5.3 体重 / 体脂

```bash
coach.py log add body --preview \
  --set date=2026-11-27 --set source=android_health \
  --set weight_kg=70.1 --set bodyfat_pct=18.2 --set muscle_kg=31.5 \
  --set measured_condition=晨起空腹
```

- 体脂秤的“肌肉量/水分/内脏脂肪”有就填，没有就留空。
- 不同秤/不同时间的数据不要混着算趋势；以同一秤、同一条件为准。

## 6. 力量训练的动作与组次

安卓手表的“力量训练/自由训练”同样**不记录动作、重量、次数**。处理方式：

- 用户口述：“卧推 60 kg 8 次 3 组 RIR 2” → 拆成 `set` 事件。
- 用户发器械屏幕/训练本照片 → 预览核对后写 `set`。
- 只说“练了腿”而没有任何重量/次数 → 只记 session，不编 set，不把容量算满。

## 7. 单位、日期与同步

| 情况 | 处理 |
|---|---|
| 截图是 lb / 英里 | 请用户改成 kg/km；改不了就用计算工具换算（1 lb = 0.45359237 kg，1 mi = 1.609344 km），写出过程，禁止心算 |
| 只显示“昨天” | 用日期工具换算成具体日期，再让用户确认 |
| 数据没同步 | 让用户打开 App 下拉刷新、手表靠近手机；同步前不读取旧值 |
| 时区不同 | 以 `profile.timezone` 为准，按本地日期归档，note 写原时区 |
| 手表未佩戴 | 睡眠/心率缺失，明确说“这次没有数据”，不要拿前一天顶替 |
| “活动热量” vs “总热量” | 分别填 `active_kcal` / `total_kcal`，不要混用 |
| 睡眠评分 | 填 `sleep_score`，只作参考；不用评分替代睡眠时长 |

## 8. 隐私

- 截图前裁掉手机号、头像、通知、二维码、设备序列号。
- 不把完整健康截图贴到公开文档、群聊或第三方平台。
- `media_ref` 只写本地文件名或“用户上传”，不要写云端公开链接。

## 9. 读图失败时

| 现象 | 动作 |
|---|---|
| 数字太小/模糊 | 让用户放大重截该页面，或直接口述 |
| 只有图表没有数值 | 只读有数字的部分；趋势图不给具体数就不入库 |
| 长截图包含多天 | 拆成多条逐日确认，不要取平均入库 |
| 英文/繁体界面 | 按字段位置读，单位按 §7 处理；不确定就问 |
| 广告/推荐卡片遮挡 | 让用户上滑或点进详情页再截 |

## 10. 验收口径

- [ ] `source=android_watch` 或 `android_health`，不是 `manual`。
- [ ] 日期是具体 ISO 日期，不是“昨天”。
- [ ] 数值经过 `--preview` 用户确认。
- [ ] 缺失字段留空，没有编造。
- [ ] 训练 session 与计划 `day_id` 的关系说清楚（完成/部分完成/额外有氧）。
