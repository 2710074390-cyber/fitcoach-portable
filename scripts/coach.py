#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fitcoach-portable — 零依赖确定性健身教练引擎（Python 3.9+ 标准库）

设计约束（与 SKILL.md 的硬规则一一对应）：
1. 所有数字由本文件计算，模型不得心算。
2. 状态在文件里，不在上下文里：日志 append-only，纠错靠新事件覆盖投影。
3. 数据不足就退出码 2 并说明缺什么，不猜。
4. 计划修改只走提案 → 用户批准 → 版本 bump → 写入 plan.json。

用法：python3 scripts/coach.py <command> [options]
数据目录：--home 指定，或 $FITCOACH_HOME，默认 ./fitcoach-data
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import sys
import tempfile

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(SKILL_DIR, "data")
SEED_DIR = os.path.join(SKILL_DIR, "assets", "seed")

EXIT_REFUSE = 2
EXIT_INVALID = 1


# ---------------------------------------------------------------- 基础工具

def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def today_str():
    return dt.date.today().isoformat()


def parse_date(s):
    return dt.date.fromisoformat(str(s)[:10])


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=False)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def short_hash(obj):
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def uid(prefix, payload):
    return prefix + short_hash(payload)[:12]


def num(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def r1(v):
    return None if v is None else round(float(v), 1)


def kv_pairs(items):
    out = {}
    for it in items or []:
        if "=" not in it:
            raise SystemExit("--set 需要 key=value，收到: %s" % it)
        k, v = it.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def parse_bool(v):
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("1", "true", "yes", "y", "是")


# ---------------------------------------------------------------- 数据目录

DEFAULT_PROFILE = {
    "name": "",
    "sex": "m",
    "birth_year": None,
    "height_cm": None,
    "weight_kg": None,
    "lean_kg": None,
    "training_age_years": 0,
    "days_per_week": 4,
    "equipment": [],
    "injuries": [],
    "constraints": "",
    "units": "kg",
    "timezone": "Asia/Shanghai",
    "onboarded_on": None,
}

DEFAULT_GOALS = {
    "primary": "hypertrophy",
    "phase": "maintain",
    "target_weight_kg": None,
    "rate_pct_per_week": None,
    "kcal_target": None,
    "protein_g": None,
    "fat_g": None,
    "weekly_sessions": 4,
    "deadline": None,
    "notes": "",
    "updated_at": None,
}

DEFAULT_PLAN = {
    "plan_version": "0.1",
    "phase": "maintain",
    "phase_title": "未设定",
    "effective_from": None,
    "weight_semantics": {},
    "nutrition": {},
    "days": [],
    "notes": "",
}


def home_from(args):
    home = getattr(args, "home", None) or os.environ.get("FITCOACH_HOME") or os.path.join(os.getcwd(), "fitcoach-data")
    return os.path.abspath(home)


def ensure_home(home):
    os.makedirs(home, exist_ok=True)
    for name, default in (("profile.json", DEFAULT_PROFILE), ("goals.json", DEFAULT_GOALS), ("plan.json", DEFAULT_PLAN)):
        path = os.path.join(home, name)
        if not os.path.exists(path):
            seed = os.path.join(SEED_DIR, name)
            dump_json(path, load_json(seed, default))
    state_path = os.path.join(home, "state.json")
    if not os.path.exists(state_path):
        dump_json(state_path, {"week_no": 1, "phase": "maintain", "plan_version": "0.1",
                              "last_note": "", "last_review": None, "created_at": now_iso()})
    log_path = os.path.join(home, "log.jsonl")
    if not os.path.exists(log_path):
        open(log_path, "a", encoding="utf-8").close()
    os.makedirs(os.path.join(home, "exports"), exist_ok=True)
    for name in ("token.txt", "token_read.txt"):
        path = os.path.join(home, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(secrets.token_hex(16))
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    ignore = os.path.join(home, ".gitignore")
    if not os.path.exists(ignore):
        with open(ignore, "w", encoding="utf-8") as f:
            f.write("token*.txt\nexports/\n*.tmp\n")
    return home


def read_events(home):
    path = os.path.join(home, "log.jsonl")
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                raise SystemExit("log.jsonl 第 %d 行不是合法 JSON，先跑 validate" % i)
    return out


def append_event(home, etype, data, ts=None, dedupe=True):
    ts = ts or now_iso()
    eid = uid("evt-", {"ts": ts, "type": etype, "data": data})
    if dedupe:
        for e in read_events(home):
            if e.get("id") == eid:
                return e
    event = {"v": 1, "id": eid, "ts": ts, "type": etype, "data": data}
    with open(os.path.join(home, "log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    return event


# ---------------------------------------------------------------- 投影

def project(events):
    """append-only 事件的当前视图：同唯一键取最后一条。"""
    p = {"sets": {}, "sessions": {}, "meals": {}, "body": {}, "recovery": {}, "notes": [],
         "proposals": {}, "plan_changes": []}
    for e in events:
        t, d = e.get("type"), e.get("data") or {}
        if t == "set":
            p["sets"][(d.get("session_id"), d.get("day_id"), int(d.get("ex_idx", 0)), int(d.get("set_idx", 0)))] = d
        elif t == "session":
            p["sessions"][d.get("session_id")] = d
        elif t == "meal":
            p["meals"][d.get("meal_id")] = d
        elif t == "body":
            p["body"][(d.get("date"), d.get("source", "manual"))] = d
        elif t == "recovery":
            p["recovery"][(d.get("date"), d.get("source", "manual"))] = d
        elif t == "note":
            p["notes"].append(d)
        elif t == "proposal":
            p["proposals"][d.get("id")] = dict(d, status="pending", created_ts=e.get("ts"))
        elif t == "proposal_decision":
            pid = d.get("id")
            if pid in p["proposals"]:
                p["proposals"][pid]["status"] = d.get("decision")
                p["proposals"][pid]["decision_note"] = d.get("note")
                p["proposals"][pid]["decided_ts"] = e.get("ts")
        elif t == "plan_change":
            p["plan_changes"].append(d)
    return p


def body_series(p, key="weight_kg"):
    rows = [d for d in p["body"].values() if d.get(key) is not None]
    rows.sort(key=lambda x: x["date"])
    out = {}
    for d in rows:  # 同日多来源：优先晨起空腹，其次最后一条
        out[d["date"]] = float(d[key])
    return sorted((parse_date(k), v) for k, v in out.items())


def ema(points, alpha=0.2):
    if not points:
        return []
    out = [points[0][1]]
    for _, v in points[1:]:
        out.append(alpha * v + (1 - alpha) * out[-1])
    return out


def linreg(points):
    n = len(points)
    if n < 2:
        return None
    xs = [(d - points[0][0]).days for d, _ in points]
    ys = [v for _, v in points]
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    return {"slope_per_day": slope, "n": n, "span_days": xs[-1], "mean_y": my}


# ---------------------------------------------------------------- 动作与容量

def load_exdb():
    return load_json(os.path.join(DATA_DIR, "exercises.json"), {"exercises": [], "landmarks": {}, "muscles_cn": {}})


def resolve_exercise(name, exdb=None):
    exdb = exdb or load_exdb()
    if not name:
        return None
    nm = str(name).strip().lower()
    for e in exdb["exercises"]:
        names = [e.get("n", ""), e.get("en", "")] + list(e.get("aliases", []))
        if nm == str(e.get("n", "")).lower() or nm == str(e.get("en", "")).lower():
            return e
          # noqa
    for e in exdb["exercises"]:
        names = [e.get("n", ""), e.get("en", "")] + list(e.get("aliases", []))
        if any(nm == str(x).lower() for x in names if x):
            return e
    for e in exdb["exercises"]:
        names = [e.get("n", ""), e.get("en", "")] + list(e.get("aliases", []))
        if any(nm and str(x) and nm in str(x).lower() for x in names):
            return e
    # 关键词兜底：只做明确映射，不猜品牌名
    rules = [("卧推", "chest"), ("推胸", "chest"), ("俯卧撑", "chest"), ("飞鸟", "chest"), ("夹胸", "chest"),
             ("深蹲", "quads"), ("腿举", "quads"), ("腿屈伸", "quads"), ("箭步", "quads"),
             ("硬拉", "hamstrings"), ("腿弯举", "hamstrings"), ("臀", "glutes"),
             ("侧平举", "side_delts"), ("肩推", "front_delts"), ("推举", "front_delts"),
             ("面拉", "rear_delts"), ("反向飞鸟", "rear_delts"),
             ("划船", "back"), ("下拉", "back"), ("引体", "back"), ("划船机", "back"),
             ("弯举", "biceps"), ("下压", "triceps"), ("臂屈伸", "triceps"), ("卧推窄距", "triceps"),
             ("提踵", "calves"), ("卷腹", "abs"), ("平板", "abs"), ("转体", "abs"),
             ("走", "cardio"), ("跑", "cardio"), ("单车", "cardio"), ("椭圆", "cardio")]
    for kw, muscle in rules:
        if kw in str(name):
            return {"n": str(name), "en": "", "primary": [muscle], "secondary": [], "pattern": "", "synthetic": True}
    return None


def muscle_cn(m, exdb):
    return exdb.get("muscles_cn", {}).get(m, m)


def plan_exercise_lookup(plan):
    out = {}
    for day in plan.get("days", []):
        for i, ex in enumerate(day.get("exercises", [])):
            out[(day.get("id"), i)] = ex
    return out


def count_volume(p, plan, days=7, end=None):
    exdb = load_exdb()
    lookup = plan_exercise_lookup(plan)
    end = parse_date(end) if end else dt.date.today()
    start = end - dt.timedelta(days=days - 1)
    direct, indirect, unverified = {}, {}, {}
    unknown, patterns = [], {}
    sessions = sorted(p["sessions"].values(), key=lambda x: x.get("date", ""))
    for s in sessions:
        d = s.get("date")
        if not d or not (start.isoformat() <= d <= end.isoformat()):
            continue
        for key, st in p["sets"].items():
            if key[0] != s.get("session_id"):
                continue
            if st.get("done") is False:
                continue
            if (st.get("set_type") or "work") == "warm":
                continue
            plan_ex = lookup.get((st.get("day_id"), int(st.get("ex_idx", 0))))
            name = (plan_ex or {}).get("n") or st.get("exercise")
            ex = resolve_exercise(name, exdb)
            if not ex:
                if name:
                    unknown.append(str(name))
                continue
            reps = st.get("reps_done")
            if reps is None:
                reps = num(str(st.get("reps", "")).split("–")[0].split("-")[0].replace("每侧", ""))
            rir = st.get("rir")
            bucket = direct
            if rir is None:
                bucket = unverified
            elif float(rir) > 5:
                continue
            for m in ex.get("primary", []):
                bucket[m] = bucket.get(m, 0) + 1.0
                patterns[ex.get("pattern") or "unknown"] = patterns.get(ex.get("pattern") or "unknown", 0) + 1
            for m in ex.get("secondary", []):
                indirect[m] = indirect.get(m, 0) + 0.5
    landmarks = exdb.get("landmarks", {})
    rows = []
    for m, (mev, mav_lo, mav_hi, mrv) in landmarks.items():
        dv = direct.get(m, 0.0)
        iv = indirect.get(m, 0.0)
        uv = unverified.get(m, 0.0)
        status = "low" if dv < mev else ("high" if dv > mrv else "ok")
        rows.append({"muscle": m, "cn": muscle_cn(m, exdb), "direct": dv, "indirect": iv,
                     "unverified": uv, "mev": mev, "mav": [mav_lo, mav_hi], "mrv": mrv, "status": status})
    rows.sort(key=lambda r: (r["status"] != "low", r["direct"]))
    uniq_unknown = sorted(set(unknown))
    return {"window": [start.isoformat(), end.isoformat()], "rows": rows,
            "unknown_exercises": uniq_unknown, "coverage": {k: v for k, v in patterns.items()},
            "note": "direct 只计 set_type!=warm 且 rir<=5；rir 未记录的组单列 unverified，不计有效容量"}


# ---------------------------------------------------------------- 营养

def load_foods():
    d = load_json(os.path.join(DATA_DIR, "foods.json"), {"foods": []})
    return d.get("foods", []), d


def match_food(name, foods):
    if not name:
        return None
    nm = str(name).strip().lower()
    for f in foods:
        if nm == f["n"].lower() or nm in [str(a).lower() for a in f.get("a", [])]:
            return f
    for f in foods:
        if nm in f["n"].lower() or any(nm in str(a).lower() for a in f.get("a", [])):
            return f
    return None


def calc_meal_items(items):
    foods, meta = load_foods()
    rows = []
    for it in items:
        g = num(it.get("grams"))
        flags = []
        if g is None:
            flags.append("grams_missing")
            g = 0.0
        elif not (1 <= g <= 2000):
            flags.append("grams_out_of_range")
        f = match_food(it.get("name"), foods)
        def pick(key):
            v = num(it.get(key))
            if v is not None:
                return v
            if not f:
                return None
            return f.get(key, 0) * g / 100.0
        p, c, fat = pick("p"), pick("c"), pick("f")
        fib = pick("fib")
        kcal = num(it.get("kcal"))
        if kcal is None:
            if p is not None and c is not None and fat is not None:
                kcal = 4 * p + 4 * c + 9 * fat
            elif f:
                kcal = f.get("k", 0) * g / 100.0
            else:
                kcal = 0.0
                flags.append("unknown_food")
        if not (0 <= kcal <= 3000):
            flags.append("kcal_out_of_range")
        conf = num(it.get("conf")) or (0.85 if f else 0.5)
        if flags:
            conf = min(conf, 0.5)
        rows.append({"name": it.get("name"), "grams": g, "kcal": round(kcal), "p": r1(p), "c": r1(c),
                     "f": r1(fat), "fib": r1(fib), "confidence": round(conf, 2),
                     "matched": f["n"] if f else None, "flags": flags,
                     "note": it.get("note") or ("" if f else "不在本地食物库，需按标签/经验确认")})
    # 硬口径：合计必须等于明细逐项之和（用已四舍五入的行值求和，保证可审计）
    total = {
        "kcal": round(sum((x["kcal"] or 0) for x in rows), 1),
        "p": round(sum((x["p"] or 0) for x in rows), 1),
        "c": round(sum((x["c"] or 0) for x in rows), 1),
        "f": round(sum((x["f"] or 0) for x in rows), 1),
        "fib": round(sum((x["fib"] or 0) for x in rows), 1),
    }
    conf = round(min([x["confidence"] for x in rows], default=0), 2)
    return rows, total, conf, meta


def nutrition_summary(p, days=7, end=None):
    end = parse_date(end) if end else dt.date.today()
    start = end - dt.timedelta(days=days - 1)
    meals = [m for m in p["meals"].values() if m.get("date") and start.isoformat() <= m["date"] <= end.isoformat()]
    by_day = {}
    for m in meals:
        by_day.setdefault(m["date"], 0.0)
        by_day[m["date"]] += float(m.get("kcal") or 0)
    logged = len(by_day)
    totals = {k: round(sum(float(m.get(k) or 0) for m in meals), 1) for k in ("kcal", "protein_g", "carb_g", "fat_g", "fiber_g")}
    avg = {k: round(v / logged, 1) if logged else None for k, v in totals.items()}
    return {"window": [start.isoformat(), end.isoformat()], "days_logged": logged,
            "coverage": round(logged / days, 2), "avg": avg, "totals": totals}


# ---------------------------------------------------------------- 指标

def calc_targets(profile, goals, overrides=None):
    o = overrides or {}
    w = num(o.get("weight")) or num(profile.get("weight_kg"))
    h = num(o.get("height")) or num(profile.get("height_cm"))
    age = num(o.get("age"))
    if age is None and profile.get("birth_year"):
        age = dt.date.today().year - int(profile["birth_year"])
    sex = (o.get("sex") or profile.get("sex") or "m").lower()
    lean = num(o.get("lean")) or num(profile.get("lean_kg"))
    sessions = num(o.get("sessions")) or num(goals.get("weekly_sessions")) or 4
    neat_pct = 0.15
    tef_pct = 0.10
    per_session = num(o.get("kcal_per_session")) or 250
    missing = [k for k, v in (("weight_kg", w), ("height_cm", h), ("age", age)) if v is None]
    if missing:
        return {"refused": True, "missing": missing,
                "error": "无法计算 BMR/TDEE，缺: " + ", ".join(missing)}

    mifflin = 10 * w + 6.25 * h - 5 * age + (5 if sex.startswith("m") else -161)
    katch = 370 + 21.6 * lean if lean else None
    formula = (o.get("formula") or "auto").lower()
    if formula == "katch" and not katch:
        return {"refused": True, "missing": ["lean_kg"],
                "error": "选择 katch 公式但没有去脂体重，补 lean_kg 或改用 --formula mifflin"}
    if formula == "mifflin" or not katch:
        bmr, method = mifflin, "mifflin-st-jeor"
    else:
        bmr, method = katch, "katch-mcardle"
    neat = bmr * neat_pct
    training = per_session * sessions / 7.0
    tdee_formula = (bmr + neat + training) / (1 - tef_pct)
    tdee_override = num(o.get("tdee_override"))
    if tdee_override:
        tdee, tdee_source = tdee_override, "adaptive_expenditure"
    else:
        tdee, tdee_source = tdee_formula, "formula"
    goal = (o.get("goal") or goals.get("phase") or "maintain").lower()
    if goals.get("kcal_target") and not o.get("goal"):
        target = float(goals["kcal_target"])
        basis = "goals.kcal_target"
    else:
        delta = {"bulk": 300, "gain": 300, "cut": -400, "loss": -400, "recomp": -100, "maintain": 0}.get(goal, 0)
        target = tdee + delta
        basis = "component method %+d kcal" % delta
    protein_g = num(goals.get("protein_g")) or round(w * (2.0 if goal in ("cut", "loss") else 1.8))
    fat_g = num(goals.get("fat_g")) or round(w * 0.8)
    carbs_g = max(0, round((target - protein_g * 4 - fat_g * 9) / 4))
    warnings = []
    bmi = w / ((h / 100.0) ** 2)
    if bmi >= 30 and not lean:
        warnings.append("BMI %.1f ≥30：Mifflin 用总体重会高估 200–400 kcal；有去脂体重时改用 Katch" % bmi)
    if target < bmr:
        warnings.append("目标热量低于 BMR，不可执行；先抬高到 BMR 以上再谈缺口")
    return {"bmr": round(bmr), "bmr_mifflin": round(mifflin), "bmr_katch": round(katch) if katch else None,
            "method": method, "tdee_source": tdee_source,
            "neat": round(neat), "training": round(training), "tef": round(tdee - bmr - neat - training),
            "tdee_formula": round(tdee_formula), "tdee": round(tdee),
            "tdee_range": [round(tdee * 0.94), round(tdee * 1.06)],
            "target_kcal": round(target), "basis": basis,
            "expected_kg_per_week": round((target - tdee) * 7 / 7700.0, 2),
            "protein_g": protein_g, "fat_g": fat_g, "carbs_g": carbs_g,
            "bmi": round(bmi, 1), "warnings": warnings,
            "components": {"bmr": round(bmr), "neat": round(neat), "training": round(training),
                           "tef": round(tdee - bmr - neat - training)}}


def _first_numbers(text):
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(text or ""))]
    return nums


def nutrition_consistency(plan, goals, targets):
    nut = plan.get("nutrition") or {}
    plan_phase = plan.get("phase")
    goal_phase = goals.get("phase")
    out = {"plan_phase": plan_phase, "goal_phase": goal_phase,
           "plan_kcal": nut.get("kcal"), "plan_protein_g": nut.get("protein_g"),
           "computed_kcal": targets.get("target_kcal"), "computed_protein_g": targets.get("protein_g")}
    warnings = []
    if plan_phase and goal_phase and plan_phase != goal_phase:
        warnings.append("阶段不一致：goals.phase=%s，plan.phase=%s；先定以哪个为准" % (goal_phase, plan_phase))
    nums = _first_numbers(nut.get("kcal"))
    if nums:
        mid = sum(nums) / len(nums) if len(nums) >= 2 else nums[0]
        out["plan_kcal_mid"] = round(mid)
        delta = (mid - targets["target_kcal"]) / targets["target_kcal"] * 100
        out["kcal_delta_pct"] = round(delta, 1)
        out["plan_expected_kg_per_week"] = round((mid - targets["tdee"]) * 7 / 7700.0, 2)
        if abs(delta) >= 15:
            warnings.append("计划热量 %s（中位 %.0f）与测算 %d 相差 %+.0f%%；先对齐口径，再谈执行"
                            % (nut.get("kcal"), mid, targets["target_kcal"], delta))
    pnum = _first_numbers(nut.get("protein_g"))
    if pnum:
        pd = (pnum[0] - targets["protein_g"]) / targets["protein_g"] * 100
        out["protein_delta_pct"] = round(pd, 1)
        if abs(pd) >= 20:
            warnings.append("计划蛋白 %.0f g 与测算 %d g 相差 %+.0f%%" % (pnum[0], targets["protein_g"], pd))
    out["warnings"] = warnings
    if warnings:
        targets.setdefault("warnings", []).extend(warnings)
    return out


def weight_trend(p, days=28):
    pts = body_series(p, "weight_kg")
    if not pts:
        return {"refused": True, "error": "没有任何体重记录，先 log add body --set weight_kg=..."}
    cutoff = dt.date.today() - dt.timedelta(days=days - 1)
    pts = [x for x in pts if x[0] >= cutoff]
    if not pts:
        return {"refused": True, "error": "最近 %d 天没有体重记录" % days}
    smoothed = ema(pts)
    last = pts[-1]
    w7 = [v for d, v in pts if d >= dt.date.today() - dt.timedelta(days=6)]
    p7 = [v for d, v in pts if dt.date.today() - dt.timedelta(days=13) <= d <= dt.date.today() - dt.timedelta(days=7)]
    return {"n": len(pts), "latest": {"date": last[0].isoformat(), "kg": round(last[1], 1)},
            "ema": round(smoothed[-1], 2),
            "avg7": round(sum(w7) / len(w7), 2) if w7 else None,
            "avg7_prev": round(sum(p7) / len(p7), 2) if p7 else None,
            "delta7": round((sum(w7) / len(w7)) - (sum(p7) / len(p7)), 2) if w7 and p7 else None}


def rate_of_change(p, goals):
    pts = body_series(p, "weight_kg")
    pts = [x for x in pts if x[0] >= dt.date.today() - dt.timedelta(days=56)]
    if len(pts) < 6:
        return {"refused": True, "error": "体重数据不足：需要 ≥6 次记录，当前 %d 次" % len(pts), "missing": ["weight_logs"]}
    reg = linreg(pts)
    if not reg or reg["span_days"] < 14:
        return {"refused": True, "error": "时间跨度不足 14 天，水分与糖原噪声会主导结论（当前 %s 天）" % (reg["span_days"] if reg else 0)}
    kg_week = reg["slope_per_day"] * 7
    pct = kg_week / reg["mean_y"] * 100
    phase = (goals.get("phase") or "maintain").lower()
    if phase in ("bulk", "gain"):
        band, label = (0.1, 0.6), "增肌 0.1–0.6 kg/周"
    elif phase in ("cut", "loss"):
        band, label = (-1.0, -0.3), "减脂 -0.3 至 -1.0 kg/周"
    else:
        band, label = (-0.15, 0.15), "维持 ±0.15 kg/周"
    verdict = "ok" if band[0] <= kg_week <= band[1] else ("too_fast" if kg_week < band[0] else "too_slow_or_gaining")
    return {"kg_per_week": round(kg_week, 2), "pct_per_week": round(pct, 2), "n": reg["n"],
            "span_days": reg["span_days"], "mean_weight": round(reg["mean_y"], 1),
            "band": band, "band_label": label, "verdict": verdict,
            "note": "单点体重不作决策；这里用 ≥14 天线性斜率 + 7 日均值方向"}


def expenditure_estimate(p, days=28, end=None, min_weight_points=8, min_coverage=0.7):
    """自适应能量消耗：摄入均值 − 体重斜率 × 7700 kcal/kg（透明能量平衡，不冒充代谢测量）。

    这是可解释的近似，不是双标水/代谢车。只在数据够时给区间；数据不够就拒绝，
    低覆盖时输出但标 usable=false，禁止直接用于改热量。
    """
    end = parse_date(end) if end else dt.date.today()
    start = end - dt.timedelta(days=days - 1)
    pts = [x for x in body_series(p, "weight_kg") if start <= x[0] <= end]
    meals = [m for m in p["meals"].values()
             if m.get("date") and start.isoformat() <= m["date"] <= end.isoformat()]
    intake_by_day = {}
    for m in meals:
        d = m["date"]
        intake_by_day[d] = intake_by_day.get(d, 0.0) + float(m.get("kcal") or 0)
    meal_days = len(intake_by_day)
    coverage = meal_days / float(days)
    missing = []
    if len(pts) < min_weight_points:
        missing.append("weight_logs")
    if meal_days < max(10, int(days * min_coverage)):
        missing.append("meal_days")
    if missing:
        return {"refused": True, "missing": missing,
                "error": "自适应能量消耗需要 ≥%d 次体重与 ≥%d 天饮食记录（当前 %d 次 / %d 天）；"
                         "先补记录，或改用公式法" % (min_weight_points, max(10, int(days * min_coverage)), len(pts), meal_days),
                "weight_points": len(pts), "meal_days": meal_days, "coverage": round(coverage, 2)}
    reg = linreg(pts)
    if not reg or reg["span_days"] < 14:
        return {"refused": True, "missing": ["weight_span"],
                "error": "体重时间跨度不足 14 天，水分与糖原会主导估算", "weight_points": len(pts)}
    xs = [(d - pts[0][0]).days for d, _ in pts]
    ys = [v for _, v in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    slope = reg["slope_per_day"]
    resid = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys))
    se_slope = math.sqrt(resid / max(1, len(xs) - 2) / den) if den else 0.0
    slope_week = slope * 7
    intake_avg = sum(intake_by_day.values()) / meal_days
    surplus_per_day = slope * 7700.0
    estimated = intake_avg - surplus_per_day
    band = max(150, round(1.96 * se_slope * 7700.0))
    usable = coverage >= min_coverage
    confidence = "high" if (usable and coverage >= 0.85 and len(pts) >= 20 and band <= 250) else (
        "medium" if usable and coverage >= 0.75 else "low")
    warnings = []
    if coverage < 0.85:
        warnings.append("饮食覆盖 %.0f%%：漏记日会低估摄入，估算偏高；不要据此大幅加餐" % (coverage * 100))
    if len(pts) < 14:
        warnings.append("体重记录 %d 次偏少，区间会变宽" % len(pts))
    if abs(slope_week) < 0.05:
        warnings.append("体重几乎不动：能量平衡方向可信，但幅度分辨率有限")
    return {"method": "energy_balance", "window": [start.isoformat(), end.isoformat()],
            "weight_points": len(pts), "meal_days": meal_days, "coverage": round(coverage, 2),
            "intake_avg_kcal": round(intake_avg), "weight_slope_kg_per_week": round(slope_week, 2),
            "implied_daily_balance_kcal": round(-surplus_per_day),
            "estimated_tdee_kcal": round(estimated), "range": [round(estimated - band), round(estimated + band)],
            "confidence": confidence, "usable": usable, "warnings": warnings,
            "note": "摄入均值 − 体重斜率×7700；只作趋势参考，不是代谢车测量；至少 2 周同向数据再改热量"}


def e1rm(load, reps):
    l, r = num(load), num(reps)
    if l is None or r is None or l <= 0 or r <= 0:
        return {"refused": True, "error": "需要正数 load 与 reps"}
    estimate = l * (1 + r / 30.0)
    out = {"load_kg": l, "reps": r, "e1rm_epley": round(estimate, 1)}
    if r > 10:
        out["reliability"] = "low"
        out["warning"] = ">10 次测的是耐力不是最大力；只能当趋势参考，不要当 1RM 处方依据"
    else:
        out["reliability"] = "ok"
    return out


# ---------------------------------------------------------------- 计划

def normalize_plan(raw, version=None, source=""):
    days = raw.get("days") or []
    norm_days = []
    exdb = load_exdb()
    for day in days:
        if not isinstance(day, dict):
            continue
        exs = []
        for ex in day.get("exercises", []):
            name = ex.get("n") or ex.get("name") or ex.get("en") or ""
            resolved = resolve_exercise(name, exdb) or {}
            item = {
                "n": name,
                "en": ex.get("en", resolved.get("en", "")),
                "sets": ex.get("sets"),
                "reps": ex.get("reps"),
                "rest": ex.get("rest"),
                "tip": ex.get("tip", ""),
                "muscle": resolved.get("primary", []),
                "secondary": resolved.get("secondary", []),
                "pattern": resolved.get("pattern", ""),
                "equipment": resolved.get("equipment", ""),
            }
            for extra in ("start_weight_kg", "progression_kg", "tempo", "video", "notes"):
                if ex.get(extra) is not None:
                    item[extra] = ex[extra]
            exs.append(item)
        norm_days.append({"id": day.get("id") or ("day%d" % (len(norm_days) + 1)),
                          "name": day.get("name", ""), "sub": day.get("sub", ""),
                          "exercises": exs})
    payload = {
        "phase": raw.get("phase", "maintain"),
        "phase_title": raw.get("phase_title", ""),
        "weight_semantics": raw.get("weight_semantics", {}),
        "nutrition": raw.get("nutrition", {}),
        "days": norm_days,
        "notes": raw.get("notes", ""),
        "source": source or raw.get("source", ""),
        "effective_from": raw.get("effective_from") or today_str(),
    }
    return payload


PLAN_KEYS = ("phase", "phase_title", "weight_semantics", "nutrition", "days",
             "notes", "source", "effective_from")


def plan_hash_payload(plan):
    return {k: plan.get(k) for k in PLAN_KEYS}


def build_plan(payload, version):
    plan = dict(payload)
    plan["plan_version"] = str(version)
    plan["hash"] = short_hash(plan_hash_payload(plan))
    return plan


def reps_bounds(reps):
    """从 '6–8' / '每侧8–10' / '30分钟' 里取次数区间；取不到返回 None。"""
    if not reps:
        return None
    nums = [int(x) for x in re.findall(r"\d+", str(reps))]
    if not nums:
        return None
    if len(nums) >= 2:
        return nums[0], nums[1]
    return nums[0], nums[0]


def next_session(plan, p):
    days = plan.get("days", [])
    if not days:
        return {"error": "当前计划没有 days，先 plan import"}
    sessions = sorted([s for s in p["sessions"].values() if s.get("date")],
                      key=lambda x: (x["date"], x.get("started_at") or ""))
    last = sessions[-1] if sessions else None
    ids = [d.get("id") for d in days]
    if last and last.get("day_id") in ids:
        idx = (ids.index(last["day_id"]) + 1) % len(days)
        why = "上次是 %s（%s），按计划轮转" % (last["day_id"], last["date"])
    else:
        idx = 0
        why = "没有可用的上次训练，从第一天开始"
    day = days[idx]
    exercises = []
    for i, ex in enumerate(day.get("exercises", [])):
        work = []
        for key, st in p["sets"].items():
            if st.get("day_id") == day["id"] and int(st.get("ex_idx") or 0) == i and not st.get("done") is False:
                if (st.get("set_type") or "work") != "warm" and st.get("date"):
                    work.append(st)
        work.sort(key=lambda x: (x.get("date"), x.get("set_idx")))
        dates = sorted({w["date"] for w in work})
        last_date = dates[-1] if dates else None
        last_sets = [w for w in work if w.get("date") == last_date]
        top = max([float(w["weight_kg"]) for w in last_sets if w.get("weight_kg")], default=None)
        bounds = reps_bounds(ex.get("reps"))
        suggested, note = None, ""
        if top is None:
            start = num(ex.get("start_weight_kg"))
            if start:
                suggested = start
                note = "计划起始重量 %.1f kg；首练确认 RIR 2–3，不达标就减 2.5–5 kg" % start
            elif ex.get("equipment") == "bodyweight":
                note = "自重起步；能做满次数上限再考虑负重"
            elif ex.get("pattern") == "cardio":
                note = "按时长/坡度执行，不记重量"
            else:
                note = "无历史，首练用能留 2–3 次储备的重量"
        else:
            default_inc = 5.0 if (ex.get("pattern") in ("squat_bilateral", "squat_unilateral", "hinge")
                                  or any(k in str(ex.get("n")) for k in ("深蹲", "硬拉", "腿举", "臀推"))) else 2.5
            inc = num(ex.get("progression_kg")) or default_inc
            quantum = 2.5 if inc >= 2.5 else 0.5
            qualified = bool(bounds) and all(
                (w.get("reps_done") or 0) >= bounds[1] and w.get("rir") is not None and float(w["rir"]) <= 5
                for w in last_sets if w.get("weight_kg"))
            suggested = round((top + inc) / quantum) * quantum if qualified else top
            note = "上次 %s：%.1f kg%s" % (last_date, top, "，已达上限且 RIR≤5 → 加 %.1f" % inc if qualified else "，未达上限 → 保持")
        exercises.append({"ex_idx": i, "n": ex.get("n"), "sets": ex.get("sets"), "reps": ex.get("reps"),
                          "rest": ex.get("rest"), "tip": ex.get("tip", ""), "last_weight": top,
                          "last_date": last_date, "suggested_kg": suggested, "note": note})
    return {"day": {"id": day.get("id"), "name": day.get("name"), "sub": day.get("sub")},
            "effective_from": plan.get("effective_from"), "rotation_reason": why,
            "note": why, "exercises": exercises}


def plan_summary(plan):
    days = plan.get("days", [])
    total_sets = 0
    for d in days:
        for ex in d.get("exercises", []):
            total_sets += int(ex.get("sets") or 0)
    return {"plan_version": plan.get("plan_version"), "hash": plan.get("hash", "")[:12],
            "phase": plan.get("phase"), "effective_from": plan.get("effective_from"),
            "days": [{"id": d.get("id"), "name": d.get("name"), "exercises": len(d.get("exercises", []))} for d in days],
            "weekly_sets": total_sets, "nutrition": plan.get("nutrition", {})}


def bump_version(v):
    parts = str(v or "0.1").split(".")
    try:
        parts[-1] = str(int(parts[-1]) + 1)
    except ValueError:
        parts = ["1", "0"]
    return ".".join(parts)


def deep_merge(base, patch):
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return patch
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        elif k == "days" and isinstance(v, list):
            out[k] = merge_days(out.get(k, []), v)
        else:
            out[k] = v
    return out


def merge_days(base_days, patch_days):
    """按 day.id 合并，未提到的天与动作原样保留。"""
    out = [dict(d) for d in base_days]
    for pd in patch_days:
        idx = next((i for i, d in enumerate(out) if d.get("id") == pd.get("id")), None)
        if idx is None:
            out.append(dict(pd))
            continue
        merged = dict(out[idx])
        for k, v in pd.items():
            if k == "exercises" and isinstance(v, list):
                merged[k] = merge_exercises(out[idx].get("exercises", []), v)
            else:
                merged[k] = v
        out[idx] = merged
    return out


def merge_exercises(base_exs, patch_exs):
    """按动作名合并，未提到的动作原样保留。"""
    out = [dict(e) for e in base_exs]
    for pe in patch_exs:
        key = pe.get("n") or pe.get("name") or pe.get("en")
        idx = next((i for i, e in enumerate(out)
                    if (e.get("n") or e.get("name") or e.get("en")) == key), None)
        if idx is None:
            out.append(dict(pe))
        else:
            out[idx].update(pe)
    return out


# ---------------------------------------------------------------- 输出

def emit(obj, human=None, as_json=False):
    if as_json or human is None:
        print(json.dumps(obj, ensure_ascii=False, indent=1))
    else:
        print(human(obj))


def refuse(msg, missing=None):
    print(json.dumps({"ok": False, "error": msg, "missing": missing or []}, ensure_ascii=False, indent=1))
    sys.exit(EXIT_REFUSE)


# ---------------------------------------------------------------- 命令

def cmd_init(args):
    home = ensure_home(home_from(args))
    if args.demo:
        demo_profile = dict(DEFAULT_PROFILE, name="Demo", sex="m", birth_year=2001, height_cm=178,
                            weight_kg=75, training_age_years=2, days_per_week=4,
                            equipment=["barbell", "dumbbell", "machine", "cable"], onboarded_on=today_str())
        demo_goals = dict(DEFAULT_GOALS, primary="hypertrophy", phase="bulk", target_weight_kg=80,
                          weekly_sessions=4, updated_at=now_iso())
        dump_json(os.path.join(home, "profile.json"), demo_profile)
        dump_json(os.path.join(home, "goals.json"), demo_goals)
        plan = load_json(os.path.join(home, "plan.json"), DEFAULT_PLAN)
        if not plan.get("days"):
            base = {"phase": "bulk", "phase_title": "增肌期", "days": [
                {"id": "a", "name": "全身 A", "exercises": [
                    {"n": "杠铃深蹲", "sets": 3, "reps": "5", "start_weight_kg": 60},
                    {"n": "杠铃平板卧推", "sets": 3, "reps": "5", "start_weight_kg": 50},
                    {"n": "坐姿绳索划船", "sets": 3, "reps": "8–10"}]},
                {"id": "b", "name": "全身 B", "exercises": [
                    {"n": "罗马尼亚硬拉", "sets": 3, "reps": "8"},
                    {"n": "器械侧平举", "sets": 3, "reps": "12–15"},
                    {"n": "高位下拉", "sets": 3, "reps": "10–12"}]}]}
            payload = normalize_plan(base, "1.0")
            dump_json(os.path.join(home, "plan.json"), build_plan(payload, "1.0"))
            state = load_json(os.path.join(home, "state.json"), {})
            state.update({"plan_version": "1.0", "phase": "bulk", "week_no": 1, "updated_at": now_iso()})
            dump_json(os.path.join(home, "state.json"), state)
    emit({"ok": True, "home": home, "files": ["profile.json", "goals.json", "plan.json", "state.json", "log.jsonl"]},
         human=lambda o: "已初始化 %s\n下一步：coach.py profile set --set height_cm=... --set weight_kg=..." % o["home"],
         as_json=args.json)


def cmd_profile(args):
    home = ensure_home(home_from(args))
    path = os.path.join(home, "profile.json")
    if args.action == "get":
        emit(load_json(path, DEFAULT_PROFILE), as_json=True)
        return
    prof = load_json(path, DEFAULT_PROFILE)
    for k, v in kv_pairs(args.set).items():
        if k in ("birth_year", "height_cm", "weight_kg", "lean_kg", "training_age_years", "days_per_week"):
            prof[k] = num(v)
        elif k in ("injuries", "equipment"):
            prof[k] = [x.strip() for x in v.split(",") if x.strip()]
        elif k == "onboarded" and parse_bool(v):
            prof["onboarded_on"] = today_str()
        else:
            prof[k] = v
    dump_json(path, prof)
    emit({"ok": True, "profile": prof}, as_json=args.json)


def cmd_goals(args):
    home = ensure_home(home_from(args))
    path = os.path.join(home, "goals.json")
    if args.action == "get":
        emit(load_json(path, DEFAULT_GOALS), as_json=True)
        return
    g = load_json(path, DEFAULT_GOALS)
    for k, v in kv_pairs(args.set).items():
        if k in ("target_weight_kg", "rate_pct_per_week", "kcal_target", "protein_g", "fat_g", "weekly_sessions"):
            g[k] = num(v)
        else:
            g[k] = v
    g["updated_at"] = now_iso()
    dump_json(path, g)
    emit({"ok": True, "goals": g}, as_json=args.json)


def cmd_plan(args):
    home = ensure_home(home_from(args))
    plan_path = os.path.join(home, "plan.json")
    plan = load_json(plan_path, DEFAULT_PLAN)
    if args.action == "show":
        emit({"summary": plan_summary(plan), "days": plan.get("days", [])}, as_json=True)
        return
    if args.action == "import":
        if not args.file or not os.path.exists(args.file):
            refuse("找不到计划文件: %s" % args.file)
        raw = load_json(args.file, {})
        version = args.version or raw.get("plan_version") or bump_version(plan.get("plan_version"))
        payload = normalize_plan(raw, version, source=args.file)
        if not payload["days"]:
            refuse("计划里没有 days，拒绝写入空计划")
        new_plan = build_plan(payload, version)
        dump_json(plan_path, new_plan)
        state = load_json(os.path.join(home, "state.json"), {})
        state.update({"plan_version": version, "phase": payload["phase"], "updated_at": now_iso()})
        dump_json(os.path.join(home, "state.json"), state)
        append_event(home, "plan_change", {"from": plan.get("plan_version"), "to": version,
                                           "reason": "import " + os.path.basename(args.file),
                                           "hash": new_plan["hash"], "payload": payload})
        emit({"ok": True, "summary": plan_summary(new_plan)}, as_json=args.json)
        return
    if args.action == "next":
        out = next_session(plan, project(read_events(home)))
        if args.json:
            emit(out, as_json=True)
        else:
            print("下一练：%s（%s）" % (out["day"]["name"], out["day"]["id"]))
            if out.get("note"):
                print("注意：" + out["note"])
            for ex in out["exercises"]:
                print("- %s %s×%s  %s" % (ex["n"], ex["sets"], ex["reps"],
                                          ("建议 %.1f kg" % ex["suggested_kg"]) if ex.get("suggested_kg")
                                          else ex.get("note", "首练保守试重")))
        return
    if args.action == "diff":
        other = load_json(args.file, {})
        other_payload = normalize_plan(other, source="diff")
        a, b = {}, {}
        for d in plan.get("days", []):
            for ex in d.get("exercises", []):
                a[(d["id"], ex["n"])] = ex.get("sets")
        for d in other_payload["days"]:
            for ex in d.get("exercises", []):
                b[(d["id"], ex["n"])] = ex.get("sets")
        added = sorted(set(b) - set(a))
        removed = sorted(set(a) - set(b))
        changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        emit({"added": [list(x) for x in added], "removed": [list(x) for x in removed],
              "sets_changed": [{"day": k[0], "exercise": k[1], "from": a[k], "to": b[k]} for k in changed]},
             as_json=True)
        return
    refuse("未知 plan 子命令")


def _session_id(date, day_id):
    return "%s-%s" % (date, day_id)


def cmd_log(args):
    home = ensure_home(home_from(args))
    plan = load_json(os.path.join(home, "plan.json"), DEFAULT_PLAN)
    if args.action == "import":
        if not args.file or not os.path.exists(args.file):
            refuse("找不到导入文件: %s" % args.file)
        payload = load_json(args.file, {})
        ns = nset = nbody = nrec = 0
        for ses in payload.get("sessions", []):
            data = {"session_id": ses.get("session_id"), "date": ses.get("date"),
                    "day_id": ses.get("day_id"), "plan_version": ses.get("plan_version"),
                    "source": ses.get("source", "panel"), "notes": ses.get("notes") or "",
                    "started_at": ses.get("started_at"), "finished_at": ses.get("finished_at"),
                    "duration_min": num(ses.get("duration_min")), "feel": num(ses.get("feel"))}
            for k in ("workout_type", "source_detail"):
                if ses.get(k):
                    data[k] = ses.get(k)
            for k in ("active_kcal", "total_kcal", "avg_hr", "max_hr", "distance_km"):
                if ses.get(k) not in (None, ""):
                    data[k] = num(ses.get(k))
            append_event(home, "session", data,
                         ts=ses.get("started_at") or (str(ses.get("date")) + "T12:00:00+08:00"))
            ns += 1
        for st in payload.get("sets", []):
            append_event(home, "set", {"session_id": st.get("session_id"), "date": st.get("date"),
                                       "day_id": st.get("day_id"), "ex_idx": int(st.get("ex_idx") or 0),
                                       "set_idx": int(st.get("set_idx") or 0), "exercise": st.get("exercise", ""),
                                       "weight_kg": st.get("weight_kg"), "reps": st.get("reps"),
                                       "reps_done": st.get("reps_done"), "rir": st.get("rir"),
                                       "rpe": st.get("rpe"), "set_type": st.get("set_type") or "work",
                                       "done": bool(st.get("done", True))},
                         ts=st.get("ts") or (str(st.get("date")) + "T12:00:00+08:00"))
            nset += 1
        for b in payload.get("body", []):
            data = {"date": b.get("date") or (b.get("ts") or "")[:10] or today_str(),
                    "source": b.get("source", "panel")}
            for k in ("weight_kg", "bodyfat_pct", "muscle_kg", "bone_kg", "visceral_fat", "bmi",
                      "water_pct", "protein_pct", "lean_kg", "confidence"):
                data[k] = num(b.get(k))
            data["measured_condition"] = b.get("measured_condition", "")
            append_event(home, "body", data,
                         ts=b.get("ts") or (str(data["date"]) + "T07:00:00+08:00"))
            nbody += 1
        for r in payload.get("recovery", []):
            data = {"date": r.get("date") or (r.get("ts") or "")[:10] or today_str(),
                    "source": r.get("source", "panel")}
            for k in ("sleep_h", "sleep_score", "deep_h", "rem_h", "resting_hr", "stress", "hrv_ms", "spo2_pct",
                      "active_kcal", "exercise_min", "stand_h", "stand_count", "mvpa_min", "steps",
                      "wrist_temp_c", "vo2max"):
                data[k] = num(r.get(k))
            for k in ("sleep_start", "sleep_end"):
                if r.get(k):
                    data[k] = r.get(k)
            append_event(home, "recovery", data,
                         ts=r.get("ts") or (str(data["date"]) + "T07:00:00+08:00"))
            nrec += 1
        emit({"ok": True, "sessions": ns, "sets": nset, "body": nbody, "recovery": nrec},
             human=lambda o: "导入 %d 次训练、%d 组、%d 条体重、%d 条恢复" % (
                 o["sessions"], o["sets"], o["body"], o["recovery"]), as_json=args.json)
        return
    if args.action == "list":
        events = read_events(home)
        rows = [e for e in events if (args.kind is None or e.get("type") == args.kind)
                and (args.since is None or e.get("ts", "")[:10] >= args.since)
                and (args.until is None or e.get("ts", "")[:10] <= args.until)]
        emit(rows[-args.limit:], as_json=True)
        return
    sets = kv_pairs(args.set)
    etype = args.kind
    date = sets.pop("date", None) or today_str()
    data = {}
    if etype == "session":
        day_id = sets.get("day_id") or ""
        sid = sets.get("session_id") or _session_id(date, day_id or "manual")
        data = {"session_id": sid, "date": date, "day_id": day_id, "plan_version": plan.get("plan_version"),
                "source": sets.get("source", "manual"), "duration_min": num(sets.get("duration_min")),
                "feel": num(sets.get("feel")), "notes": sets.get("notes", "")}
        # Apple Watch 等设备摘要（全部可选；不影响计划轮转与容量口径）
        for k in ("workout_type", "source_detail"):
            if sets.get(k):
                data[k] = sets.get(k)
        for k in ("active_kcal", "total_kcal", "avg_hr", "max_hr", "distance_km"):
            if sets.get(k) not in (None, ""):
                data[k] = num(sets.get(k))
    elif etype == "set":
        day_id = sets.get("day_id") or ""
        sid = sets.get("session_id") or _session_id(date, day_id or "manual")
        ex_idx = int(num(sets.get("ex_idx")) or 0)
        set_idx = int(num(sets.get("set_idx")) or 0)
        ex_name = sets.get("exercise")
        if not ex_name:
            lookup = plan_exercise_lookup(plan)
            ex_name = (lookup.get((day_id, ex_idx)) or {}).get("n", "")
        data = {"session_id": sid, "date": date, "day_id": day_id, "ex_idx": ex_idx, "set_idx": set_idx,
                "exercise": ex_name, "weight_kg": num(sets.get("weight_kg")), "reps": sets.get("reps"),
                "reps_done": num(sets.get("reps_done")), "rir": num(sets.get("rir")),
                "rpe": num(sets.get("rpe")), "set_type": sets.get("set_type", "work"),
                "done": parse_bool(sets.get("done", "1"))}
        if sid not in project(read_events(home))["sessions"]:
            append_event(home, "session", {"session_id": sid, "date": date, "day_id": day_id,
                                           "plan_version": plan.get("plan_version"), "source": "auto",
                                           "notes": "由 set 自动创建"})
    elif etype == "meal":
        meal_type = sets.get("meal_type", "snack")
        mid = sets.get("meal_id") or "%s-%s" % (date, meal_type)
        items = []
        if args.items:
            if os.path.exists(args.items):
                items = load_json(args.items, [])
            else:
                items = json.loads(args.items)
        if not items:
            refuse("meal 需要 --items（JSON 数组或文件路径）")
        rows, total, conf, meta = calc_meal_items(items)
        data = {"meal_id": mid, "date": date, "meal_type": meal_type, "source": sets.get("source", "photo"),
                "media_ref": sets.get("media_ref", ""), "items": rows,
                "kcal": total["kcal"], "protein_g": total["p"], "carb_g": total["c"],
                "fat_g": total["f"], "fiber_g": total["fib"], "confidence": conf,
                "note": sets.get("note", ""), "food_db": meta.get("source", "")}
    elif etype == "body":
        data = {"date": date, "source": sets.get("source", "manual")}
        for k in ("weight_kg", "bodyfat_pct", "muscle_kg", "bone_kg", "visceral_fat", "bmi",
                  "water_pct", "protein_pct", "lean_kg", "confidence"):
            data[k] = num(sets.get(k))
        data["measured_condition"] = sets.get("measured_condition", "")
    elif etype == "recovery":
        data = {"date": date, "source": sets.get("source", "manual")}
        for k in ("sleep_h", "sleep_score", "deep_h", "rem_h", "resting_hr", "stress", "hrv_ms", "spo2_pct",
                  "active_kcal", "exercise_min", "stand_h", "stand_count", "mvpa_min", "steps",
                  "wrist_temp_c", "vo2max"):
            data[k] = num(sets.get(k))
        for k in ("sleep_start", "sleep_end"):
            if sets.get(k):
                data[k] = sets.get(k)
    elif etype == "note":
        data = {"text": sets.get("text") or sets.get("note") or ""}
        if not data["text"]:
            refuse("note 需要 --set text=...")
    else:
        refuse("未知日志类型: %s（可用 session/set/meal/body/recovery/note）" % etype)
    if args.preview:
        emit({"ok": True, "preview": True, "would_log": {"type": etype, "data": data},
              "hint": "确认无误后去掉 --preview 再执行一次即入库"},
             human=lambda o: "预览（未入库）:\n" + json.dumps(o["would_log"]["data"], ensure_ascii=False, indent=1),
             as_json=args.json)
        return
    ev = append_event(home, etype, data)
    emit({"ok": True, "event": ev}, human=lambda o: "已记录 %s %s" % (etype, o["event"]["id"]), as_json=args.json)


def cmd_metrics(args):
    home = ensure_home(home_from(args))
    p = project(read_events(home))
    profile = load_json(os.path.join(home, "profile.json"), DEFAULT_PROFILE)
    goals = load_json(os.path.join(home, "goals.json"), DEFAULT_GOALS)
    plan = load_json(os.path.join(home, "plan.json"), DEFAULT_PLAN)
    if args.what == "targets":
        overrides = {"weight": args.weight, "height": args.height, "age": args.age,
                     "sex": args.sex, "lean": args.lean, "sessions": args.sessions,
                     "goal": args.goal, "formula": args.formula}
        exp = None
        if getattr(args, "use_expenditure", False):
            exp = expenditure_estimate(p, days=getattr(args, "exp_days", 28) or 28)
            if exp.get("refused"):
                refuse(exp["error"], exp.get("missing"))
            if not exp.get("usable"):
                refuse("自适应估算置信不足（覆盖 %.0f%%），先补饮食/体重记录，或去掉 --use-expenditure"
                       % (exp.get("coverage", 0) * 100), ["expenditure"])
            overrides["tdee_override"] = exp["estimated_tdee_kcal"]
        out = calc_targets(profile, goals, overrides)
        if not out.get("refused"):
            out["consistency"] = nutrition_consistency(plan, goals, out)
            if exp:
                out["expenditure"] = exp
        if out.get("refused"):
            refuse(out["error"], out.get("missing"))
        emit(out, human=lambda o: "BMR %d (%s) · TDEE %d [%d–%d]（%s）· 目标 %d kcal · P%d C%d F%d" % (
            o["bmr"], o["method"], o["tdee"], o["tdee_range"][0], o["tdee_range"][1],
            o.get("tdee_source", "formula"), o["target_kcal"], o["protein_g"], o["carbs_g"], o["fat_g"]),
            as_json=args.json)
    elif args.what == "expenditure":
        out = expenditure_estimate(p, days=getattr(args, "exp_days", 28) or 28)
        if out.get("refused"):
            refuse(out["error"], out.get("missing"))
        emit(out, human=lambda o: "自适应 TDEE ≈ %d kcal [%d–%d] · 摄入 %.0f kcal · 体重 %+.2f kg/周 · 置信 %s%s" % (
            o["estimated_tdee_kcal"], o["range"][0], o["range"][1], o["intake_avg_kcal"],
            o["weight_slope_kg_per_week"], o["confidence"], "" if o["usable"] else "（不可用于改热量）"),
            as_json=args.json)
    elif args.what == "trend":
        out = weight_trend(p)
        if out.get("refused"):
            refuse(out["error"])
        emit(out, as_json=args.json)
    elif args.what == "rate":
        out = rate_of_change(p, goals)
        if out.get("refused"):
            refuse(out["error"], out.get("missing"))
        emit(out, human=lambda o: "%.2f kg/周 (%.2f%%) · %s · %s" % (
            o["kg_per_week"], o["pct_per_week"], o["band_label"], o["verdict"]), as_json=args.json)
    elif args.what == "e1rm":
        out = e1rm(args.load, args.reps)
        if out.get("refused"):
            refuse(out["error"])
        emit(out, as_json=args.json)
    elif args.what == "volume":
        out = count_volume(p, plan, days=args.days, end=args.end)
        if args.json:
            emit(out, as_json=True)
        else:
            print("窗口 %s → %s" % tuple(out["window"]))
            print("%-8s %-6s %-6s %-6s %-12s %s" % ("肌群", "直接", "间接", "未验证", "MEV/MAV/MRV", "状态"))
            for r in out["rows"]:
                print("%-8s %-6.1f %-6.1f %-6.1f %-12s %s" % (
                    r["cn"], r["direct"], r["indirect"], r["unverified"],
                    "%s/%s-%s/%s" % (r["mev"], r["mav"][0], r["mav"][1], r["mrv"]), r["status"]))
            if out["unknown_exercises"]:
                print("未识别动作（未计入容量）: " + ", ".join(out["unknown_exercises"]))
    elif args.what == "brief":
        out = build_brief(home, p, profile, goals, plan)
        emit(out, as_json=args.json)
    elif args.what == "report":
        out = weekly_report(home, p, profile, goals, plan)
        print(out)
    else:
        refuse("未知 metrics 类型")


def build_brief(home, p, profile, goals, plan):
    today = dt.date.today()
    d7 = (today - dt.timedelta(days=6)).isoformat()
    sessions = [s for s in p["sessions"].values() if s.get("date", "") >= d7]
    sets = [st for key, st in p["sets"].items() if st.get("date", "") >= d7]
    work = [s for s in sets if (s.get("set_type") or "work") != "warm"]
    eff = [s for s in work if s.get("rir") is not None and float(s["rir"]) <= 5]
    rir_cov = round(len([s for s in work if s.get("rir") is not None]) / len(work), 2) if work else None
    vol = count_volume(p, plan, days=7)
    exdb = load_exdb()
    plan_muscles = set()
    for day in plan.get("days", []):
        for ex in day.get("exercises", []):
            r = resolve_exercise(ex.get("n"), exdb) or {}
            plan_muscles.update(r.get("primary", []))
    low_vol = [r["cn"] for r in vol["rows"]
               if r["status"] == "low" and r["muscle"] in plan_muscles and r["unverified"] == 0]
    rir_unverified = len([s for s in work if s.get("rir") is None])
    body = weight_trend(p, days=28)
    rec = sorted([r for r in p["recovery"].values() if r.get("date", "") >= d7],
                 key=lambda r: r.get("date", ""))
    sleep_vals = [r["sleep_h"] for r in rec if r.get("sleep_h") is not None]
    rhr_vals = [r["resting_hr"] for r in rec if r.get("resting_hr") is not None]
    steps_vals = [r["steps"] for r in rec if r.get("steps") is not None]
    active_vals = [r["active_kcal"] for r in rec if r.get("active_kcal") is not None]
    watch_sessions = [s for s in sessions
                      if s.get("source") in ("apple_watch", "android_watch") or s.get("workout_type")]
    watch_hr_vals = [s["avg_hr"] for s in watch_sessions if s.get("avg_hr") is not None]
    state = load_json(os.path.join(home, "state.json"), {})
    pending = [x for x in p["proposals"].values() if x.get("status") == "pending"]
    nut = nutrition_summary(p, 7)
    targets = calc_targets(profile, goals)
    exp = expenditure_estimate(p, 28)
    return {"generated_at": now_iso(),
            "plan": {"version": plan.get("plan_version"), "hash": plan.get("hash", "")[:12],
                     "phase": plan.get("phase"), "effective_from": plan.get("effective_from")},
            "state": {"week_no": state.get("week_no"), "phase": state.get("phase"),
                      "last_note": state.get("last_note"), "plan_version": state.get("plan_version")},
            "training_7d": {"sessions": len(sessions), "days": len({s.get("date") for s in sessions}),
                            "last_date": max([s.get("date") for s in sessions], default=None),
                            "total_sets": len(sets), "work_sets": len(work),
                            "effective_sets": len(eff), "rir_coverage": rir_cov,
                            "rir_unverified_sets": rir_unverified, "low_volume": low_vol},
            "body_28d": body,
            "recovery_7d": {"sleep_h_avg": round(sum(sleep_vals) / len(sleep_vals), 2) if sleep_vals else None,
                            "resting_hr_avg": round(sum(rhr_vals) / len(rhr_vals), 1) if rhr_vals else None,
                            "steps_avg": round(sum(steps_vals) / len(steps_vals)) if steps_vals else None,
                            "active_kcal_avg": round(sum(active_vals) / len(active_vals)) if active_vals else None,
                            "logged_days": len(rec), "latest": rec[-1] if rec else None},
            "wearable_7d": {"sessions": len(watch_sessions),
                            "active_kcal_total": round(sum(s.get("active_kcal") or 0 for s in watch_sessions)) or None,
                            "avg_hr_avg": round(sum(watch_hr_vals) / len(watch_hr_vals)) if watch_hr_vals else None},
            "nutrition_7d": nut,
            "targets": targets if not targets.get("refused") else None,
            "targets_error": targets.get("error") if targets.get("refused") else None,
            "expenditure": None if exp.get("refused") else {
                "estimated_tdee_kcal": exp["estimated_tdee_kcal"], "range": exp["range"],
                "confidence": exp["confidence"], "usable": exp["usable"],
                "weight_slope_kg_per_week": exp["weight_slope_kg_per_week"]},
            "pending_proposals": pending,
            "data_gaps": [x for x in [
                "无体重记录" if body.get("refused") else None,
                "近 7 天无训练" if not sessions else None,
                "近 7 天无饮食记录" if nut["days_logged"] == 0 else None,
                "近 7 天无恢复数据" if not rec else None] if x]}


def weekly_report(home, p, profile, goals, plan):
    brief = build_brief(home, p, profile, goals, plan)
    vol = count_volume(p, plan, 7)
    rate = rate_of_change(p, goals)
    lines = ["# 周复盘 · %s" % today_str(), ""]
    lines.append("## 计划")
    lines.append("- 版本 %s（%s）· 阶段 %s · 周 %s" % (
        brief["plan"]["version"], brief["plan"]["hash"], brief["plan"]["phase"], brief["state"]["week_no"]))
    lines.append("")
    lines.append("## 执行")
    t = brief["training_7d"]
    lines.append("- 训练 %d 次 / %d 天；总组 %d，有效组 %d；RIR 覆盖率 %s" % (
        t["sessions"], t["days"], t["total_sets"], t["effective_sets"],
        "-" if t["rir_coverage"] is None else "%.0f%%" % (t["rir_coverage"] * 100)))
    if t["low_volume"]:
        lines.append("- 低于 MEV：%s" % "、".join(t["low_volume"]))
    lines.append("")
    lines.append("## 体重")
    if rate.get("refused"):
        lines.append("- 无法判断：%s" % rate["error"])
    else:
        lines.append("- %.2f kg/周（%.2f%%）· 判定 %s · 参考带 %s" % (
            rate["kg_per_week"], rate["pct_per_week"], rate["verdict"], rate["band_label"]))
    lines.append("")
    lines.append("## 饮食")
    n = brief["nutrition_7d"]
    lines.append("- 记录 %d/7 天（覆盖 %d%%）" % (n["days_logged"], round(n["coverage"] * 100)))
    if n["avg"]["kcal"]:
        lines.append("- 有记录日均 %.0f kcal / P%.0f C%.0f F%.0f" % (
            n["avg"]["kcal"], n["avg"]["protein_g"], n["avg"]["carb_g"], n["avg"]["fat_g"]))
    lines.append("")
    lines.append("## 恢复")
    r = brief["recovery_7d"]
    lines.append("- 睡眠 %.2f h/日 · 静息心率 %s · 记录 %d 天" % (
        r["sleep_h_avg"] or 0, r["resting_hr_avg"], r["logged_days"]))
    if r.get("steps_avg") or r.get("active_kcal_avg"):
        lines.append("- 步数均值 %s · 活动热量均值 %s kcal" % (
            r.get("steps_avg") or "-", r.get("active_kcal_avg") or "-"))
    w = brief.get("wearable_7d") or {}
    if w.get("sessions"):
        lines.append("- 可穿戴设备训练 %d 次 · 活动热量合计 %s kcal · 平均心率 %s" % (
            w["sessions"], w.get("active_kcal_total") or "-", w.get("avg_hr_avg") or "-"))
    lines.append("")
    lines.append("## 容量明细")
    for row in vol["rows"]:
        if row["direct"] or row["unverified"]:
            lines.append("- %s 直接 %.1f（%s–%s）/ MRV %s → %s" % (
                row["cn"], row["direct"], row["mav"][0], row["mav"][1], row["mrv"], row["status"]))
    lines.append("")
    lines.append("## 下周只改一件")
    if brief["pending_proposals"]:
        lines.append("- 有待批提案 %d 条，先逐条决议，不要叠加改动。" % len(brief["pending_proposals"]))
    elif t["low_volume"]:
        lines.append("- 先给 %s 加 1–2 组/周，仍不超 MRV；其余不动。" % "、".join(t["low_volume"]))
    else:
        lines.append("- 维持现计划，所有正式组达区间上限且 RIR≤5 再加负荷；连续 2 周不达标再改。")
    lines.append("")
    lines.append("> 数字由 coach.py 计算；周复盘不替代医疗建议。")
    return "\n".join(lines)


def cmd_proposal(args):
    home = ensure_home(home_from(args))
    p = project(read_events(home))
    if args.action == "import":
        if not args.file or not os.path.exists(args.file):
            refuse("找不到导入文件: %s" % args.file)
        payload = load_json(args.file, {})
        ns = nset = 0
        for ses in payload.get("sessions", []):
            append_event(home, "session", {"session_id": ses.get("session_id"), "date": ses.get("date"),
                                           "day_id": ses.get("day_id"), "plan_version": ses.get("plan_version"),
                                           "source": ses.get("source", "panel"), "notes": ses.get("notes") or "",
                                           "started_at": ses.get("started_at"), "finished_at": ses.get("finished_at")},
                         ts=ses.get("started_at") or (str(ses.get("date")) + "T12:00:00+08:00"))
            ns += 1
        for st in payload.get("sets", []):
            append_event(home, "set", {"session_id": st.get("session_id"), "date": st.get("date"),
                                       "day_id": st.get("day_id"), "ex_idx": int(st.get("ex_idx") or 0),
                                       "set_idx": int(st.get("set_idx") or 0), "exercise": st.get("exercise", ""),
                                       "weight_kg": st.get("weight_kg"), "reps": st.get("reps"),
                                       "reps_done": st.get("reps_done"), "rir": st.get("rir"),
                                       "rpe": st.get("rpe"), "set_type": st.get("set_type") or "work",
                                       "done": bool(st.get("done", True))},
                         ts=st.get("ts") or (str(st.get("date")) + "T12:00:00+08:00"))
            nset += 1
        emit({"ok": True, "sessions": ns, "sets": nset},
             human=lambda o: "导入 %d 次训练、%d 组" % (o["sessions"], o["sets"]), as_json=args.json)
        return
    if args.action == "list":
        emit(sorted(p["proposals"].values(), key=lambda x: x.get("created_ts") or ""), as_json=True)
        return
    if args.action == "add":
        if not args.change:
            refuse("proposal add 需要 --change")
        patch = load_json(args.patch, None) if args.patch else None
        pid = args.id or uid("pr-", {"change": args.change, "ts": now_iso()})
        data = {"id": pid, "date": today_str(), "change": args.change,
                "evidence": args.evidence or [], "patch": patch, "status": "pending"}
        ev = append_event(home, "proposal", data)
        emit({"ok": True, "proposal": ev["data"]}, as_json=args.json)
        return
    if args.action in ("approve", "reject"):
        if not args.id:
            refuse("需要 --id")
        if args.id not in p["proposals"]:
            refuse("找不到提案 %s" % args.id)
        ev = append_event(home, "proposal_decision", {"id": args.id,
                                                      "decision": "approved" if args.action == "approve" else "rejected",
                                                      "note": args.note or ""})
        emit({"ok": True, "decision": ev["data"]}, as_json=args.json)
        return
    if args.action == "apply":
        plan_path = os.path.join(home, "plan.json")
        plan = load_json(plan_path, DEFAULT_PLAN)
        approved = [x for x in p["proposals"].values() if x.get("status") == "approved"]
        if not approved:
            refuse("没有已批准提案，先 approve --id")
        no_patch = [x["id"] for x in approved if not x.get("patch")]
        if no_patch:
            refuse("这些提案没有可执行的 patch，需人工改计划或补充 patch: " + ", ".join(no_patch))
        payload = {k: plan.get(k) for k in ("phase", "phase_title", "weight_semantics", "nutrition",
                                            "days", "notes", "source", "effective_from")}
        for x in approved:
            payload = deep_merge(payload, x["patch"])
        version = bump_version(plan.get("plan_version"))
        new_plan = build_plan(payload, version)
        dump_json(plan_path, new_plan)
        state = load_json(os.path.join(home, "state.json"), {})
        state.update({"plan_version": version, "phase": payload.get("phase", state.get("phase")),
                      "updated_at": now_iso()})
        dump_json(os.path.join(home, "state.json"), state)
        append_event(home, "plan_change", {"from": plan.get("plan_version"), "to": version,
                                           "reason": "approved proposals: " + ", ".join(x["id"] for x in approved),
                                           "hash": new_plan["hash"], "payload": payload})
        for x in approved:
            append_event(home, "proposal_decision", {"id": x["id"], "decision": "applied",
                                                     "note": "并入计划 %s" % version})
        emit({"ok": True, "plan": plan_summary(new_plan)}, as_json=args.json)
        return
    refuse("未知 proposal 子命令")


def cmd_state(args):
    home = ensure_home(home_from(args))
    path = os.path.join(home, "state.json")
    st = load_json(path, {})
    if args.action == "get":
        emit(st, as_json=True)
        return
    for k, v in kv_pairs(args.set).items():
        st[k] = num(v) if k == "week_no" else v
    st["updated_at"] = now_iso()
    dump_json(path, st)
    emit({"ok": True, "state": st}, as_json=args.json)


def cmd_export(args):
    home = ensure_home(home_from(args))
    bundle = {"schema": "fitcoach-bundle", "version": 2, "exported_at": now_iso(), "home": home,
              "profile": load_json(os.path.join(home, "profile.json"), {}),
              "goals": load_json(os.path.join(home, "goals.json"), {}),
              "plan": load_json(os.path.join(home, "plan.json"), {}),
              "state": load_json(os.path.join(home, "state.json"), {}),
              "events": read_events(home)}
    out = args.out or os.path.join(home, "exports", "fitcoach-export-%s.json" % dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    dump_json(out, bundle)
    emit({"ok": True, "file": out, "events": len(bundle["events"]), "bytes": os.path.getsize(out)},
         human=lambda o: "已导出 %s（%d 条事件，%.1f KB）" % (o["file"], o["events"], o["bytes"] / 1024), as_json=args.json)


def cmd_import(args):
    home = ensure_home(home_from(args))
    if not args.file or not os.path.exists(args.file):
        refuse("找不到导入文件: %s" % args.file)
    bundle = load_json(args.file, {})
    if bundle.get("schema") != "fitcoach-bundle":
        refuse("不是 fitcoach-bundle 格式，拒绝导入")
    for name in ("profile", "goals", "plan", "state"):
        if bundle.get(name):
            dump_json(os.path.join(home, name + ".json"), bundle[name])
    existing = {e.get("id") for e in read_events(home)}
    added = 0
    with open(os.path.join(home, "log.jsonl"), "a", encoding="utf-8") as f:
        for e in bundle.get("events", []):
            if e.get("id") and e["id"] in existing:
                continue
            f.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")
            added += 1
    emit({"ok": True, "events_added": added, "events_total": len(read_events(home))},
         human=lambda o: "导入完成：新增 %d 条，当前共 %d 条" % (o["events_added"], o["events_total"]), as_json=args.json)


def collect_validation(home):
    """数据与计划的结构校验；validate 与 doctor 共用，不打印、不退出。"""
    errors, warnings = [], []
    plan = load_json(os.path.join(home, "plan.json"), {})
    payload = plan_hash_payload(plan)
    if plan.get("hash") and plan["hash"] != short_hash(payload):
        errors.append("plan hash 不匹配：文件被手改过，需重新 import 或 bump")
    events = read_events(home)
    need = {"session": ["session_id", "date"], "set": ["session_id", "day_id", "ex_idx", "set_idx"],
            "meal": ["meal_id", "date"], "body": ["date"], "recovery": ["date"],
            "proposal": ["id", "change"], "proposal_decision": ["id", "decision"],
            "plan_change": ["to", "hash"], "note": ["text"]}
    for e in events:
        t = e.get("type")
        d = e.get("data") or {}
        if not e.get("id") or t not in need:
            errors.append("非法事件类型或缺少 id: %s" % e.get("id"))
            continue
        for k in need[t]:
            if k not in d:
                errors.append("%s 缺字段 %s (%s)" % (t, k, e["id"]))
        for k, v in d.items():
            if k.endswith("_kg") or k in ("weight_kg", "rir", "rpe", "sleep_h", "resting_hr"):
                if v is not None and not isinstance(v, (int, float)):
                    warnings.append("%s.%s 非数值: %r" % (t, k, v))
        if d.get("date"):
            try:
                parse_date(d["date"])
            except Exception:
                errors.append("%s 日期非法: %r" % (t, d["date"]))
        # 硬口径：行合计必须等于明细逐项之和（旧数据缺分解值时只告警，不阻断）
        if t == "meal" and isinstance(d.get("items"), list) and d["items"]:
            pairs = (("kcal", "kcal", 2.0), ("p", "protein_g", 0.4),
                     ("c", "carb_g", 0.4), ("f", "fat_g", 0.4), ("fib", "fiber_g", 0.4))
            for ikey, tkey, tol in pairs:
                if d.get(tkey) is None:
                    continue
                if not any(num(it.get(ikey)) is not None for it in d["items"]):
                    warnings.append("meal %s 的 items 缺少 %s 分解值，跳过合计校验" % (d.get("meal_id"), ikey))
                    continue
                total = sum(float(num(it.get(ikey)) or 0) for it in d["items"])
                diff = abs(total - float(d[tkey]))
                if diff > tol:
                    msg = "meal %s 的 %s 合计 %.1f ≠ 明细之和 %.1f（差 %.1f）" % (
                        d.get("meal_id"), tkey, float(d[tkey]), total, diff)
                    if diff > max(tol, abs(float(d[tkey])) * 0.05):
                        errors.append(msg)
                    else:
                        warnings.append(msg)
    if not plan.get("days"):
        warnings.append("当前计划没有 days，教练无法按计划给动作")
    ids = [x.get("id") for x in plan.get("days", [])]
    if len(ids) != len(set(ids)):
        errors.append("day id 重复")
    exdb = load_exdb()
    unknown = []
    for day in plan.get("days", []):
        for ex in day.get("exercises", []):
            if ex.get("n") and not resolve_exercise(ex.get("n"), exdb):
                unknown.append(ex.get("n"))
    if unknown:
        warnings.append("计划有 %d 个未识别动作，容量不会计入: %s" % (len(unknown), ", ".join(sorted(set(unknown)))))
    return {"ok": not errors, "errors": errors, "warnings": warnings, "events": len(events)}


def cmd_validate(args):
    home = ensure_home(home_from(args))
    out = collect_validation(home)
    emit(out, human=lambda o: ("校验通过：%d 条事件" % o["events"]) if o["ok"]
         else ("校验失败:\n- " + "\n- ".join(o["errors"])), as_json=args.json)
    if out["errors"]:
        sys.exit(EXIT_INVALID)


def cmd_doctor(args):
    """发布/换机/出问题时的自检：环境、数据、权限、备份、计划完整性。"""
    home = home_from(args)
    issues = []

    def add(level, code, message):
        issues.append({"level": level, "code": code, "message": message})

    py = "%d.%d.%d" % sys.version_info[:3]
    if sys.version_info < (3, 9):
        add("error", "python", "Python %s 低于 3.9，脚本不保证可用" % py)
    if not os.path.isdir(home):
        add("error", "home", "数据目录不存在：%s；先跑 coach.py init" % home)
        out = {"ok": False, "version": read_version(), "python": py, "home": home, "issues": issues}
        emit(out, human=lambda o: "技能版本 %s · Python %s\n[错误] 数据目录不存在：%s" % (
            o["version"], o["python"], o["home"]), as_json=args.json)
        sys.exit(EXIT_INVALID)
    for name in ("profile.json", "goals.json", "plan.json", "state.json", "log.jsonl"):
        if not os.path.exists(os.path.join(home, name)):
            add("error", "file", "缺少 %s；先跑 coach.py init 或 import 备份" % name)
    try:
        events = read_events(home)
    except SystemExit as e:
        add("error", "log", "log.jsonl 无法解析：%s" % e)
        events = []
    val = collect_validation(home)
    for e in val["errors"]:
        add("error", "validate", e)
    for w in val["warnings"]:
        add("warning", "validate", w)
    events = events or []
    last_ts = events[-1].get("ts") if events else None
    plan = load_json(os.path.join(home, "plan.json"), {})
    profile = load_json(os.path.join(home, "profile.json"), {})
    if not profile.get("onboarded_on"):
        add("warning", "onboarding", "还没完成建档（onboarded_on 为空）；先按 08 题组建档")
    # token 权限（仅服务档需要；不存在不算错）
    for name in ("token.txt", "token_read.txt"):
        p = os.path.join(home, name)
        if os.path.exists(p):
            try:
                mode = os.stat(p).st_mode & 0o777
                if mode & 0o077:
                    add("warning", "token", "%s 权限 %o 过宽，建议 chmod 600" % (name, mode))
            except OSError:
                pass
    # 备份新鲜度
    exports = os.path.join(home, "exports")
    backups = []
    if os.path.isdir(exports):
        for f in os.listdir(exports):
            if f.endswith(".json"):
                p = os.path.join(exports, f)
                backups.append((os.path.getmtime(p), f))
    if not backups:
        add("warning", "backup", "还没有导出备份；先跑 coach.py export --out backup.json")
    else:
        newest = max(backups)
        age_days = (dt.datetime.now().timestamp() - newest[0]) / 86400.0
        if age_days > 14:
            add("warning", "backup", "最近备份是 %.1f 天前（%s），建议现在导出一份" % (age_days, newest[1]))
    # 可选服务配置
    if not os.path.exists(os.path.join(home, "sources.json")):
        add("info", "sources", "未生成 sources.json；多来源检索用包内默认，可跑 sources.py init")
    # 磁盘
    try:
        free_mb = shutil.disk_usage(home).free / 1024.0 / 1024.0
        if free_mb < 50:
            add("warning", "disk", "可用空间仅 %.0f MB，导出/备份可能失败" % free_mb)
    except OSError:
        free_mb = None
    log_bytes = os.path.getsize(os.path.join(home, "log.jsonl")) if os.path.exists(os.path.join(home, "log.jsonl")) else 0
    out = {"ok": not any(x["level"] == "error" for x in issues), "version": read_version(),
           "python": py, "home": home, "events": len(events), "last_event": last_ts,
           "plan": {"version": plan.get("plan_version"), "days": len(plan.get("days", [])),
                    "exercises": sum(len(d.get("exercises", [])) for d in plan.get("days", [])),
                    "hash": (plan.get("hash") or "")[:12]},
           "log_kb": round(log_bytes / 1024.0, 1), "free_mb": round(free_mb) if free_mb else None,
           "backups": len(backups), "issues": issues}
    if args.json:
        emit(out, as_json=True)
    else:
        print("技能版本 %s · Python %s" % (out["version"], out["python"]))
        print("数据目录 %s" % home)
        print("事件 %d 条 · 最近 %s · 日志 %.1f KB · 计划 %s（%d 天/%d 动作）" % (
            out["events"], last_ts or "-", out["log_kb"], out["plan"]["version"],
            out["plan"]["days"], out["plan"]["exercises"]))
        for x in issues:
            print("[%s] %s" % ({"error": "错误", "warning": "警告", "info": "提示"}[x["level"]], x["message"]))
        print("结论：" + ("可用" if out["ok"] else "有错误，先修复再训练/发布"))
    if not out["ok"]:
        sys.exit(EXIT_INVALID)


def read_version():
    try:
        with open(os.path.join(SKILL_DIR, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "unknown"


def cmd_demo(args):
    """给测试/演示用的最小闭环（不写用户数据以外的内容）。"""
    args.demo = True
    cmd_init(args)


# ---------------------------------------------------------------- argparse

def build_parser():
    p = argparse.ArgumentParser(prog="coach.py", description="fitcoach-portable deterministic coach CLI")
    p.add_argument("--home", help="数据目录；默认 $FITCOACH_HOME 或 ./fitcoach-data")
    p.add_argument("--json", action="store_true", help="输出 JSON")

    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="初始化数据目录")
    s.add_argument("--demo", action="store_true", help="写入演示档与两天计划")
    s.set_defaults(func=cmd_init)

    for name in ("profile", "goals"):
        s = sub.add_parser(name, help="查看/修改 %s" % name)
        s.add_argument("action", choices=["get", "set"], nargs="?", default="get")
        s.add_argument("--set", action="append", help="key=value，可多次")
        s.set_defaults(func=cmd_profile if name == "profile" else cmd_goals)

    s = sub.add_parser("plan", help="计划导入/展示/差异")
    s.add_argument("action", choices=["show", "import", "diff", "next"])
    s.add_argument("--file")
    s.add_argument("--version")
    s.set_defaults(func=cmd_plan)

    s = sub.add_parser("log", help="追加事件")
    s.add_argument("action", choices=["add", "list", "import"])
    s.add_argument("kind", nargs="?", choices=["session", "set", "meal", "body", "recovery", "note"],
                   help="add 的事件类型；list 时作为过滤条件")
    s.add_argument("--set", action="append", help="key=value，可多次")
    s.add_argument("--items", help="营养条目：JSON 数组或文件路径")
    s.add_argument("--file", help="log import 的面板 payload")
    s.add_argument("--since")
    s.add_argument("--until")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--preview", action="store_true", help="只计算不写入，供用户确认")
    s.set_defaults(func=cmd_log)

    s = sub.add_parser("metrics", help="确定性指标")
    s.add_argument("what", choices=["targets", "trend", "rate", "e1rm", "volume", "brief", "report", "expenditure"])
    s.add_argument("--weight")
    s.add_argument("--height")
    s.add_argument("--age")
    s.add_argument("--sex")
    s.add_argument("--lean")
    s.add_argument("--sessions")
    s.add_argument("--goal")
    s.add_argument("--formula", choices=["auto", "mifflin", "katch"], default="auto")
    s.add_argument("--use-expenditure", action="store_true",
                   help="targets 用自适应能量消耗估算替代公式 TDEE（需数据充足）")
    s.add_argument("--exp-days", type=int, default=28, help="自适应估算窗口，默认 28 天")
    s.add_argument("--load")
    s.add_argument("--reps")
    s.add_argument("--days", type=int, default=7)
    s.add_argument("--end")
    s.set_defaults(func=cmd_metrics)

    s = sub.add_parser("proposal", help="计划修改提案流")
    s.add_argument("action", choices=["add", "list", "approve", "reject", "apply"])
    s.add_argument("--id")
    s.add_argument("--change")
    s.add_argument("--evidence", action="append")
    s.add_argument("--patch", help="JSON 文件，deep-merge 到计划 payload")
    s.add_argument("--note")
    s.set_defaults(func=cmd_proposal)

    s = sub.add_parser("state", help="跨会话状态")
    s.add_argument("action", choices=["get", "set"], nargs="?", default="get")
    s.add_argument("--set", action="append")
    s.set_defaults(func=cmd_state)

    s = sub.add_parser("export", help="导出整包")
    s.add_argument("--out")
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("import", help="导入整包")
    s.add_argument("--file")
    s.set_defaults(func=cmd_import)

    s = sub.add_parser("validate", help="校验数据与计划哈希")
    s.set_defaults(func=cmd_validate)

    s = sub.add_parser("doctor", help="环境/数据/权限/备份体检")
    s.set_defaults(func=cmd_doctor)
    for sp in sub.choices.values():
        sp.add_argument("--home", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
