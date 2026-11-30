#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端自检：在临时目录跑完整闭环，不碰真实用户数据。

  python3 scripts/selftest.py
"""
import json
import hashlib
import http.server
import os
import shutil
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
COACH = os.path.join(HERE, "coach.py")
MIGRATE = os.path.join(HERE, "migrate.py")
SERVE = os.path.join(HERE, "serve.py")
SOURCES = os.path.join(HERE, "sources.py")
UPDATE = os.path.join(HERE, "update.py")
PY = sys.executable
TODAY = time.strftime("%Y-%m-%d")

results = []


def run(*args, expect=0, home=None):
    cmd = [PY, COACH] + (["--home", home] if home else []) + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != expect:
        raise AssertionError("命令失败(%d): %s\n%s\n%s" % (p.returncode, " ".join(cmd), p.stdout, p.stderr))
    return p.stdout


def jrun(*args, home=None, expect=0):
    out = run(*args, "--json", home=home, expect=expect)
    return json.loads(out)


def check(name, fn):
    try:
        fn()
        results.append((name, True, ""))
        print("PASS  " + name)
    except Exception as e:
        results.append((name, False, str(e)))
        print("FAIL  " + name + " :: " + str(e))


def main():
    root = tempfile.mkdtemp(prefix="fitcoach-selftest-")
    home = os.path.join(root, "data")
    home2 = os.path.join(root, "data2")

    def t_init():
        out = run("init", "--demo", home=home)
        assert os.path.exists(os.path.join(home, "log.jsonl"))
        prof = jrun("profile", "get", home=home)
        assert prof["sex"] == "m" and prof["weight_kg"] == 75

    def t_profile():
        jrun("profile", "set", "--set", "height_cm=178", "--set", "weight_kg=75", home=home)
        jrun("goals", "set", "--set", "phase=bulk", "--set", "weekly_sessions=4", home=home)
        p = jrun("profile", "get", home=home)
        assert p["height_cm"] == 178

    def t_targets():
        t = jrun("metrics", "targets", home=home)
        assert t["bmr"] > 1500 and t["tdee"] > t["bmr"]
        assert t["target_kcal"] > t["tdee"]
        assert t["protein_g"] > 100 and t["carbs_g"] > 0
        assert t["expected_kg_per_week"] > 0
        jrun("profile", "set", "--set", "lean_kg=60", home=home)
        auto = jrun("metrics", "targets", home=home)
        assert auto["method"] == "katch-mcardle", auto["method"]
        mif = jrun("metrics", "targets", "--formula", "mifflin", home=home)
        assert mif["method"] == "mifflin-st-jeor" and mif["bmr"] > auto["bmr"], mif

    def t_next():
        n = jrun("plan", "next", home=home)
        assert n["day"]["id"] == "a"
        assert len(n["exercises"]) == 3
        assert n["exercises"][0]["suggested_kg"] == 60, n["exercises"][0]
        assert "计划起始重量" in n["exercises"][0]["note"], n["exercises"][0]

    def t_log_and_volume():
        run("log", "add", "set", "--set", "session_id=s1", "--set", "date=" + TODAY,
            "--set", "day_id=a", "--set", "ex_idx=0", "--set", "set_idx=0",
            "--set", "weight_kg=100", "--set", "reps=5", "--set", "reps_done=5",
            "--set", "rir=2", home=home)
        run("log", "add", "set", "--set", "session_id=s1", "--set", "date=" + TODAY,
            "--set", "day_id=a", "--set", "ex_idx=1", "--set", "set_idx=0",
            "--set", "weight_kg=80", "--set", "reps=5", "--set", "reps_done=5",
            "--set", "rir=1", home=home)
        v = jrun("metrics", "volume", "--days", "7", home=home)
        quads = [r for r in v["rows"] if r["muscle"] == "quads"][0]
        chest = [r for r in v["rows"] if r["muscle"] == "chest"][0]
        assert quads["direct"] == 1.0, quads
        assert chest["direct"] == 1.0, chest
        assert v["note"].startswith("direct")

    def t_verify_and_correction():
        # 同键覆盖：重量 100 → 95，投影只认最后一条
        run("log", "add", "set", "--set", "session_id=s1", "--set", "date=" + TODAY,
            "--set", "day_id=a", "--set", "ex_idx=0", "--set", "set_idx=0",
            "--set", "weight_kg=95", "--set", "reps=5", "--set", "reps_done=5",
            "--set", "rir=2", home=home)
        hist = jrun("log", "list", "set", home=home)
        assert len(hist) >= 2
        brief = jrun("metrics", "brief", home=home)
        assert brief["training_7d"]["work_sets"] >= 2

    def t_body_and_rate():
        # 以今天为基准，28 天、每周 +0.3kg，落在增肌 0.1–0.6 带内
        import datetime as dt
        base = dt.date.today()
        for i in range(28, -1, -2):
            d = (base - dt.timedelta(days=i)).isoformat()
            w = 75 + (28 - i) / 7 * 0.3
            run("log", "add", "body", "--set", "date=" + d, "--set", "weight_kg=%.1f" % w, home=home)
        r = jrun("metrics", "rate", home=home)
        assert r["verdict"] == "ok", r
        assert abs(r["kg_per_week"] - 0.3) < 0.02, r
        tr = jrun("metrics", "trend", home=home)
        assert abs(tr["delta7"] - 0.3) < 0.1, tr

    def t_meal():
        items = json.dumps([{"name": "米饭", "grams": 200}, {"name": "鸡胸肉", "grams": 150},
                            {"name": "西兰花", "grams": 100}], ensure_ascii=False)
        pre = jrun("log", "add", "meal", "--preview", "--set", "date=" + TODAY,
                   "--set", "meal_type=lunch", "--items", items, home=home)
        assert pre["preview"] is True and pre["would_log"]["data"]["kcal"] > 400
        data = pre["would_log"]["data"]
        for ikey, tkey in (("kcal", "kcal"), ("p", "protein_g"), ("c", "carb_g"),
                           ("f", "fat_g"), ("fib", "fiber_g")):
            assert abs(sum((x.get(ikey) or 0) for x in data["items"]) - data[tkey]) < 0.11, (ikey, data)
        run("log", "add", "meal", "--set", "date=" + TODAY, "--set", "meal_type=lunch",
            "--items", items, home=home)
        b = jrun("metrics", "brief", home=home)
        assert b["nutrition_7d"]["days_logged"] == 1
        assert b["nutrition_7d"]["avg"]["kcal"] > 400

    def t_expenditure():
        exp_home = os.path.join(root, "exp-home")
        run("init", home=exp_home)
        jrun("profile", "set", "--set", "height_cm=178", "--set", "weight_kg=75",
             "--set", "birth_year=2001", home=exp_home)
        jrun("goals", "set", "--set", "phase=maintain", "--set", "weekly_sessions=4", home=exp_home)
        import datetime as dt
        base = dt.date.today()
        for i in range(0, 29, 2):
            d = (base - dt.timedelta(days=28 - i)).isoformat()
            w = 75 + i / 7 * 0.3
            run("log", "add", "body", "--set", "date=" + d, "--set", "weight_kg=%.1f" % w, home=exp_home)
        meal = json.dumps([{"name": "测试餐", "grams": 600, "kcal": 2800,
                            "p": 180, "c": 360, "f": 70}], ensure_ascii=False)
        for i in range(28):
            d = (base - dt.timedelta(days=27 - i)).isoformat()
            run("log", "add", "meal", "--set", "date=" + d, "--set", "meal_type=lunch",
                "--items", meal, home=exp_home)
        e = jrun("metrics", "expenditure", "--exp-days", "28", home=exp_home)
        assert e["usable"] is True, e
        assert abs(e["estimated_tdee_kcal"] - 2470) <= 80, e
        assert e["weight_slope_kg_per_week"] > 0.25, e
        t = jrun("metrics", "targets", "--use-expenditure", "--exp-days", "28", home=exp_home)
        assert t["tdee_source"] == "adaptive_expenditure", t
        assert abs(t["tdee"] - e["estimated_tdee_kcal"]) <= 2, (t["tdee"], e["estimated_tdee_kcal"])
        empty = os.path.join(root, "exp-empty")
        run("init", home=empty)
        p = subprocess.run([PY, COACH, "--home", empty, "--json", "metrics", "expenditure"],
                           capture_output=True, text=True)
        assert p.returncode == 2, p.stdout

    def t_meal_invariant():
        bad = os.path.join(root, "bad-meal")
        run("init", "--demo", home=bad)
        items = json.dumps([{"name": "米饭", "grams": 200, "kcal": 233,
                             "p": 5.2, "c": 51.8, "f": 0.6}], ensure_ascii=False)
        run("log", "add", "meal", "--set", "date=" + TODAY, "--set", "meal_type=lunch",
            "--items", items, home=bad)
        path = os.path.join(bad, "log.jsonl")
        bad_event = {"v": 1, "id": "evt-badmeal0001", "ts": TODAY + "T12:00:00+08:00", "type": "meal",
                     "data": {"meal_id": TODAY + "-lunch", "date": TODAY, "meal_type": "lunch",
                              "items": [{"name": "米饭", "grams": 200, "kcal": 233, "p": 5.2,
                                         "c": 51.8, "f": 0.6}],
                              "kcal": 999, "protein_g": 5.2, "carb_g": 51.8, "fat_g": 0.6}}
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(bad_event, ensure_ascii=False) + "\n")
        out = run("validate", home=bad, expect=1)
        assert "合计" in out and "999" in out, out

    def t_doctor_and_schema():
        os.makedirs(os.path.join(home, "exports"), exist_ok=True)
        jrun("export", "--out", os.path.join(home, "exports", "backup-doctor.json"), home=home)
        d = jrun("doctor", home=home)
        assert d["ok"] is True and d["version"] != "unknown", d
        assert d["events"] >= 1 and d["plan"]["days"] == 2, d
        import glob
        for path in glob.glob(os.path.join(SKILL_DIR, "schema", "*.json")):
            with open(path, encoding="utf-8") as f:
                assert json.load(f)["$schema"], path

    def t_ios_watch():
        import datetime as dt
        d = dt.date.today().isoformat()
        run("log", "add", "session", "--set", "date=" + d, "--set", "day_id=a",
            "--set", "source=apple_watch", "--set", "workout_type=力量训练",
            "--set", "duration_min=68", "--set", "active_kcal=320", "--set", "avg_hr=128",
            "--set", "max_hr=165", "--set", "source_detail=Apple Watch Series 9", home=home)
        run("log", "add", "recovery", "--set", "date=" + d, "--set", "source=apple_watch",
            "--set", "sleep_h=7.2", "--set", "resting_hr=55", "--set", "steps=8200",
            "--set", "active_kcal=310", "--set", "exercise_min=35", "--set", "stand_h=11",
            "--set", "sleep_start=23:40", "--set", "sleep_end=06:55", home=home)
        run("log", "add", "body", "--set", "date=" + d, "--set", "source=apple_health",
            "--set", "weight_kg=70.2", "--set", "measured_condition=晨起空腹", home=home)
        b = jrun("metrics", "brief", home=home)
        assert b["wearable_7d"]["sessions"] >= 1, b["wearable_7d"]
        assert b["wearable_7d"]["active_kcal_total"] >= 320, b["wearable_7d"]
        assert b["recovery_7d"]["steps_avg"] >= 8000, b["recovery_7d"]
        rec = b["recovery_7d"]["latest"]
        assert rec["date"] == d and rec["steps"] == 8200, rec
        run("validate", home=home)

    def t_android_health():
        import datetime as dt
        d = dt.date.today().isoformat()
        run("log", "add", "session", "--set", "date=" + d, "--set", "day_id=b",
            "--set", "source=android_watch", "--set", "workout_type=力量训练",
            "--set", "duration_min=62", "--set", "active_kcal=280", "--set", "avg_hr=126",
            "--set", "max_hr=158", "--set", "source_detail=华为运动健康", home=home)
        run("log", "add", "recovery", "--set", "date=" + d, "--set", "source=android_watch",
            "--set", "sleep_h=7.0", "--set", "resting_hr=56", "--set", "steps=8500",
            "--set", "active_kcal=290", "--set", "exercise_min=32", "--set", "stand_count=9",
            "--set", "mvpa_min=25", home=home)
        b = jrun("metrics", "brief", home=home)
        assert b["wearable_7d"]["sessions"] >= 2, b["wearable_7d"]
        assert b["wearable_7d"]["active_kcal_total"] >= 600, b["wearable_7d"]
        assert b["recovery_7d"]["steps_avg"] >= 8000, b["recovery_7d"]
        rec = b["recovery_7d"]["latest"]
        assert rec["source"] == "android_watch" and rec["stand_count"] == 9, rec
        run("validate", home=home)

    def t_panel_import():
        import datetime as dt
        d = dt.date.today().isoformat()
        payload = {
            "sessions": [{"session_id": d + "-panel", "date": d, "day_id": "panel", "plan_version": "1.0",
                          "source": "panel", "duration_min": 52, "started_at": d + "T18:00:00+08:00",
                          "finished_at": d + "T18:52:00+08:00", "notes": "面板导入测试"}],
            "sets": [{"session_id": d + "-panel", "date": d, "day_id": "panel", "ex_idx": 0, "set_idx": 0,
                      "exercise": "杠铃深蹲", "weight_kg": 100, "reps": "5", "reps_done": 5, "rir": 2,
                      "set_type": "work", "done": True}],
            "body": [{"date": d, "source": "panel", "weight_kg": 75.3,
                      "measured_condition": "晨起空腹"}],
            "recovery": [{"date": d, "source": "panel", "sleep_h": 7.4, "resting_hr": 54,
                          "steps": 8600, "stand_count": 10}],
        }
        path = os.path.join(root, "panel-payload.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        out = jrun("log", "import", "--file", path, home=home)
        assert out["sessions"] == 1 and out["sets"] == 1, out
        assert out["body"] == 1 and out["recovery"] == 1, out
        b = jrun("metrics", "brief", home=home)
        assert b["body_28d"]["latest"]["kg"] == 75.3, b["body_28d"]
        assert b["recovery_7d"]["latest"]["source"] == "panel", b["recovery_7d"]
        assert b["training_7d"]["work_sets"] >= 1, b["training_7d"]

    def t_sources_plan():
        p = subprocess.run([PY, SOURCES, "--home", home, "--json", "catalog"],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        cat = json.loads(p.stdout)
        assert cat["ok"] is True and len(cat["adapters"]) >= 10, cat
        assert any(a["id"] == "pubmed" for a in cat["adapters"]), cat
        p = subprocess.run([PY, SOURCES, "--home", home, "--json", "plan",
                            "--topic", "蛋白粉对肾脏有没有负担"], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        d = json.loads(p.stdout)
        assert d["kind"] == "supplement", d
        assert d["minimum_independent_sources"] == 2, d
        assert any(q["adapter"] == "pubmed" and q["required"] for q in d["queries"]), d
        assert any("whey protein" in q["query"] for q in d["queries"]), d
        p = subprocess.run([PY, SOURCES, "--home", home, "--json", "plan",
                            "--topic", "华为手表睡眠截图"], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        d = json.loads(p.stdout)
        assert d["kind"] == "device", d
        assert d["minimum_independent_sources"] == 1, d
        p = subprocess.run([PY, SOURCES, "--home", home, "--json", "plan",
                            "--topic", "深蹲动作要领", "--kind", "training"], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        d = json.loads(p.stdout)
        wger = [q for q in d["queries"] if q["adapter"] == "wger"][0]
        assert "exercise-translation" in wger["url"], wger

    def t_sources_config_record():
        src_home = os.path.join(root, "sources-home")
        p = subprocess.run([PY, SOURCES, "--home", src_home, "--json", "init"],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        assert os.path.exists(os.path.join(src_home, "sources.json"))
        p = subprocess.run([PY, SOURCES, "--home", src_home, "--json", "init"],
                           capture_output=True, text=True)
        assert json.loads(p.stdout)["created"] is False, p.stdout
        p = subprocess.run([PY, SOURCES, "--home", src_home, "--json", "check"],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        d = json.loads(p.stdout)
        assert d["ok"] is True and "summary" in d, d
        pubmed = [a for a in d["adapters"] if a["id"] == "pubmed"][0]
        assert pubmed["status"] == "ready", pubmed
        p = subprocess.run([PY, SOURCES, "--home", src_home, "--json", "record",
                            "--set", "question=蛋白粉与肾脏",
                            "--set", "source=NIH ODS",
                            "--set", "level=B",
                            "--set", "takeaway=健康人群适量蛋白无明确肾损伤证据",
                            "--set", "url=https://ods.od.nih.gov/"], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        rec = json.loads(p.stdout)["record"]
        assert rec["level"] == "B" and rec["url"].startswith("https://"), rec
        p = subprocess.run([PY, SOURCES, "--home", src_home, "--json", "list"],
                           capture_output=True, text=True)
        assert json.loads(p.stdout)["count"] == 1, p.stdout
        p = subprocess.run([PY, SOURCES, "--home", src_home, "--json", "record",
                            "--set", "question=坏级别",
                            "--set", "source=x",
                            "--set", "level=X",
                            "--set", "takeaway=x"], capture_output=True, text=True)
        assert p.returncode == 2, p.returncode

    def t_update_check_and_apply():
        mock = os.path.join(root, "update-mock")
        web = os.path.join(mock, "web")
        os.makedirs(os.path.join(web, "repos", "test", "fitcoach", "releases"), exist_ok=True)
        stage_root = os.path.join(mock, "stage")
        stage = os.path.join(stage_root, "fitcoach-portable-9.9.9")
        os.makedirs(os.path.join(stage, "scripts"), exist_ok=True)
        with open(os.path.join(stage, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: fitcoach-portable\ndisplay_name: test\ndescription: test\n---\n")
        with open(os.path.join(stage, "VERSION"), "w", encoding="utf-8") as f:
            f.write("9.9.9\n")
        with open(os.path.join(stage, "scripts", "coach.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        zip_path = os.path.join(web, "fitcoach-portable-9.9.9.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for dirpath, _, filenames in os.walk(stage_root):
                for name in filenames:
                    absolute = os.path.join(dirpath, name)
                    rel = os.path.relpath(absolute, stage_root)
                    z.write(absolute, rel)
        good_sha = hashlib.sha256(open(zip_path, "rb").read()).hexdigest()
        sums_path = os.path.join(web, "SHA256SUMS")
        with open(sums_path, "w", encoding="utf-8") as f:
            f.write(good_sha + "  fitcoach-portable-9.9.9.zip\n")

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=web, **kwargs)

            def log_message(self, *args):
                pass

        httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        state_dir = os.path.join(root, "update-state")
        env = dict(os.environ, FITCOACH_UPDATE_DIR=state_dir)
        base = "http://127.0.0.1:%d" % port
        try:
            release = {
                "tag_name": "v9.9.9",
                "name": "test release",
                "body": "test notes",
                "html_url": "https://example.com/release",
                "published_at": "2026-11-30T00:00:00Z",
                "prerelease": False,
                "assets": [
                    {"name": "fitcoach-portable-9.9.9.zip", "size": os.path.getsize(zip_path),
                     "browser_download_url": base + "/fitcoach-portable-9.9.9.zip"},
                    {"name": "SHA256SUMS", "size": os.path.getsize(sums_path),
                     "browser_download_url": base + "/SHA256SUMS"},
                ],
            }
            with open(os.path.join(web, "repos", "test", "fitcoach", "releases", "latest"), "w",
                      encoding="utf-8") as f:
                json.dump(release, f)
            cmd = [PY, UPDATE, "--api-base", base, "--repo", "test/fitcoach", "--json"]
            p = subprocess.run(cmd + ["check"], capture_output=True, text=True, env=env)
            assert p.returncode == 0, p.stdout + p.stderr
            checked = json.loads(p.stdout)
            assert checked["latest_version"] == "9.9.9", checked
            assert checked["update_available"] is True, checked
            assert checked["checksum_source"] == "sha256sums", checked
            p = subprocess.run(cmd + ["apply", "--dry-run"], capture_output=True, text=True, env=env)
            assert p.returncode == 0, p.stdout + p.stderr
            applied = json.loads(p.stdout)
            assert applied["would_update"] is True and applied["checksum_verified"] is True, applied
            assert applied["staged_version"] == "9.9.9", applied
            # 坏校验和必须拒绝
            with open(sums_path, "w", encoding="utf-8") as f:
                f.write("0" * 64 + "  fitcoach-portable-9.9.9.zip\n")
            p = subprocess.run(cmd + ["apply", "--dry-run"], capture_output=True, text=True, env=env)
            assert p.returncode == 2, p.stdout + p.stderr
            assert "SHA256" in p.stdout, p.stdout
        finally:
            httpd.shutdown()
            httpd.server_close()

    def t_refusals():
        empty = os.path.join(root, "empty")
        run("init", home=empty)
        p = subprocess.run([PY, COACH, "--home", empty, "--json", "metrics", "targets"],
                           capture_output=True, text=True)
        assert p.returncode == 2, p.returncode
        d = json.loads(p.stdout)
        assert d["ok"] is False and "weight_kg" in d["missing"], d
        p = subprocess.run([PY, COACH, "--home", empty, "--json", "metrics", "rate"],
                           capture_output=True, text=True)
        assert p.returncode == 2, p.returncode

    def t_proposal():
        patch = os.path.join(root, "patch.json")
        with open(patch, "w", encoding="utf-8") as f:
            json.dump({"days": [{"id": "a", "exercises": [{"n": "杠铃深蹲", "sets": 4}]}]}, f, ensure_ascii=False)
        jrun("proposal", "add", "--id", "pr-test", "--change", "深蹲3→4组",
             "--patch", patch, home=home)
        jrun("proposal", "approve", "--id", "pr-test", home=home)
        applied = jrun("proposal", "apply", home=home)
        assert applied["plan"]["plan_version"] == "1.1", applied
        days = jrun("plan", "show", home=home)["days"]
        assert len(days) == 2, "合并后不能丢天"
        assert [e["n"] for e in days[1]["exercises"]] == ["罗马尼亚硬拉", "器械侧平举", "高位下拉"]
        squat = [e for e in days[0]["exercises"] if e["n"] == "杠铃深蹲"][0]
        assert squat["sets"] == 4

    def t_export_import():
        out = os.path.join(root, "bundle.json")
        jrun("export", "--out", out, home=home)
        run("init", home=home2)
        jrun("import", "--file", out, home=home2)
        run("validate", home=home2)
        b = jrun("metrics", "brief", home=home2)
        assert b["plan"]["version"] == "1.1"
        assert b["training_7d"]["work_sets"] >= 2
        assert b["wearable_7d"]["sessions"] >= 2, b["wearable_7d"]

    def t_validate():
        out = run("validate", home=home)
        assert "校验通过" in out or json.loads(out)["ok"] is True

    def t_migrate():
        db = os.path.join(root, "hub.db")
        con = sqlite3.connect(db)
        con.executescript("""
        CREATE TABLE plan(plan_version TEXT PRIMARY KEY, phase TEXT, effective_from TEXT, payload TEXT, hash TEXT, created_at TEXT);
        CREATE TABLE session(session_id TEXT PRIMARY KEY, date TEXT, day_id TEXT, plan_version TEXT, started_at TEXT, finished_at TEXT, source TEXT, notes TEXT, ingest_id TEXT);
        CREATE TABLE set_log(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, day_id TEXT, ex_idx INTEGER, set_idx INTEGER, weight_kg REAL, reps TEXT, rpe REAL, done INTEGER, ts TEXT, ingest_id TEXT, rir INTEGER, set_type TEXT, reps_done INTEGER, UNIQUE(session_id, day_id, ex_idx, set_idx));
        CREATE TABLE body_metrics(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, ts TEXT, source TEXT, weight_kg REAL, bodyfat_pct REAL, muscle_kg REAL, bone_kg REAL, visceral_fat REAL, bmi REAL, water_pct REAL, protein_pct REAL, lean_kg REAL, raw_json TEXT, ingest_id TEXT, measured_condition TEXT, confidence REAL, UNIQUE(date, source));
        CREATE TABLE recovery(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, source TEXT, sleep_score REAL, sleep_h REAL, deep_h REAL, rem_h REAL, resting_hr REAL, stress TEXT, hrv_ms REAL, spo2_pct REAL, workout_json TEXT, raw_json TEXT, ingest_id TEXT, confidence REAL, UNIQUE(date, source));
        CREATE TABLE meals(meal_id TEXT PRIMARY KEY, date TEXT, meal_type TEXT, source TEXT, media_ref TEXT, items_json TEXT, kcal REAL, protein_g REAL, carb_g REAL, fat_g REAL, fiber_g REAL, confidence REAL, note TEXT, ts TEXT, ingest_id TEXT);
        CREATE TABLE coach_state(key TEXT PRIMARY KEY, value TEXT, updated_at TEXT);
        CREATE TABLE coach_review(review_id TEXT PRIMARY KEY, date TEXT, week TEXT, findings TEXT, proposals TEXT, applied_plan_version TEXT);
        """)
        payload = {"phase": "bulk", "phase_title": "测试增肌", "days": [
            {"id": "a", "name": "A", "exercises": [{"n": "杠铃深蹲", "sets": 3, "reps": "5"},
                                                   {"n": "杠铃平板卧推", "sets": 3, "reps": "5"}]}]}
        con.execute("INSERT INTO plan VALUES(?,?,?,?,?,?)",
                    ("1.0", "bulk", "2026-11-01", json.dumps(payload, ensure_ascii=False), "", "2026-11-01T10:00:00"))
        con.execute("INSERT INTO session VALUES(?,?,?,?,?,?,?,?,?)",
                    ("s-old", "2026-11-20", "a", "1.0", "2026-11-20T18:00:00", None, "panel", "", "ing-1"))
        con.execute("INSERT INTO set_log(session_id,day_id,ex_idx,set_idx,weight_kg,reps,rpe,done,ts,rir,set_type,reps_done) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("s-old", "a", 0, 0, 100, "5", 8, 1, "2026-11-20T18:05:00", 2, "work", 5))
        con.execute("INSERT INTO body_metrics(date,ts,source,weight_kg,lean_kg,measured_condition,confidence) VALUES(?,?,?,?,?,?,?)",
                    ("2026-11-20", "2026-11-20T07:00:00", "scale", 75.5, 60, "晨起空腹", 0.8))
        con.execute("INSERT INTO meals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("m1", "2026-11-20", "lunch", "photo", "", json.dumps([{"name": "米饭", "grams": 200}], ensure_ascii=False),
                     233, 5.2, 51.8, 0.6, 0.6, 0.8, "", "2026-11-20T12:00:00", "ing-2"))
        con.execute("INSERT INTO coach_state VALUES(?,?,?)", ("week_no", "3", "2026-11-20"))
        con.commit()
        con.close()
        mhome = os.path.join(root, "migrated")
        p = subprocess.run([PY, MIGRATE, "--db", db, "--home", mhome], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        stats = json.loads(p.stdout)["stats"]
        assert stats["set"] == 1 and stats["body"] == 1 and stats["meal"] == 1, stats
        # 重复迁移幂等
        p2 = subprocess.run([PY, MIGRATE, "--db", db, "--home", mhome], capture_output=True, text=True)
        stats2 = json.loads(p2.stdout)["stats"]
        assert stats2["set"] == 0 and stats2["meal"] == 0, stats2
        run("validate", home=mhome)

    def t_serve():
        port = 18999
        proc = subprocess.Popen([PY, SERVE, "--home", home2, "--port", str(port)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1.2)
            tok = open(os.path.join(home2, "token_read.txt"), encoding="utf-8").read().strip()
            req = urllib.request.Request("http://127.0.0.1:%d/brief" % port,
                                         headers={"Authorization": "Bearer " + tok})
            data = json.loads(urllib.request.urlopen(req, timeout=3).read().decode())
            assert data["plan"]["version"] == "1.1"
            req2 = urllib.request.Request("http://127.0.0.1:%d/health" % port)
            assert json.loads(urllib.request.urlopen(req2, timeout=3).read().decode())["ok"] is True
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    def t_plan_next_bodyweight():
        n = jrun("plan", "next", home=home)
        # demo 没有自重动作；只验证字段存在
        assert all("suggested_kg" in e for e in n["exercises"])

    check("init --demo / profile", t_init)
    check("profile+goals 落盘", t_profile)
    check("targets 组分法", t_targets)
    check("plan next 轮转", t_next)
    check("set 记录 + 容量审计", t_log_and_volume)
    check("同键覆盖 + brief", t_verify_and_correction)
    check("体重趋势 + 速率判定", t_body_and_rate)
    check("餐次预览→入库", t_meal)
    check("自适应能量消耗 + targets 联动", t_expenditure)
    check("餐次合计≠明细之和会阻断 validate", t_meal_invariant)
    check("Apple Watch 事件字段 + brief", t_ios_watch)
    check("安卓健康事件字段 + brief", t_android_health)
    check("面板 payload 四类事件导入", t_panel_import)
    check("多来源路由（补剂/设备）", t_sources_plan)
    check("接口检查 + 证据记录", t_sources_config_record)
    check("数据不足拒绝（退出码2）", t_refusals)
    check("提案批准→合并→版本 bump", t_proposal)
    check("导出→新目录导入→validate", t_export_import)
    check("doctor 体检 + schema 可解析", t_doctor_and_schema)
    check("自更新检查 + dry-run + 坏校验和阻断", t_update_check_and_apply)
    check("validate", t_validate)
    check("hub.db 迁移 + 幂等", t_migrate)
    check("serve 兼容端点", t_serve)
    check("plan next 字段完整", t_plan_next_bodyweight)

    failed = [r for r in results if not r[1]]
    print("\n%d passed, %d failed" % (len(results) - len(failed), len(failed)))
    shutil.rmtree(root, ignore_errors=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
