#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fitcoach-portable 自更新器：从 GitHub Release 检查、校验、安装、回滚。

设计口径：
1. 只信 GitHub Release 资产 + SHA256SUMS/digest；没有校验和就拒绝更新。
2. 只改技能代码/文档/数据模板；永远不碰 fitcoach-data/。
3. 更新前自动备份；复制失败或版本不一致自动回滚。
4. 零第三方依赖，Python 3.9+ 标准库。

用法：
  python3 scripts/update.py check
  python3 scripts/update.py check --json
  python3 scripts/update.py apply --dry-run
  python3 scripts/update.py apply --home ./fitcoach-data --verify
  python3 scripts/update.py rollback --backup updates/backups/fitcoach-portable-1.6.0-....zip
  python3 scripts/update.py status
"""
import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
VERSION_FILE = os.path.join(SKILL_DIR, "VERSION")
CONFIG_FILE = os.path.join(SKILL_DIR, "update.json")
UPDATE_DIR = os.environ.get("FITCOACH_UPDATE_DIR") or os.path.join(SKILL_DIR, "updates")
BACKUP_DIR = os.path.join(UPDATE_DIR, "backups")
LAST_CHECK = os.path.join(UPDATE_DIR, "last-check.json")

DEFAULT_REPO = "2710074390-cyber/fitcoach-portable"
DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_ASSET_TEMPLATE = "fitcoach-portable-{version}.zip"
DEFAULT_CHECKSUM_ASSET = "SHA256SUMS"
MAX_ZIP_BYTES = 20 * 1024 * 1024
MAX_UNZIP_BYTES = 50 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024
USER_AGENT = "fitcoach-portable-updater/1.6.0"

EXCLUDE_DIRS = {"fitcoach-data", "updates", "dist", "__pycache__", ".git", "exports",
                ".pytest_cache", "node_modules", ".mypy_cache", ".ruff_cache"}
EXCLUDE_FILES = {"panel-key.p12", ".DS_Store", "Thumbs.db", "RELEASE.json"}
EXCLUDE_PATTERNS = ("token*.txt", "*.pyc", "*.pyo", "*.tmp", "*.log", "*.db", "*.sqlite")


class UpdateError(Exception):
    def __init__(self, message, code=1, detail=None):
        super().__init__(message)
        self.code = code
        self.detail = detail or {}


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def read_version(root=None):
    path = os.path.join(root or SKILL_DIR, "VERSION")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "unknown"


def parse_version(value):
    """把 v1.6.0 / 1.6.0-beta.1 转成可比较的三元组。预发布按同核心版本处理。"""
    text = str(value or "").strip().lower()
    if text.startswith("v"):
        text = text[1:]
    core = re.split(r"[+-]", text, maxsplit=1)[0]
    parts = []
    for piece in core.split(".")[:3]:
        match = re.match(r"^(\d+)", piece)
        parts.append(int(match.group(1)) if match else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def compare_versions(a, b):
    va, vb = parse_version(a), parse_version(b)
    return (va > vb) - (va < vb)


def normalize_tag(tag):
    text = str(tag or "").strip()
    return text[1:] if text.lower().startswith("v") else text


def load_config():
    cfg = {
        "repo": DEFAULT_REPO,
        "api_base": DEFAULT_API_BASE,
        "asset_template": DEFAULT_ASSET_TEMPLATE,
        "checksum_asset": DEFAULT_CHECKSUM_ASSET,
    }
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                data = json.load(f)
            for key in cfg:
                if data.get(key):
                    cfg[key] = str(data[key]).strip()
        except (OSError, ValueError):
            pass
    if os.environ.get("FITCOACH_UPDATE_REPO"):
        cfg["repo"] = os.environ["FITCOACH_UPDATE_REPO"].strip()
    if os.environ.get("FITCOACH_UPDATE_API"):
        cfg["api_base"] = os.environ["FITCOACH_UPDATE_API"].strip()
    return cfg


def validate_repo(repo):
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", str(repo or "")):
        raise UpdateError("仓库名必须是 owner/name 形式: %r" % repo, 2)
    return repo


def api_url(api_base, repo, suffix):
    return api_base.rstrip("/") + "/repos/" + validate_repo(repo) + suffix


def _headers():
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def read_json_url(url, timeout=30):
    request = urllib.request.Request(url, headers=_headers())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_JSON_BYTES + 1)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise UpdateError("远端没有可用的 release: %s" % url, 2)
        if error.code == 403:
            raise UpdateError("GitHub API 拒绝请求（HTTP 403，可能是共享 IP 速率限制）；"
                              "可设置 GITHUB_TOKEN/GH_TOKEN 后重试，或等约 1 小时: %s" % url, 1)
        raise UpdateError("GitHub API 返回 HTTP %d: %s" % (error.code, url), 1)
    except urllib.error.URLError as error:
        raise UpdateError("无法连接 GitHub API: %s（%s）" % (url, error.reason), 1)
    if len(raw) > MAX_JSON_BYTES:
        raise UpdateError("GitHub API 响应过大，拒绝解析", 1)
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        raise UpdateError("GitHub API 返回的不是 JSON: %s" % url, 1)


def fetch_latest_release(repo, api_base, timeout=30):
    payload = read_json_url(api_url(api_base, repo, "/releases/latest"), timeout)
    tag = payload.get("tag_name")
    if not tag:
        raise UpdateError("release 缺少 tag_name，拒绝更新", 2)
    assets = payload.get("assets") or []
    if not isinstance(assets, list):
        assets = []
    return {
        "version": normalize_tag(tag),
        "tag_name": tag,
        "name": payload.get("name") or tag,
        "body": (payload.get("body") or "").strip(),
        "html_url": payload.get("html_url") or "",
        "published_at": payload.get("published_at") or "",
        "prerelease": bool(payload.get("prerelease")),
        "assets": assets,
    }


def _asset_name(asset):
    return (asset.get("name") or "").strip()


def select_update_asset(release, version, template=DEFAULT_ASSET_TEMPLATE):
    assets = release.get("assets") or []
    exact = template.format(version=version)
    for asset in assets:
        if _asset_name(asset) == exact:
            return asset
    # 兼容只有 flat 包或命名略有差异的 release
    for asset in assets:
        name = _asset_name(asset)
        if name.startswith("fitcoach-portable-") and name.endswith(".zip") and not name.endswith("-flat.zip"):
            return asset
    for asset in assets:
        name = _asset_name(asset)
        if name.startswith("fitcoach-portable-") and name.endswith(".zip"):
            return asset
    raise UpdateError("release %s 没有 fitcoach-portable zip 资产，拒绝自动更新" % version, 2)


def select_checksum_asset(release, checksum_name=DEFAULT_CHECKSUM_ASSET):
    for asset in release.get("assets") or []:
        name = _asset_name(asset)
        if name.lower() == checksum_name.lower() or name.lower() in ("sha256sums.txt", "sha256sums"):
            return asset
    return None


def _is_trusted_url(url, api_base):
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    api_host = (urllib.parse.urlparse(api_base).hostname or "").lower()
    if parsed.scheme == "https":
        return host.endswith("github.com") or host.endswith("githubusercontent.com") or host == api_host
    if parsed.scheme == "http":
        return host in ("127.0.0.1", "localhost") and api_host in ("127.0.0.1", "localhost")
    return False


def download_url(url, api_base, timeout=60, filename=None, max_bytes=MAX_ZIP_BYTES, accept=None):
    if not _is_trusted_url(url, api_base):
        raise UpdateError("拒绝从非 GitHub/非本机地址下载: %s" % url, 2)
    parsed = urllib.parse.urlparse(url)
    name = filename or os.path.basename(parsed.path) or "download.bin"
    name = os.path.basename(name)
    tmpdir = tempfile.mkdtemp(prefix="fitcoach-update-dl-")
    path = os.path.join(tmpdir, name)
    digest = hashlib.sha256()
    total = 0
    request = urllib.request.Request(url, headers=_headers())
    if accept:
        request.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            with open(path, "wb") as out:
                while True:
                    chunk = response.read(1024 * 128)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise UpdateError("下载超过 %d MB，拒绝更新" % (max_bytes // 1024 // 1024), 2)
                    digest.update(chunk)
                    out.write(chunk)
    except urllib.error.HTTPError as error:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise UpdateError("下载失败 HTTP %d: %s" % (error.code, url), 1)
    except urllib.error.URLError as error:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise UpdateError("下载失败: %s（%s）" % (url, error.reason), 1)
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    return path, total, digest.hexdigest()


def download_asset(asset, api_base, timeout=60, filename=None, max_bytes=MAX_ZIP_BYTES):
    """优先 browser_download_url；被代理/网络重置时回退 API asset + octet-stream。"""
    name = filename or _asset_name(asset) or None
    candidates = []
    browser = (asset.get("browser_download_url") or "").strip()
    api = (asset.get("api_url") or "").strip()
    url = (asset.get("url") or "").strip()
    if not browser and not api:
        browser = url
    elif not api and url and url != browser:
        api = url
    if browser:
        candidates.append((browser, None))
    if api and api != browser:
        candidates.append((api, "application/octet-stream"))
    if not candidates:
        raise UpdateError("release 资产没有可下载地址", 2)
    errors = []
    for url, accept in candidates:
        try:
            return download_url(url, api_base, timeout=timeout, filename=name,
                                max_bytes=max_bytes, accept=accept)
        except UpdateError as error:
            errors.append(str(error))
    raise UpdateError("下载失败（已尝试 %d 个地址）：%s" % (len(candidates), "；".join(errors)), 1)


def checksum_for_asset(release, asset, api_base, checksum_name=DEFAULT_CHECKSUM_ASSET, timeout=30):
    digest = (asset.get("digest") or "").strip().lower()
    if digest.startswith("sha256:"):
        return digest.split(":", 1)[1], "asset_digest"
    checksum_asset = select_checksum_asset(release, checksum_name)
    if not checksum_asset:
        raise UpdateError("release 没有 SHA256SUMS 或 asset digest，拒绝自动更新", 2)
    checksum_path, _, _ = download_asset(
        checksum_asset, api_base, timeout=timeout, filename="SHA256SUMS",
        max_bytes=256 * 1024)
    try:
        with open(checksum_path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    finally:
        shutil.rmtree(os.path.dirname(checksum_path), ignore_errors=True)
    wanted = os.path.basename(_asset_name(asset))
    for line in lines:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == wanted:
            value = parts[0].lower()
            if re.match(r"^[0-9a-f]{64}$", value):
                return value, "sha256sums"
    raise UpdateError("SHA256SUMS 中没有 %s 的校验和" % wanted, 2)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_member(name):
    name = str(name).replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise UpdateError("zip 含绝对路径，拒绝解压: %s" % name, 2)
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if ".." in parts:
        raise UpdateError("zip 含路径穿越，拒绝解压: %s" % name, 2)
    return "/".join(parts)


def extract_archive(zip_path, destination):
    """安全解压，返回 (技能根目录, 版本)。拒绝绝对路径、..、符号链接、加密条目。"""
    total = 0
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            name = _safe_member(info.filename)
            if not name or info.is_dir() or name.startswith("__MACOSX/"):
                continue
            if info.flag_bits & 0x1:
                raise UpdateError("zip 含加密条目，拒绝解压", 2)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise UpdateError("zip 含符号链接，拒绝解压: %s" % name, 2)
            target = os.path.abspath(os.path.join(destination, name))
            if os.path.commonpath([os.path.abspath(destination), target]) != os.path.abspath(destination):
                raise UpdateError("zip 条目越界，拒绝解压: %s" % name, 2)
            total += info.file_size
            if total > MAX_UNZIP_BYTES:
                raise UpdateError("解压后超过 %d MB，拒绝更新" % (MAX_UNZIP_BYTES // 1024 // 1024), 2)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(info) as source, open(target, "wb") as out:
                shutil.copyfileobj(source, out)
    candidates = []
    for dirpath, _, filenames in os.walk(destination):
        if "SKILL.md" in filenames and "VERSION" in filenames and os.path.exists(
                os.path.join(dirpath, "scripts", "coach.py")):
            candidates.append(dirpath)
    if not candidates:
        raise UpdateError("zip 里找不到完整的技能根目录（SKILL.md/VERSION/scripts/coach.py）", 2)
    if len(candidates) > 1:
        raise UpdateError("zip 里有多个技能根目录，拒绝猜测", 2)
    root = candidates[0]
    version = read_version(root)
    if version == "unknown":
        raise UpdateError("zip 里的 VERSION 不可读", 2)
    return root, version


def iter_package_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in EXCLUDE_DIRS and not d.startswith(".")]
        for name in filenames:
            if name in EXCLUDE_FILES:
                continue
            if any(fnmatch.fnmatch(name, pattern) for pattern in EXCLUDE_PATTERNS):
                continue
            absolute = os.path.join(dirpath, name)
            relative = os.path.relpath(absolute, root).replace(os.sep, "/")
            yield relative, absolute


def backup_current():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    version = read_version()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(BACKUP_DIR, "fitcoach-portable-%s-%s.zip" % (version, stamp))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative, absolute in iter_package_files(SKILL_DIR):
            archive.write(absolute, relative)
    return {"file": path, "bytes": os.path.getsize(path), "sha256": sha256_file(path)}


def copy_package_tree(source, target):
    for relative, absolute in iter_package_files(source):
        destination = os.path.join(target, relative)
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        shutil.copy2(absolute, destination)


def restore_backup(backup_path, dry_run=False):
    if not os.path.exists(backup_path):
        raise UpdateError("找不到备份: %s" % backup_path, 2)
    temp = tempfile.mkdtemp(prefix="fitcoach-update-restore-")
    try:
        root, version = extract_archive(backup_path, temp)
        if dry_run:
            return {"ok": True, "would_restore": True, "version": version}
        copy_package_tree(root, SKILL_DIR)
        if read_version() != version:
            raise UpdateError("回滚后 VERSION 不一致: %s != %s" % (read_version(), version), 1)
        return {"ok": True, "restored_version": version}
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def build_check(repo, api_base, timeout=30, asset_template=DEFAULT_ASSET_TEMPLATE,
                checksum_name=DEFAULT_CHECKSUM_ASSET):
    current = read_version()
    release = fetch_latest_release(repo, api_base, timeout=timeout)
    latest = release["version"]
    result = {
        "ok": True,
        "current_version": current,
        "latest_version": latest,
        "update_available": compare_versions(latest, current) > 0,
        "reason": "newer" if compare_versions(latest, current) > 0 else (
            "current" if compare_versions(latest, current) == 0 else "local_newer"),
        "release_url": release.get("html_url"),
        "published_at": release.get("published_at"),
        "notes": release.get("body", "")[:3000],
        "repository": repo,
        "checked_at": now_iso(),
    }
    try:
        asset = select_update_asset(release, latest, asset_template)
    except UpdateError as error:
        result["ok"] = False
        result["error"] = str(error)
        result["asset"] = None
        return result, release
    checksum_asset = select_checksum_asset(release, checksum_name)
    result["asset"] = {
        "name": _asset_name(asset),
        "url": asset.get("browser_download_url") or "",
        "api_url": asset.get("url") or "",
        "bytes": asset.get("size"),
        "digest": asset.get("digest") or "",
        "layout": "flat" if _asset_name(asset).endswith("-flat.zip") else "folder",
    }
    result["checksum_available"] = bool(asset.get("digest") or checksum_asset)
    result["checksum_source"] = "asset_digest" if asset.get("digest") else (
        "sha256sums" if checksum_asset else "missing")
    return result, release


def write_cache(result):
    os.makedirs(UPDATE_DIR, exist_ok=True)
    with open(LAST_CHECK, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
        f.write("\n")


def read_cache():
    if not os.path.exists(LAST_CHECK):
        return None
    try:
        with open(LAST_CHECK, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def apply_update(repo, api_base, timeout=30, dry_run=False, force=False, home=None, verify=False,
                 asset_template=DEFAULT_ASSET_TEMPLATE, checksum_name=DEFAULT_CHECKSUM_ASSET):
    check, release = build_check(repo, api_base, timeout, asset_template, checksum_name)
    if not check.get("ok"):
        raise UpdateError(check.get("error") or "无法检查更新", 2, check)
    if not check["update_available"] and not force:
        return {"ok": True, "updated": False, "would_update": False,
                "current_version": check["current_version"],
                "latest_version": check["latest_version"],
                "reason": "already_current", "check": check}
    asset = check.get("asset")
    if not asset:
        raise UpdateError("release 没有可下载资产", 2)
    expected, checksum_source = checksum_for_asset(release, asset, api_base, checksum_name, timeout)
    zip_path, size, actual = download_asset(asset, api_base, timeout=timeout,
                                            filename=asset["name"], max_bytes=MAX_ZIP_BYTES)
    try:
        if actual.lower() != expected.lower():
            raise UpdateError("SHA256 不匹配：期望 %s，实际 %s" % (expected, actual), 2)
        stage = tempfile.mkdtemp(prefix="fitcoach-update-stage-")
        try:
            root, staged_version = extract_archive(zip_path, stage)
            latest = check["latest_version"]
            if parse_version(staged_version) != parse_version(latest):
                raise UpdateError("zip 内 VERSION %s 与 release %s 不一致" % (staged_version, latest), 2)
            base = {
                "ok": True,
                "updated": False,
                "would_update": True,
                "dry_run": bool(dry_run),
                "current_version": check["current_version"],
                "latest_version": latest,
                "staged_version": staged_version,
                "asset": asset["name"],
                "asset_bytes": size,
                "checksum_verified": True,
                "checksum_source": checksum_source,
                "release_url": check.get("release_url"),
                "notes": check.get("notes", ""),
            }
            if dry_run:
                return base
            backup = backup_current()
            base["backup"] = backup
            try:
                copy_package_tree(root, SKILL_DIR)
                if parse_version(read_version()) != parse_version(latest):
                    raise UpdateError("更新后 VERSION 不一致: %s != %s" % (read_version(), latest), 1)
                # 始终做一次语法检查；--verify 再加 doctor（仅当有数据目录）
                import subprocess
                compile_result = subprocess.run(
                    [sys.executable, "-m", "py_compile",
                     os.path.join(SKILL_DIR, "scripts", "coach.py"),
                     os.path.join(SKILL_DIR, "scripts", "update.py")],
                    capture_output=True, text=True)
                if compile_result.returncode != 0:
                    raise UpdateError("更新后 py_compile 失败: %s" % (compile_result.stderr[-500:]), 1)
                if verify and home and os.path.isdir(home):
                    doctor = subprocess.run(
                        [sys.executable, os.path.join(SKILL_DIR, "scripts", "coach.py"),
                         "--home", home, "doctor"], capture_output=True, text=True)
                    if doctor.returncode != 0:
                        raise UpdateError("更新后 doctor 失败: %s" % (doctor.stdout[-800:] + doctor.stderr[-500:]), 1)
                base["updated"] = True
                base["verified"] = True
                base["version"] = read_version()
                return base
            except Exception:
                restore_backup(backup["file"])
                raise
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    finally:
        shutil.rmtree(os.path.dirname(zip_path), ignore_errors=True)


def emit(obj, human=None, as_json=False):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=1))
    else:
        print(human or obj.get("message") or json.dumps(obj, ensure_ascii=False, indent=1))


def cmd_check(args, repo, api_base, cfg):
    result, _ = build_check(repo, api_base, args.timeout, cfg["asset_template"],
                            cfg["checksum_asset"])
    if not getattr(args, "no_cache", False):
        write_cache(result)
    if not result.get("ok"):
        raise UpdateError(result.get("error") or "检查更新失败", 2, result)
    human = "当前 %s / 远端 %s；%s" % (
        result["current_version"], result["latest_version"],
        "有更新" if result["update_available"] else "已是最新")
    if result.get("notes"):
        human += "\n" + result["notes"].splitlines()[0][:300]
    emit(result, human=human, as_json=getattr(args, "json", False))
    return result


def cmd_apply(args, repo, api_base, cfg):
    result = apply_update(repo, api_base, args.timeout, args.dry_run, args.force,
                          args.home, args.verify, cfg["asset_template"], cfg["checksum_asset"])
    if result.get("updated") or result.get("would_update"):
        write_cache({"ok": True, "current_version": result.get("version", result.get("staged_version")),
                     "latest_version": result.get("latest_version"),
                     "update_available": False, "checked_at": now_iso()})
    human = ("已更新到 %s（备份 %s）" % (result.get("version"), result.get("backup", {}).get("file"))
             if result.get("updated") else
             ("可更新到 %s；dry-run 未写入" % result.get("latest_version")
              if result.get("would_update") else "已是最新，无需更新"))
    emit(result, human=human, as_json=getattr(args, "json", False))
    return result


def cmd_rollback(args, repo, api_base, cfg):
    result = restore_backup(args.backup, args.dry_run)
    emit(result, human=("已回滚到 %s" % result.get("restored_version")
                        if result.get("restored_version") else "dry-run：可回滚"),
         as_json=getattr(args, "json", False))
    return result


def cmd_status(args, repo, api_base, cfg):
    cache = read_cache()
    result = {"ok": True, "current_version": read_version(), "last_check": cache,
              "repository": repo}
    if not cache:
        human = "当前 %s；还没有检查过远端。运行 update.py check" % result["current_version"]
    else:
        human = "当前 %s / 上次检查远端 %s；%s" % (
            result["current_version"], cache.get("latest_version", "?"),
            "有更新" if cache.get("update_available") else "已是最新")
    emit(result, human=human, as_json=getattr(args, "json", False))
    return result


def build_parser():
    ap = argparse.ArgumentParser(prog="update.py", description="fitcoach-portable 自更新器")
    ap.add_argument("--repo", help="GitHub owner/name；默认读 update.json")
    ap.add_argument("--api-base", help="GitHub API 基址；默认 https://api.github.com")
    ap.add_argument("--timeout", type=int, default=30, help="网络超时秒数")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("check", help="只检查远端是否有新版本")
    s.add_argument("--no-cache", action="store_true", help="不写 updates/last-check.json")

    s = sub.add_parser("apply", help="下载、校验、备份并应用更新")
    s.add_argument("--home", help="更新后 doctor 使用的数据目录")
    s.add_argument("--dry-run", action="store_true", help="下载校验解压，但不写入")
    s.add_argument("--force", action="store_true", help="同版本也重装")
    s.add_argument("--verify", action="store_true", help="更新后跑 doctor（需 --home）")

    s = sub.add_parser("rollback", help="从备份 zip 回滚")
    s.add_argument("--backup", required=True)
    s.add_argument("--dry-run", action="store_true")

    sub.add_parser("status", help="查看当前版本与上次检查结果")
    for parser in sub.choices.values():
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        parser.add_argument("--repo", default=argparse.SUPPRESS)
        parser.add_argument("--api-base", default=argparse.SUPPRESS)
        parser.add_argument("--timeout", type=int, default=argparse.SUPPRESS)
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    cfg = load_config()
    repo = args.repo or cfg["repo"]
    api_base = args.api_base or cfg["api_base"]
    json_mode = getattr(args, "json", False)
    try:
        if args.cmd == "check":
            cmd_check(args, repo, api_base, cfg)
        elif args.cmd == "apply":
            cmd_apply(args, repo, api_base, cfg)
        elif args.cmd == "rollback":
            cmd_rollback(args, repo, api_base, cfg)
        elif args.cmd == "status":
            cmd_status(args, repo, api_base, cfg)
    except UpdateError as error:
        emit({"ok": False, "error": str(error), "code": error.code, "detail": error.detail},
             human="更新失败: " + str(error), as_json=json_mode)
        sys.exit(error.code)
    except Exception as error:
        emit({"ok": False, "error": "内部错误: %s" % error, "code": 1},
             human="更新失败: 内部错误: %s" % error, as_json=json_mode)
        sys.exit(1)


if __name__ == "__main__":
    main()
