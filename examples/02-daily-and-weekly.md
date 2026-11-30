# 示例 2 · 日常记录 → 周复盘 → 只改一件事

> 场景：已建档，计划 `push/pull/legs`，本周第 3 周。用户今天做了推日，晚上发了一张晚餐照片。

## 1. 开工：一句话状态

```bash
coach.py metrics brief --json
```

输出节选：

```json
{
 "plan": {"version": "1.1", "hash": "9f2c1a7b3d4e", "phase": "bulk"},
 "state": {"week_no": 3, "phase": "bulk"},
 "training_7d": {"sessions": 2, "work_sets": 34, "effective_sets": 31, "rir_coverage": 0.91},
 "body_28d": {"latest": {"date": "2026-11-29", "kg": 75.4}, "delta7": 0.2},
 "nutrition_7d": {"days_logged": 5, "coverage": 0.71, "avg": {"kcal": 2870}},
 "data_gaps": ["近 7 天无恢复数据"]
}
```

教练只说一句：“第 3 周，计划 1.1；本周 2 练 34 组，RIR 覆盖 91%；体重 7 日 +0.2 kg；饮食记了 5/7 天；缺恢复数据。今天练还是吃？”

## 2. 记训练

用户：“卧推 100 做了 6 次三组，RIR 2；上斜哑铃 30 做了 10 次三组，RIR 1。”

```bash
coach.py log add set --set day_id=push --set ex_idx=0 --set set_idx=0 \
  --set weight_kg=100 --set reps=6 --set reps_done=6 --set rir=2
# ... set_idx=1、2 同理
coach.py log add set --set day_id=push --set ex_idx=1 --set set_idx=0 \
  --set weight_kg=30 --set reps=10 --set reps_done=10 --set rir=1
```

动作名有歧义时先问一次；不静默猜。

## 3. 记晚餐（照片）

教练逐项列：米饭 200 g（0.9）、鸡胸 150 g（0.9）、西兰花 100 g（0.9）、未知酱料 20 g（0.5）。

先预览：

```bash
coach.py log add meal --preview --set meal_type=dinner \
  --items '[{"name":"米饭","grams":200,"conf":0.9},{"name":"鸡胸肉","grams":150,"conf":0.9},{"name":"西兰花","grams":100,"conf":0.9},{"name":"未知酱料","grams":20,"conf":0.5}]'
```

教练把回显的“名称/克数/热量/蛋白/碳水/脂肪/置信度/flags”原样给用户核对。用户确认“酱料是橄榄油 10 g”。

改完再预览一次，确认后去掉 `--preview` 入库：

```bash
coach.py log add meal --set meal_type=dinner \
  --items '[{"name":"米饭","grams":200},{"name":"鸡胸肉","grams":150},{"name":"西兰花","grams":100},{"name":"橄榄油","grams":10}]'
```

> 同日同餐重发会覆盖；`kcal/p/c/f` 合计必须等于四项明细之和。

## 4. 周复盘

```bash
coach.py metrics report
```

输出节选：

```text
# 周复盘 · 2026-11-30

## 计划
- 版本 1.1（9f2c1a7b3d4e）· 阶段 bulk · 周 3

## 执行
- 训练 3 次 / 3 天；总组 41，有效组 38；RIR 覆盖率 91%

## 体重
- +0.22 kg/周（0.29%）· 判定 ok · 参考带 增肌 0.1–0.6 kg/周

## 饮食
- 记录 6/7 天（覆盖 86%）
- 有记录日均 2890 kcal / P158 C420 F72

## 容量明细
- 胸 直接 12.0（12–20）/ MRV 22 → ok
- 股四 直接 8.0（12–18）/ MRV 20 → low

## 下周只改一件
- 先给 股四 加 1–2 组/周，仍不超 MRV；其余不动。
```

## 5. 提案与批准

```bash
# patch.json：只改腿日深蹲 3→4 组
coach.py proposal add --id pr-3 --change "股四 8 组低于 MEV，深蹲 3→4 组" \
  --evidence "本周 volume：股四 direct 8.0，MEV 12" --patch patch.json
coach.py proposal approve --id pr-3
coach.py proposal apply
```

`apply` 后计划版本 `1.1 → 1.2`，写 `plan_change` 审计；未提到的天和动作原样保留。

> 周复盘只改一件；不要同时加热量、加组、换动作。
