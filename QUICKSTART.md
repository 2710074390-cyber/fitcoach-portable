# QUICKSTART · 5 分钟装好，10 分钟开练

> 这是给人看的，不是给 agent 看的。装好后新开对话，说“按基础教练模式给我建档”即可。
> 数据默认存本地 `fitcoach-data/`，不连云端账号。

## 0. 先确认你属于哪条路径

| 你的情况 | 走哪条 |
|---|---|
| 只想记录、问“今天练什么/吃多少” | A 基础路径（本文） |
| iPhone + Apple Watch | A + 截图时看 `references/07-apple-watch-ios.md` |
| 安卓手机/手表 | A + `references/09-android-health.md`；想装面板再看 `10` |
| 想改代码/发布新版 | 先读 `references/13`、`14`，再跑 `scripts/release.py` |

## 1. 安装（四种宿主，选一个）

### 豆包工作台（桌面端）

1. 解压 `fitcoach-portable-<版本>.zip`。
2. 打开“技能”页 → `+ 添加` → 上传技能 → 选择 `fitcoach-portable` 文件夹（根目录要有 `SKILL.md`）。
3. 新开对话，输入：`$fitcoach-portable 按基础教练模式给我建档`。
4. 若客户端只支持 zip：用 `-flat.zip`（`SKILL.md` 在根目录）。

### Claude Code

```bash
mkdir -p ~/.claude/skills
cp -R fitcoach-portable ~/.claude/skills/
# 项目级则放到 .claude/skills/
```

新开会话说“用 fitcoach-portable 给我建档”。也可 `/fitcoach-portable` 显式调用。

### Codex

```bash
mkdir -p ~/.codex/skills
cp -R fitcoach-portable ~/.codex/skills/
```

在项目 `AGENTS.md` 加一行：

```text
健身/饮食/体重/训练计划相关请求，先读 ~/.codex/skills/fitcoach-portable/SKILL.md
```

### claude.ai（网页版 Skills）

上传 `fitcoach-portable-<版本>-flat.zip`（根目录直接是 `SKILL.md`，不要多套一层文件夹）。对话中提到训练、饮食、体重、体脂即可触发。

## 2. 第一次运行：先体检，再初始化

```bash
cd <技能目录>
python3 scripts/coach.py doctor
python3 scripts/coach.py init
```

`doctor` 会检查 Python 版本、数据目录、计划 hash、token 权限、备份新鲜度。看到“可用”再往下。

想先试跑（不写真实档案）：

```bash
python3 scripts/coach.py init --demo --home /tmp/fitcoach-demo
python3 scripts/coach.py --home /tmp/fitcoach-demo metrics brief --json
```

## 3. 10 分钟建档（只问 3 轮）

对 agent 说“开始建档”，它会按 `references/08-intake-questions.md` 分 2–3 批问。你只需要准备：

1. 目标与期限：增肌/减脂/维持/力量；有没有截止日。
2. 训练年龄 + 每周能练几天、每次多久。
3. 真实器械：商业健身房 / 家用哑铃 / 只有自重。
4. 伤病与疼痛史（当前或反复发作）。
5. 饮食限制/过敏（甲壳类、乳糖、宗教禁忌等）。
6. 身高、体重、出生年、单位（kg/lb）、时区。

agent 会落盘：

```bash
coach.py profile set --set sex=m --set birth_year=2001 --set height_cm=178 --set weight_kg=75
coach.py profile set --set equipment=barbell,dumbbell,machine,cable --set units=kg --set timezone=Asia/Shanghai
coach.py goals set --set phase=bulk --set primary=hypertrophy --set weekly_sessions=4
coach.py profile set --set onboarded=1
```

有红旗（胸痛、晕厥、未控制高血压、妊娠需医生许可等）→ 先就医，不排计划。

## 4. 导入一份起步计划（不要从空计划开始）

```bash
# 商业健身房
python3 scripts/coach.py plan import --file assets/seed/plan-basic-gym.json --version 1.0

# 家用哑铃/自重
python3 scripts/coach.py plan import --file assets/seed/plan-basic-home.json --version 1.0
```

然后按真实器械增删动作；结构改动走提案，不要手改 `plan.json`。

## 5. 每天怎么用

### 今天练什么

```bash
python3 scripts/coach.py plan next
```

输出每个动作的组数/次数/上次重量/建议重量。首练没有历史时会写“保守试重”，不会编数字。

### 记一次训练

口述即可：“卧推 100 做了 6 次三组，RIR 2”。agent 会拆成 set 事件：

```bash
coach.py log add set --set day_id=push --set ex_idx=0 --set set_idx=0 \
  --set weight_kg=100 --set reps=6 --set reps_done=6 --set rir=2
```

### 记体重/睡眠

```bash
coach.py log add body --set weight_kg=75.2 --set measured_condition=晨起空腹
coach.py log add recovery --set sleep_h=7 --set resting_hr=58 --set stress=3
```

### 记饮食（照片或文字）

1. agent 逐项列“食物名 + 克数 + 置信度”。
2. 先预览：

```bash
coach.py log add meal --preview --set meal_type=lunch \
  --items '[{"name":"米饭","grams":200},{"name":"鸡胸肉","grams":150}]'
```

3. 核对“名称/克数/热量/蛋白/碳水/脂肪”后，去掉 `--preview` 再跑一次。
4. 同日同餐重发会覆盖，不会留双份。

### 手表截图

先看平台：iPhone → `07`；安卓 → `09`。统一五步：归类 → 读字段标置信度 → `--preview` 核对 → 确认入库 → 一句复述。
力量训练截图**不含动作与组次**；活动热量不当作加餐依据。

## 6. 每周复盘（固定 10 分钟）

```bash
python3 scripts/coach.py metrics report
```

七段输出：计划、执行、体重、饮食、恢复、容量明细、下周只改一件。规则：

- 体重只看 7 日均值与 ≥14 天斜率。
- 增肌 +0.1–0.6 kg/周；减脂 -0.3 至 -1.0 kg/周；超出先调 100–150 kcal。
- 低于 MEV 的计划内肌群加 1–2 组/周，不超 MRV。
- 只选一个改动 → `proposal add` → 你批准 → `apply`。

## 7. 备份与换机（每月至少一次）

```bash
python3 scripts/coach.py export --out backup-$(date +%F).json
python3 scripts/coach.py doctor
```

换机：

```bash
python3 scripts/coach.py init
python3 scripts/coach.py import --file backup-2026-11-30.json
python3 scripts/coach.py validate
python3 scripts/coach.py metrics brief --json
```

备份文件含完整健康数据：只放私有位置，不要进公开仓库/群聊。

## 8. 更新到新版本

```bash
python3 scripts/update.py check          # 只检查，不下载
python3 scripts/update.py apply --dry-run  # 下载/校验/解压，但不覆盖
python3 scripts/update.py apply --home ./fitcoach-data --verify
```

- 只接受公开 GitHub Release，且必须有 `SHA256SUMS` 或 asset digest；没有就拒绝。
- 更新前自动备份到 `updates/backups/`，**不碰 `fitcoach-data/`**。
- 更新后 `py_compile` 失败、版本不一致或 `doctor` 失败会自动回滚。
- 想手动退回：

```bash
python3 scripts/update.py rollback --backup updates/backups/fitcoach-portable-1.6.0-<时间>.zip
```

## 9. 最小命令卡

| 要做的事 | 命令 |
|---|---|
| 体检 | `coach.py doctor` |
| 今天练什么 | `coach.py plan next` |
| 周复盘 | `coach.py metrics report` |
| 热量/宏量 | `coach.py metrics targets` |
| 自适应消耗 | `coach.py metrics expenditure --exp-days 28` |
| 用自适应消耗定目标 | `coach.py metrics targets --use-expenditure` |
| 容量审计 | `coach.py metrics volume --days 7` |
| 记一组 | `coach.py log add set --set ...` |
| 记一餐（预览） | `coach.py log add meal --preview --items '[...]'` |
| 提计划修改 | `coach.py proposal add --change "..." --patch patch.json` |
| 导出 | `coach.py export --out backup.json` |
| 自检 | `python3 scripts/selftest.py` |
| 发布 | `python3 scripts/release.py` |
| 检查更新 | `python3 scripts/update.py check` |

## 10. 常见问题

| 现象 | 先做什么 |
|---|---|
| `command not found: python3` | 装 Python 3.9+；Windows 用 `py -3` |
| 平台找不到技能 | 确认根目录有 `SKILL.md`；用 `-flat.zip`；目录名不要改 |
| 数据算不出来 | 正常：脚本会退出码 2 并告诉你缺什么；补齐再算 |
| 计划 hash 不匹配 | 手改过 `plan.json`；重新 `plan import` 或走提案 |
| 截图数字对不上 | 先 `--preview`，缺日期/单位就问，不要直接入库 |
| 手机端不能装技能 | 在桌面端/有文件权限的宿主安装；手机端只使用 |
| 想卸载 | 先 `export`，再删技能目录；数据目录另存 |
