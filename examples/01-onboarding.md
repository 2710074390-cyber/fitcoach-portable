# 示例 1 · 首次建档 → 第一份计划

> 场景：新用户，男，25 岁，178 cm / 75 kg，商业健身房，每周 4 天，目标增肌。无红旗。

## 第 1 轮（目标与时间）

**教练**：先确认三件事：目标是增肌、减脂还是维持？有没有截止日？每周能练几天、每次多久？

**用户**：增肌，没有截止日，每周 4 天，每次 70 分钟。

落盘：

```bash
coach.py goals set --set phase=bulk --set primary=hypertrophy --set weekly_sessions=4
coach.py profile set --set days_per_week=4
```

## 第 2 轮（器械与伤病）

**教练**：器械是商业健身房（杠铃/哑铃/器械/绳索都有）还是家用？有没有当前或反复的伤病、疼痛？

**用户**：商业健身房都有。右肩以前疼过，但现在不疼。

落盘：

```bash
coach.py profile set --set equipment=barbell,dumbbell,machine,cable
coach.py profile set --set injuries=右肩既往疼痛 --set constraints="右肩不适时避免大幅过顶"
```

## 第 3 轮（身体数据与饮食）

**教练**：身高、体重、出生年、单位？有没有饮食限制/过敏？

**用户**：178 cm，75 kg，2001 年，kg。甲壳类过敏。

落盘：

```bash
coach.py profile set --set sex=m --set birth_year=2001 --set height_cm=178 --set weight_kg=75
coach.py profile set --set units=kg --set timezone=Asia/Shanghai
coach.py profile set --set onboarded=1
```

## 导入模板并微调

```bash
coach.py plan import --file assets/seed/plan-basic-gym.json --version 1.0
coach.py plan show
```

教练检查：4 天、每肌群每周组数、右肩动作（过顶推举换成器械侧平举/中立握）。

若需要改动作，不手改 `plan.json`：

```bash
coach.py proposal add --id pr-1 --change "右肩既往疼痛：杠铃过顶推举改为器械中立握推" \
  --evidence "用户自述 + 03-safety 疼痛红绿灯" --patch patch.json
coach.py proposal approve --id pr-1
coach.py proposal apply
```

## 第一次“今天练什么”

```bash
coach.py plan next
```

输出节选：

```text
下一练：全身 A（a）
注意：没有可用的上次训练，从第一天开始
- 杠铃深蹲 3×5  计划起始重量 60.0 kg；首练确认 RIR 2–3
- 杠铃平板卧推 3×5  计划起始重量 50.0 kg；首练确认 RIR 2–3
- 坐姿绳索划船 3×8–10  无历史，首练用能留 2–3 次储备的重量
```

> 首练不编重量；用计划起始重量 + RIR 2–3 校准。
