#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可选 HTTP 层：用标准库复刻旧 hub 的 API，让面板 / 快捷指令零改接入。

不依赖 FastAPI / uvicorn / cloudflared。默认只监听 127.0.0.1；
需要公网时自行套隧道（cloudflared / frp / tailscale），本脚本不替你暴露端口。

  python3 scripts/serve.py --home ./fitcoach-data --port 8765
  curl -H "Authorization: Bearer $(cat fitcoach-data/token_read.txt)" http://127.0.0.1:8765/brief
"""
import argparse
import datetime as dt
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import coach  # noqa: E402

HOME = None
TOKENS = {"full": "", "read": ""}


def avg7(rows, key, lo, hi):
    vals = [float(r[key]) for r in rows if r.get(key) is not None and lo <= r.get("date", "") <= hi]
    return round(sum(vals) / len(vals), 2) if vals else None


def summary7(body, rec):
    today = dt.date.today()
    w0 = (today - dt.timedelta(days=6)).isoformat()
    p0 = (today - dt.timedelta(days=13)).isoformat()
    p1 = (today - dt.timedelta(days=7)).isoformat()
    out = {"window": [w0, today.isoformat()],
           "n7": len([b for b in body if b.get("date", "") >= w0]),
           "n7_prev": len([b for b in body if p0 <= b.get("date", "") <= p1])}
    for key in ("weight_kg", "bodyfat_pct", "muscle_kg", "bone_kg"):
        out[key + "_avg7"] = avg7(body, key, w0, today.isoformat())
        out[key + "_avg7_prev"] = avg7(body, key, p0, p1)
    out["sleep_h_avg7"] = avg7(rec, "sleep_h", w0, today.isoformat())
    out["resting_hr_avg7"] = avg7(rec, "resting_hr", w0, today.isoformat())
    out["latest_condition"] = body[0].get("measured_condition") if body else None
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "fitcoach-portable/1.0"

    def log_message(self, fmt, *args):
        pass

    # ---- helpers
    def auth(self, write=False):
        h = self.headers.get("Authorization", "")
        got = h[7:] if h.startswith("Bearer ") else ""
        if write:
            return bool(TOKENS["full"]) and got == TOKENS["full"]
        return got in (TOKENS["full"], TOKENS["read"]) and bool(got)

    def send(self, obj, code=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20 * 1024 * 1024:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def do_OPTIONS(self):
        self.send({}, 204)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/robots.txt":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"User-agent: *\nAllow: /\n")
            return
        if u.path == "/health":
            self.send({"ok": True, "ts": coach.now_iso()})
            return
        if not self.auth():
            self.send({"detail": "bad token"}, 401)
            return
        p = coach.project(coach.read_events(HOME))
        plan = coach.load_json(os.path.join(HOME, "plan.json"), coach.DEFAULT_PLAN)
        if u.path == "/plan/current":
            payload = {k: plan.get(k) for k in ("phase", "phase_title", "weight_semantics", "nutrition",
                                                "days", "notes", "source", "effective_from")}
            self.send({"plan_version": plan.get("plan_version"), "hash": plan.get("hash"),
                       "effective_from": plan.get("effective_from"), "payload": payload})
        elif u.path == "/metrics":
            days = int(q.get("days", 90))
            cutoff = (dt.date.today() - dt.timedelta(days=days - 1)).isoformat()
            body = sorted([b for b in p["body"].values() if b.get("date", "") >= cutoff],
                          key=lambda x: x.get("date"), reverse=True)
            rec = sorted([r for r in p["recovery"].values() if r.get("date", "") >= cutoff],
                         key=lambda x: x.get("date"), reverse=True)
            self.send({"body": body, "recovery": rec, "summary": summary7(body, rec)})
        elif u.path == "/nutrition/summary":
            self.send(self._nut(p, int(q.get("days", 14))))
        elif u.path == "/brief":
            profile = coach.load_json(os.path.join(HOME, "profile.json"), coach.DEFAULT_PROFILE)
            goals = coach.load_json(os.path.join(HOME, "goals.json"), coach.DEFAULT_GOALS)
            self.send(coach.build_brief(HOME, p, profile, goals, plan))
        elif u.path == "/history":
            self.send(self._history(p, plan, q))
        elif u.path == "/backup":
            self.send(self._bundle())
        else:
            self.send({"detail": "not found"}, 404)

    def _nut(self, p, days):
        return coach.nutrition_summary(p, days)

    def _history(self, p, plan, q):
        lookup = coach.plan_exercise_lookup(plan)
        days = int(q.get("days", 180))
        cutoff = (dt.date.today() - dt.timedelta(days=days - 1)).isoformat()
        groups = {}
        for key, st in p["sets"].items():
            if st.get("date", "") < cutoff or st.get("done") is False:
                continue
            if q.get("day_id") and st.get("day_id") != q["day_id"]:
                continue
            if q.get("ex_idx") and int(st.get("ex_idx") or 0) != int(q["ex_idx"]):
                continue
            g = groups.setdefault((st.get("day_id"), int(st.get("ex_idx") or 0)),
                                  {"day_id": st.get("day_id"), "ex_idx": int(st.get("ex_idx") or 0),
                                   "sessions": {}})
            se = g["sessions"].setdefault(st.get("date"), {"date": st.get("date"), "sets": []})
            e1 = round(float(st["weight_kg"]) * (1 + float(st["reps_done"]) / 30.0), 1) \
                if st.get("weight_kg") and st.get("reps_done") else None
            se["sets"].append({"set_idx": st.get("set_idx"), "weight_kg": st.get("weight_kg"),
                               "reps": st.get("reps"), "reps_done": st.get("reps_done"),
                               "rir": st.get("rir"), "set_type": st.get("set_type"), "e1rm": e1})
        out = []
        for g in groups.values():
            ses, pr, pr_date = [], None, None
            for d in sorted(g["sessions"], reverse=True):
                se = g["sessions"][d]
                work = [x for x in se["sets"] if x.get("set_type") != "warm" and x.get("weight_kg")]
                se["top_weight"] = max([x["weight_kg"] for x in work], default=None)
                e1s = [x["e1rm"] for x in se["sets"] if x["e1rm"]]
                se["e1rm"] = max(e1s) if e1s else None
                if se["e1rm"] and (pr is None or se["e1rm"] > pr):
                    pr, pr_date = se["e1rm"], d
                ses.append(se)
            name = (lookup.get((g["day_id"], g["ex_idx"])) or {}).get("n", "")
            out.append({"day_id": g["day_id"], "ex_idx": g["ex_idx"], "exercise": name, "sessions": ses,
                        "pr_e1rm": pr, "pr_date": pr_date, "last_date": ses[0]["date"] if ses else None})
        return {"groups": out}

    def _bundle(self):
        return {"schema": "fitcoach-bundle", "version": 2, "exported_at": coach.now_iso(),
                "profile": coach.load_json(os.path.join(HOME, "profile.json"), {}),
                "goals": coach.load_json(os.path.join(HOME, "goals.json"), {}),
                "plan": coach.load_json(os.path.join(HOME, "plan.json"), {}),
                "state": coach.load_json(os.path.join(HOME, "state.json"), {}),
                "events": coach.read_events(HOME)}

    def do_POST(self):
        u = urlparse(self.path)
        if not self.auth(write=True):
            self.send({"detail": "bad token"}, 401)
            return
        try:
            b = self.body()
        except Exception as e:
            self.send({"detail": "bad json: %s" % e}, 400)
            return
        if u.path == "/sessions":
            before = {(k[0], k[1], k[2], k[3]) for k in coach.project(coach.read_events(HOME))["sets"]}
            ns = nk = nu = 0
            for s in b.get("sessions", []):
                data = {"session_id": s.get("session_id"), "date": s.get("date"), "day_id": s.get("day_id"),
                        "plan_version": s.get("plan_version"), "source": s.get("source", "panel"),
                        "notes": s.get("notes") or "", "started_at": s.get("started_at"),
                        "finished_at": s.get("finished_at")}
                coach.append_event(HOME, "session", data, ts=s.get("started_at") or coach.now_iso())
                ns += 1
            iid = coach.uid("ing-panel-", {"ts": coach.now_iso(), "n": len(b.get("sets", []))})
            for t in b.get("sets", []):
                key = (t.get("session_id"), t.get("day_id"), int(t.get("ex_idx") or 0), int(t.get("set_idx") or 0))
                data = {"session_id": key[0], "date": t.get("date") or (str(t.get("ts") or "")[:10]),
                        "day_id": key[1], "ex_idx": key[2], "set_idx": key[3], "exercise": t.get("exercise", ""),
                        "weight_kg": t.get("weight_kg"), "reps": t.get("reps"),
                        "reps_done": t.get("reps_done"), "rir": t.get("rir"), "rpe": t.get("rpe"),
                        "set_type": t.get("set_type") or "work", "done": bool(t.get("done", True))}
                coach.append_event(HOME, "set", data, ts=t.get("ts") or coach.now_iso(), dedupe=False)
                if key in before:
                    nu += 1
                else:
                    nk += 1
            self.send({"ok": True, "ingest_id": iid, "sessions_new": ns, "sets_new": nk, "sets_updated": nu})
        elif u.path == "/body_metrics":
            rows = b.get("rows", [])
            for r in rows:
                d = {k: r.get(k) for k in ("date", "source", "weight_kg", "bodyfat_pct", "muscle_kg", "bone_kg",
                                           "visceral_fat", "bmi", "water_pct", "protein_pct", "lean_kg",
                                           "measured_condition", "confidence")}
                d["source"] = d.get("source") or "manual"
                if r.get("raw"):
                    d["raw"] = r["raw"]
                coach.append_event(HOME, "body", d, ts=r.get("ts") or coach.now_iso(), dedupe=False)
            self.send({"ok": True, "rows_new": len(rows)})
        elif u.path == "/recovery":
            rows = b.get("rows", [])
            for r in rows:
                d = {k: r.get(k) for k in ("date", "source", "sleep_score", "sleep_h", "deep_h", "rem_h",
                                           "resting_hr", "stress", "hrv_ms", "spo2_pct", "confidence")}
                d["source"] = d.get("source") or "manual"
                if r.get("workout"):
                    d["workout"] = r["workout"]
                coach.append_event(HOME, "recovery", d, ts=str(r.get("date")) + "T07:00:00+08:00", dedupe=False)
            self.send({"ok": True, "rows_new": len(rows)})
        elif u.path == "/nutrition":
            rows = b.get("rows", [])
            for r in rows:
                d = {"meal_id": r.get("meal_id"), "date": r.get("date"), "meal_type": r.get("meal_type"),
                     "source": r.get("source"), "media_ref": r.get("media_ref") or "",
                     "items": r.get("items") or [], "kcal": r.get("kcal"), "protein_g": r.get("p"),
                     "carb_g": r.get("c"), "fat_g": r.get("f"), "fiber_g": r.get("fib"),
                     "confidence": r.get("confidence"), "note": r.get("note") or ""}
                coach.append_event(HOME, "meal", d, ts=r.get("ts") or coach.now_iso(), dedupe=False)
            self.send({"ok": True, "meals": len(rows)})
        elif u.path == "/export":
            name = "export-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
            coach.dump_json(os.path.join(HOME, "exports", name), b)
            self.send({"ok": True, "file": name})
        else:
            self.send({"detail": "not found"}, 404)


def main():
    global HOME, TOKENS
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=os.environ.get("FITCOACH_HOME") or os.path.join(os.getcwd(), "fitcoach-data"))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--token-file")
    ap.add_argument("--read-token-file")
    args = ap.parse_args()
    HOME = coach.ensure_home(args.home)
    tf = args.token_file or os.path.join(HOME, "token.txt")
    rf = args.read_token_file or os.path.join(HOME, "token_read.txt")
    TOKENS["full"] = open(tf, encoding="utf-8").read().strip() if os.path.exists(tf) else ""
    TOKENS["read"] = open(rf, encoding="utf-8").read().strip() if os.path.exists(rf) else ""
    if not TOKENS["full"]:
        sys.exit("缺少全权 token：%s（先跑 coach.py init）" % tf)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print("fitcoach serve on http://%s:%d  home=%s" % (args.host, args.port, HOME), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
