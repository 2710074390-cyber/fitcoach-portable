#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把旧 hub.db（SQLite）一次性迁移为便携技能的数据目录。

只读旧库，不修改、不删除；输出 fitcoach-data/（profile/goals/plan/state/log.jsonl）。
可重复执行：同一事件 id 不会重复写入。

用法：
  python3 scripts/migrate.py --db /path/hub.db --home /path/fitcoach-data [--dry-run]
"""
import argparse
import datetime as dt
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import coach  # noqa: E402


def parse_json(v, default=None):
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except Exception:
        return default


def read_rows(db, table):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute("SELECT * FROM %s" % table)]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--home", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(args.db):
        sys.exit("找不到 hub.db: %s" % args.db)
    home = coach.ensure_home(args.home)
    plan_path = os.path.join(home, "plan.json")
    state_path = os.path.join(home, "state.json")
    log_path = os.path.join(home, "log.jsonl")

    existing = set()
    if os.path.exists(log_path):
        for e in coach.read_events(home):
            existing.add(e.get("id"))

    stats = {"plan": 0, "session": 0, "set": 0, "body": 0, "recovery": 0,
             "meal": 0, "proposal": 0, "skipped": 0}

    def add(etype, data, ts=None):
        ts = ts or coach.now_iso()
        eid = coach.uid("evt-", {"ts": ts, "type": etype, "data": data})
        if eid in existing:
            stats["skipped"] += 1
            return
        if not args.dry_run:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"v": 1, "id": eid, "ts": ts, "type": etype,
                                    "data": data}, ensure_ascii=False, sort_keys=True) + "\n")
        existing.add(eid)
        stats[etype] = stats.get(etype, 0) + 1

    # ---- 计划
    plans = read_rows(args.db, "plan")
    if plans:
        latest = sorted(plans, key=lambda r: r.get("created_at") or "")[-1]
        payload = parse_json(latest.get("payload"), {}) or {}
        version = latest.get("plan_version") or payload.get("plan_version") or "1.0"
        norm = coach.normalize_plan(payload, version, source="migrated hub.db")
        # 保留原计划里的额外字段
        for k in ("note", "rpe", "extracted_at"):
            if payload.get(k):
                norm[k] = payload[k]
        built = coach.build_plan(norm, version)
        stats["plan"] = 1
        if not args.dry_run:
            coach.dump_json(plan_path, built)
            st = coach.load_json(state_path, {})
            st.update({"plan_version": version, "phase": norm.get("phase", st.get("phase")),
                       "updated_at": coach.now_iso()})
            coach.dump_json(state_path, st)

    # ---- 会话 & 组
    sessions = {s["session_id"]: s for s in read_rows(args.db, "session")}
    plan = coach.load_json(plan_path, coach.DEFAULT_PLAN)
    lookup = coach.plan_exercise_lookup(plan)
    for sid, s in sessions.items():
        add("session", {"session_id": sid, "date": s.get("date"), "day_id": s.get("day_id"),
                        "plan_version": s.get("plan_version"), "source": s.get("source", "panel"),
                        "notes": s.get("notes") or "",
                        "started_at": s.get("started_at"), "finished_at": s.get("finished_at")},
            ts=s.get("started_at") or (str(s.get("date")) + "T12:00:00+08:00"))
    for r in read_rows(args.db, "set_log"):
        s = sessions.get(r.get("session_id"), {})
        ex = lookup.get((r.get("day_id"), int(r.get("ex_idx") or 0)), {})
        add("set", {"session_id": r.get("session_id"), "date": s.get("date") or (str(r.get("ts"))[:10]),
                    "day_id": r.get("day_id"), "ex_idx": int(r.get("ex_idx") or 0),
                    "set_idx": int(r.get("set_idx") or 0), "exercise": ex.get("n", ""),
                    "weight_kg": r.get("weight_kg"), "reps": r.get("reps"),
                    "reps_done": r.get("reps_done"), "rir": r.get("rir"), "rpe": r.get("rpe"),
                    "set_type": r.get("set_type") or "work",
                    "done": bool(r.get("done", 1))},
            ts=r.get("ts") or (str(s.get("date")) + "T12:00:00+08:00"))

    # ---- 体成分 / 恢复
    for r in read_rows(args.db, "body_metrics"):
        d = {k: r.get(k) for k in ("date", "source", "weight_kg", "bodyfat_pct", "muscle_kg", "bone_kg",
                                   "visceral_fat", "bmi", "water_pct", "protein_pct", "lean_kg",
                                   "measured_condition", "confidence")}
        d["source"] = d.get("source") or "manual"
        raw = parse_json(r.get("raw_json"), None)
        if raw:
            d["raw"] = raw
        add("body", d, ts=r.get("ts"))
    for r in read_rows(args.db, "recovery"):
        d = {k: r.get(k) for k in ("date", "source", "sleep_score", "sleep_h", "deep_h", "rem_h",
                                   "resting_hr", "stress", "hrv_ms", "spo2_pct", "confidence")}
        d["source"] = d.get("source") or "manual"
        w = parse_json(r.get("workout_json"), None)
        if w:
            d["workout"] = w
        add("recovery", d, ts=str(r.get("date")) + "T07:00:00+08:00")

    # ---- 饮食
    for r in read_rows(args.db, "meals"):
        items = parse_json(r.get("items_json"), []) or []
        add("meal", {"meal_id": r.get("meal_id"), "date": r.get("date"), "meal_type": r.get("meal_type"),
                     "source": r.get("source", "photo"), "media_ref": r.get("media_ref") or "",
                     "items": items, "kcal": r.get("kcal"), "protein_g": r.get("protein_g"),
                     "carb_g": r.get("carb_g"), "fat_g": r.get("fat_g"), "fiber_g": r.get("fiber_g"),
                     "confidence": r.get("confidence"), "note": r.get("note") or ""},
            ts=r.get("ts") or (str(r.get("date")) + "T12:00:00+08:00"))

    # ---- 档案：旧库没有 profile 表，用最新体成分补能确定的部分
    if not args.dry_run:
        bodies = sorted(read_rows(args.db, "body_metrics"), key=lambda r: (r.get("date") or "", r.get("ts") or ""))
        if bodies:
            prof = coach.load_json(os.path.join(home, "profile.json"), coach.DEFAULT_PROFILE)
            latest = bodies[-1]
            if not prof.get("weight_kg") and latest.get("weight_kg"):
                prof["weight_kg"] = latest["weight_kg"]
            if not prof.get("lean_kg") and latest.get("lean_kg"):
                prof["lean_kg"] = latest["lean_kg"]
            prof["profile_source"] = "migrated from body_metrics %s" % latest.get("date")
            coach.dump_json(os.path.join(home, "profile.json"), prof)

    # ---- 教练状态
    state_rows = {r["key"]: r["value"] for r in read_rows(args.db, "coach_state")}
    if state_rows and not args.dry_run:
        st = coach.load_json(state_path, {})
        for k in ("week_no", "phase", "last_note"):
            if k in state_rows:
                v = state_rows[k]
                if k == "week_no" and str(v).isdigit():
                    st[k] = int(v)
                elif k == "phase" and str(v) not in ("bulk", "cut", "maintain", "recomp"):
                    st["phase_label"] = v
                else:
                    st[k] = v
        st["updated_at"] = coach.now_iso()
        coach.dump_json(state_path, st)

    # ---- 历史提案
    for r in read_rows(args.db, "coach_review"):
        proposals = parse_json(r.get("proposals"), []) or []
        applied = r.get("applied_plan_version")
        for i, p in enumerate(proposals):
            if not isinstance(p, dict):
                continue
            pid = "pr-legacy-%s-%d" % (r.get("review_id"), i)
            change = p.get("change") or p.get("title") or str(p)
            add("proposal", {"id": pid, "date": r.get("date"), "change": change,
                             "evidence": p.get("evidence") or [], "patch": None,
                             "status": p.get("status", "pending")},
                ts=str(r.get("date")) + "T20:00:00+08:00")
            if applied and p.get("status") == "approved":
                add("proposal_decision", {"id": pid, "decision": "applied",
                                          "note": "旧库已并入 %s" % applied},
                    ts=str(r.get("date")) + "T20:05:00+08:00")

    print(json.dumps({"ok": True, "dry_run": args.dry_run, "home": home,
                      "db": args.db, "stats": stats},
                     ensure_ascii=False, indent=1))
    if not args.dry_run:
        print("下一步：%s --home %s validate" % (os.path.join(os.path.dirname(__file__), "coach.py"), home),
              file=sys.stderr)


if __name__ == "__main__":
    main()
