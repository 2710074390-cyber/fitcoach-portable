#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fitcoach-portable 发布器：门禁 → 清单 → 两种 zip → SHA256。

  python3 scripts/release.py                  # 默认跑全量自检后打包
  python3 scripts/release.py --skip-tests     # 只做静态检查与打包
  python3 scripts/release.py --verify dist/fitcoach-portable-1.6.0.zip

产物：
  dist/fitcoach-portable-<ver>.zip       顶层目录 fitcoach-portable/，适合发文件夹/手动安装
  dist/fitcoach-portable-<ver>-flat.zip  SKILL.md 在根，适合 claude.ai 等“上传 zip”入口
  dist/RELEASE-<ver>.json                文件清单与校验和
  dist/SHA256SUMS
"""
import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VERSION_FILE = os.path.join(ROOT, "VERSION")

EXCLUDE_DIRS = {"fitcoach-data", "updates", "__pycache__", ".git", "dist", ".pytest_cache",
                "node_modules", "exports", ".mypy_cache", ".ruff_cache"}
EXCLUDE_FILES = {"panel-key.p12", ".DS_Store", "Thumbs.db", "RELEASE.json"}
EXCLUDE_PATTERNS = ("token*.txt", "*.pyc", "*.pyo", "*.tmp", "*.log", "*.db", "*.sqlite")
REQUIRED = ["SKILL.md", "VERSION", "LICENSE", "README.md", "QUICKSTART.md", "SHARE-AND-USE.md",
            "CHANGELOG.md", "SECURITY.md",
            "scripts/coach.py", "scripts/selftest.py", "scripts/release.py", "scripts/update.py",
            "update.json",
            "references/01-methodology.md", "references/04-data-contract.md",
            "references/12-benchmarks.md", "references/13-skill-lifecycle.md",
            "references/14-quality-gates.md", "references/15-update.md",
            "assets/seed/plan-basic-gym.json", "assets/seed/plan-basic-home.json",
            "data/exercises.json", "data/foods.json",
            "schema/plan.schema.json", "schema/update.schema.json"]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_version():
    with open(VERSION_FILE, encoding="utf-8") as f:
        return f.read().strip()


def iter_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in EXCLUDE_DIRS and not d.startswith(".")]
        for name in filenames:
            if name in EXCLUDE_FILES:
                continue
            if any(fnmatch.fnmatch(name, pat) for pat in EXCLUDE_PATTERNS):
                continue
            abspath = os.path.join(dirpath, name)
            rel = os.path.relpath(abspath, ROOT).replace(os.sep, "/")
            yield rel, abspath


def check_structure():
    problems = []
    for rel in REQUIRED:
        if not os.path.exists(os.path.join(ROOT, rel)):
            problems.append("缺少必需文件: " + rel)
    with open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8") as f:
        text = f.read()
    if not text.startswith("---\n"):
        problems.append("SKILL.md 缺少 frontmatter")
    else:
        block = text.split("---", 2)[1]
        fields = [line.split(":", 1)[0].strip() for line in block.splitlines() if ":" in line]
        extra = [x for x in fields if x not in ("name", "display_name", "description")]
        if extra:
            problems.append("SKILL.md frontmatter 含非约定字段: " + ", ".join(extra))
    if "name: fitcoach-portable" not in text.split("---", 2)[1]:
        problems.append("SKILL.md frontmatter name 不是 fitcoach-portable")
    # 隐私红线：包里不能有真实数据目录、token、签名私钥
    for rel, _ in iter_files():
        low = rel.lower()
        if low.startswith("fitcoach-data/") or "/fitcoach-data/" in low:
            problems.append("发布包混入用户数据: " + rel)
        if "token" in os.path.basename(low):
            problems.append("发布包混入 token: " + rel)
        if low.endswith("panel-key.p12"):
            problems.append("发布包混入签名私钥: " + rel)
    return problems


def run_gates(skip_tests=False):
    gates = []

    def gate(name, cmd):
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        ok = p.returncode == 0
        gates.append({"name": name, "ok": ok, "cmd": " ".join(cmd)})
        if not ok:
            print(p.stdout)
            print(p.stderr, file=sys.stderr)
        return ok

    ok = gate("py_compile", [sys.executable, "-m", "py_compile"] +
              [os.path.join("scripts", x) for x in sorted(os.listdir(HERE)) if x.endswith(".py")])
    if not ok:
        return False, gates
    if not skip_tests:
        ok = gate("selftest", [sys.executable, os.path.join("scripts", "selftest.py")])
        if not ok:
            return False, gates
    problems = check_structure()
    gates.append({"name": "structure", "ok": not problems, "problems": problems})
    if problems:
        for p in problems:
            print("[结构] " + p)
        return False, gates
    return True, gates


def build_manifest(files, layout):
    entries = []
    for rel, abspath in files:
        entries.append({"path": rel, "bytes": os.path.getsize(abspath), "sha256": sha256_file(abspath)})
    return {"schema": "fitcoach-release", "version": read_version(),
            "layout": layout, "built_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "file_count": len(entries), "files": entries}


def write_zip(out, prefix, files, manifest):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel, abspath in files:
            z.write(abspath, prefix + rel)
        z.writestr(prefix + "RELEASE.json",
                   json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    return {"file": os.path.basename(out), "sha256": sha256_file(out), "bytes": os.path.getsize(out),
            "layout": manifest["layout"], "files": manifest["file_count"]}


def verify_zip(path):
    if not os.path.exists(path):
        raise SystemExit("找不到: " + path)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        bad = [n for n in names if n.lower().startswith("fitcoach-data/")
               or "/fitcoach-data/" in n.lower()
               or "token" in os.path.basename(n.lower())
               or n.lower().endswith("panel-key.p12")
               or "__pycache__" in n]
        info = {"ok": not bad, "file": path, "sha256": sha256_file(path),
                "entries": len(names), "bytes": os.path.getsize(path), "forbidden": bad,
                "has_skill": any(n == "SKILL.md" or n.endswith("/SKILL.md") for n in names)}
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--outdir", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--verify", metavar="ZIP")
    args = ap.parse_args()
    if args.verify:
        info = verify_zip(args.verify)
        print(json.dumps(info, ensure_ascii=False, indent=1))
        if not (info["ok"] and info["has_skill"]):
            sys.exit(1)
        return
    ok, gates = run_gates(args.skip_tests)
    if not ok:
        print(json.dumps({"ok": False, "gates": gates}, ensure_ascii=False, indent=1))
        sys.exit(1)
    version = read_version()
    os.makedirs(args.outdir, exist_ok=True)
    files = list(iter_files())
    total = sum(os.path.getsize(p) for _, p in files)
    if total > 10 * 1024 * 1024:
        print("包体积 %.1f MB 超过 10 MB 上限" % (total / 1024.0 / 1024.0))
        sys.exit(1)
    manifest = build_manifest(files, "folder")
    pkg_folder = os.path.join(args.outdir, "fitcoach-portable-%s.zip" % version)
    result_folder = write_zip(pkg_folder, "fitcoach-portable/", files, manifest)
    flat_manifest = build_manifest(files, "flat")
    pkg_flat = os.path.join(args.outdir, "fitcoach-portable-%s-flat.zip" % version)
    result_flat = write_zip(pkg_flat, "", files, flat_manifest)
    release_json = os.path.join(args.outdir, "RELEASE-%s.json" % version)
    with open(release_json, "w", encoding="utf-8") as f:
        json.dump({"packages": [result_folder, result_flat], "manifest": manifest},
                  f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(os.path.join(args.outdir, "SHA256SUMS"), "w", encoding="utf-8") as f:
        f.write("%s  %s\n%s  %s\n" % (result_folder["sha256"], os.path.basename(pkg_folder),
                                     result_flat["sha256"], os.path.basename(pkg_flat)))
    out = {"ok": True, "version": version, "source_bytes": total, "file_count": len(files),
           "packages": [result_folder, result_flat], "release_json": release_json,
           "sha256sums": os.path.join(args.outdir, "SHA256SUMS"), "gates": gates}
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
