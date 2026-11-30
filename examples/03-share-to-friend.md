# 示例 3 · 打包分享给朋友 → 对方第一次跑通

> 场景：你维护好了 1.5.0，要发给一位用 Claude Code 的朋友。对方有 Python 3.11。

## 1. 你：发布前打包

```bash
cd fitcoach-portable
python3 scripts/release.py
```

输出节选：

```json
{
 "ok": true,
 "version": "1.5.0",
 "file_count": 60,
 "packages": [
  {"file": "dist/fitcoach-portable-1.5.0.zip", "layout": "folder", "sha256": "…"},
  {"file": "dist/fitcoach-portable-1.5.0-flat.zip", "layout": "flat", "sha256": "…"}
 ]
}
```

## 2. 你：校验并确认无隐私数据

```bash
python3 scripts/release.py --verify dist/fitcoach-portable-1.5.0.zip
unzip -l dist/fitcoach-portable-1.5.0.zip | head -30
```

必须看到：

```json
{"ok": true, "forbidden": [], "has_skill": true}
```

并确认列表里**没有** `fitcoach-data/`、`token.txt`、`exports/`、`panel-key.p12`。

## 3. 你：发什么、说什么

发三个文件：

- `fitcoach-portable-1.5.0.zip`
- `SHA256SUMS`
- （可选）`QUICKSTART.md`

附言：

```text
这是「可移植健身教练」1.5.0，不含任何人的健康数据。
解压后按 QUICKSTART.md 装；先跑 doctor，再 init，然后说“按基础教练模式给我建档”。
校验和见 SHA256SUMS。
```

## 4. 对方：核对 + 安装

```bash
shasum -a 256 fitcoach-portable-1.5.0.zip
# 与 SHA256SUMS 比对

unzip fitcoach-portable-1.5.0.zip
mkdir -p ~/.claude/skills
cp -R fitcoach-portable ~/.claude/skills/
```

## 5. 对方：体检 + 初始化

```bash
cd ~/.claude/skills/fitcoach-portable
python3 scripts/coach.py doctor
python3 scripts/coach.py init
```

`doctor` 输出节选：

```text
技能版本 1.5.0 · Python 3.11.x
数据目录 /Users/xxx/.claude/skills/fitcoach-portable/fitcoach-data
事件 0 条 · 最近 - · 日志 0.0 KB · 计划 0.1（0 天/0 动作）
[提示] 未生成 sources.json；多来源检索用包内默认，可跑 sources.py init
[警告] 还没完成建档（onboarded_on 为空）；先按 08 题组建档
[警告] 还没有导出备份；先跑 coach.py export --out backup.json
结论：可用
```

> `doctor` 的“警告”不等于不能用；先建档、再备份。

## 6. 对方：建档 + 计划 + 第一天

```bash
coach.py profile set --set sex=f --set birth_year=1998 --set height_cm=165 --set weight_kg=62
coach.py profile set --set equipment=dumbbell,band --set days_per_week=3
coach.py goals set --set phase=cut --set primary=fat_loss --set weekly_sessions=3
coach.py profile set --set onboarded=1
coach.py plan import --file assets/seed/plan-basic-home.json --version 1.0
coach.py plan next
```

## 7. 对方：第一次周复盘 + 备份

```bash
coach.py metrics report
coach.py export --out backup-2026-11-30.json
coach.py doctor
```

## 8. 你：如果对方要更新到 1.6.0

对方先导出，再替换目录，再导入：

```bash
coach.py export --out before-upgrade.json
# 替换技能目录，保留 fitcoach-data/
coach.py init
coach.py import --file before-upgrade.json
coach.py validate
coach.py doctor
```

> 永远不要直接覆盖 `fitcoach-data/`；升级顺序固定为 export → 替换 → import → validate。
