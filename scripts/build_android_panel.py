# -*- coding: utf-8 -*-
"""
FitCoach 手机面板 APK 构建脚本

把一个单文件 HTML 训练面板塞进最小 WebView 壳，改包名/名称/版本，
再用纯 Python 做 v2 签名。无需 Android SDK / Java / Gradle。

用法：
  python3 scripts/build_android_panel.py --plan fitcoach-data/plan.json --out fitcoach-panel.apk
  python3 scripts/build_android_panel.py --unsigned          # 只出未签名包，交给 apksigner

注意：
- 默认使用 assets/android-panel/base.apk 作为壳；它只有 WebView + VIBRATE 权限。
- 脚本会额外加 INTERNET 权限，用于“从链接导入计划”；不联网也能训练。
- 首次构建会在输出目录生成 panel-key.p12；同一签名才能覆盖安装旧版。
- 纯 Python v2 签名在 Android 7+ 可用；Android 5/6 需要 v1，本脚本不提供。
"""
import argparse, struct, zlib, zipfile, hashlib, os, sys, datetime, io, json

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
ASSETS = os.path.join(SKILL_DIR, "assets", "android-panel")
BASE_APK = os.path.join(ASSETS, "base.apk")
TEMPLATE = os.path.join(ASSETS, "template.html")
DEFAULT_PLAN = os.path.join(SKILL_DIR, "assets", "seed", "plan-basic-gym.json")
KS_PASS = b"android"

try:
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.hazmat.primitives.asymmetric import rsa, padding
except ImportError:
    raise SystemExit("缺少 cryptography。先运行：python3 -m pip install cryptography\n"
                     "或者直接用现成的 assets/android-panel/fitcoach-panel.apk + 计划 JSON，不影响使用。")

# ---------------- AXML string pool patch ----------------
def read_axml_strings(ax):
    typ, hsz, csz = struct.unpack('<HHI', ax[8:16])
    assert typ == 0x0001
    str_count, style_count, flags, str_start, sty_start = struct.unpack('<IIIII', ax[16:36])
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack('<%dI' % str_count, ax[36:36+4*str_count])
    base = 8 + str_start
    strings = []
    for o in offsets:
        p = base + o
        if utf8:
            n = ax[p]; p += 1
            if n & 0x80: p += 1
            m = ax[p]; p += 1
            if m & 0x80:
                m = ((m & 0x7F) << 8) | ax[p]; p += 1
            strings.append(ax[p:p+m].decode('utf-8'))
        else:
            n = struct.unpack('<H', ax[p:p+2])[0]; p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack('<H', ax[p:p+2])[0]; p += 2
            strings.append(ax[p:p+2*n].decode('utf-16-le'))
    return dict(csz=csz, str_count=str_count, style_count=style_count, flags=flags,
                str_start=str_start, sty_start=sty_start, utf8=utf8, strings=strings)

def enc_len(n):
    if n < 0x80: return bytes([n])
    return bytes([(n >> 8) | 0x80, n & 0xFF])

def patch_axml(ax, replacements, version_code=None, min_sdk=None, debuggable=False):
    info = read_axml_strings(ax)
    strings = list(info['strings'])
    for idx, new in replacements.items():
        strings[idx] = new
    sc, stc = info['str_count'], info['style_count']
    utf8 = info['utf8']
    # encode strings
    blobs, offs = [], []
    pos = 0
    for s in strings:
        offs.append(pos)
        if utf8:
            b = s.encode('utf-8')
            charlen = len(s.encode('utf-16-le')) // 2
            blob = enc_len(charlen) + enc_len(len(b)) + b + b'\x00'
        else:
            b = s.encode('utf-16-le')
            n = len(s)
            if n < 0x8000:
                blob = struct.pack('<H', n) + b + b'\x00\x00'
            else:
                blob = struct.pack('<HH', (n >> 16) | 0x8000, n & 0xFFFF) + b + b'\x00\x00'
        blobs.append(blob)
        pos += len(blob)
    str_data = b''.join(blobs)
    while len(str_data) % 4: str_data += b'\x00'
    # styles: keep original raw style offsets + data if present
    old_chunk = ax[8:8+info['csz']]
    if stc:
        sty_offs_raw = old_chunk[36+4*sc:36+4*sc+4*stc]
        old_sty_data = old_chunk[info['sty_start']:]
    else:
        sty_offs_raw = b''
        old_sty_data = b''
    header_size = 28
    strings_start = header_size + 4*sc + 4*stc
    styles_start = strings_start + len(str_data) if stc else 0
    new_chunk_size = strings_start + len(str_data) + len(old_sty_data)
    pool = struct.pack('<HHIIIIII', 0x0001, header_size, new_chunk_size,
                       sc, stc, info['flags'], strings_start, styles_start)
    pool += struct.pack('<%dI' % sc, *offs) + sty_offs_raw + str_data + old_sty_data
    assert len(pool) == new_chunk_size
    out = bytearray(ax[:8]) + pool + ax[8+info['csz']:]
    struct.pack_into('<I', out, 4, len(out))  # file size
    # patch versionCode / minSdkVersion / debuggable in manifest tree
    if version_code is not None or min_sdk is not None or debuggable:
        pos = 8 + new_chunk_size
        while pos < len(out):
            typ, hsz, csz = struct.unpack('<HHI', out[pos:pos+8])
            if typ == 0x0102:
                name_idx = struct.unpack('<I', out[pos+20:pos+24])[0]
                ename = strings[name_idx]
                if ename in ('manifest', 'uses-sdk', 'application'):
                    attr_start, attr_size, attr_count = struct.unpack('<HHH', out[pos+24:pos+30])
                    ao = pos + 16 + attr_start
                    for i in range(attr_count):
                        a_name = struct.unpack('<i', out[ao+4:ao+8])[0]
                        an = strings[a_name]
                        if ename == 'manifest' and an == 'versionCode' and version_code is not None:
                            struct.pack_into('<I', out, ao+16, version_code)
                        if ename == 'uses-sdk' and an == 'minSdkVersion' and min_sdk is not None:
                            struct.pack_into('<I', out, ao+16, min_sdk)
                        if ename == 'application' and an == 'debuggable':
                            struct.pack_into('<H', out, ao+12, 8)   # typedValue size
                            out[ao+14] = 0                          # res0
                            out[ao+15] = 0x12                       # TYPE_INT_BOOLEAN
                            struct.pack_into('<I', out, ao+16, 0)   # false
                        ao += attr_size
            if csz == 0: break
            pos += csz
    return bytes(out)

# ---------------- AXML: append uses-permission element ----------------
def add_permission(ax, perm='android.permission.INTERNET'):
    """在已有 uses-permission 之后插入新权限元素。字符串追加到池末尾, 不移动既有索引。"""
    info = read_axml_strings(ax)
    strings = list(info['strings'])
    if perm in strings:
        print('权限已存在, 跳过:', perm)
        return ax
    up_idx = strings.index('uses-permission')
    pos = 8 + info['csz']
    ns_idx = perm_ns = name_attr_idx = None
    line = 1
    first_up = None
    while pos < len(ax):
        typ, hsz, csz = struct.unpack('<HHI', ax[pos:pos+8])
        if typ == 0x0102:
            ni = struct.unpack('<I', ax[pos+20:pos+24])[0]
            if strings[ni] == 'uses-permission':
                ns_idx = struct.unpack('<I', ax[pos+16:pos+20])[0]
                line = struct.unpack('<I', ax[pos+8:pos+12])[0]
                a_start, a_size, a_count = struct.unpack('<HHH', ax[pos+24:pos+30])
                ao = pos + 16 + a_start
                perm_ns, name_attr_idx = struct.unpack('<ii', ax[ao:ao+8])
                first_up = (pos, csz)
        if csz == 0: break
        pos += csz
    assert first_up and ns_idx is not None and name_attr_idx is not None, 'no uses-permission template'
    # locate end element of first uses-permission
    pos = first_up[0] + first_up[1]
    insert_at = None
    while pos < len(ax):
        typ, hsz, csz = struct.unpack('<HHI', ax[pos:pos+8])
        if typ == 0x0103:
            ni = struct.unpack('<I', ax[pos+20:pos+24])[0]
            if strings[ni] == 'uses-permission':
                insert_at = pos + csz
                break
        if csz == 0: break
        pos += csz
    assert insert_at, 'uses-permission end not found'
    # rebuild pool with appended string
    strings.append(perm)
    new_idx = len(strings) - 1
    sc, stc, utf8 = info['str_count'], info['style_count'], info['utf8']
    blobs, offs = [], []
    p = 0
    for s in strings:
        offs.append(p)
        if utf8:
            b = s.encode('utf-8')
            charlen = len(s.encode('utf-16-le')) // 2
            blob = enc_len(charlen) + enc_len(len(b)) + b + b'\x00'
        else:
            b = s.encode('utf-16-le')
            n = len(s)
            blob = (struct.pack('<H', n) if n < 0x8000 else struct.pack('<HH', (n >> 16) | 0x8000, n & 0xFFFF)) + b + b'\x00\x00'
        blobs.append(blob)
        p += len(blob)
    str_data = b''.join(blobs)
    while len(str_data) % 4: str_data += b'\x00'
    old_chunk = ax[8:8+info['csz']]
    sty_offs_raw = old_chunk[36+4*sc:36+4*sc+4*stc] if stc else b''
    old_sty_data = old_chunk[info['sty_start']:] if stc else b''
    header_size = 28
    strings_start = header_size + 4*(sc+1) + 4*stc
    styles_start = strings_start + len(str_data) if stc else 0
    new_csz = strings_start + len(str_data) + len(old_sty_data)
    pool = struct.pack('<HHIIIIII', 0x0001, header_size, new_csz,
                       sc+1, stc, info['flags'], strings_start, styles_start)
    pool += struct.pack('<%dI' % (sc+1), *offs) + sty_offs_raw + str_data + old_sty_data
    assert len(pool) == new_csz
    # new element chunks
    start_el = struct.pack('<HHI', 0x0102, 16, 56) + struct.pack('<II', line, 0xFFFFFFFF) \
        + struct.pack('<iI', -1, up_idx) + struct.pack('<HHHHHH', 20, 20, 1, 0, 0, 0) \
        + struct.pack('<iii', perm_ns, name_attr_idx, new_idx) + struct.pack('<HBBI', 8, 0, 0x03, new_idx)
    end_el = struct.pack('<HHI', 0x0103, 16, 24) + struct.pack('<II', line, 0xFFFFFFFF) \
        + struct.pack('<iI', -1, up_idx)
    body = ax[8+info['csz']:insert_at] + start_el + end_el + ax[insert_at:]
    out = bytearray(ax[:8]) + pool + body
    struct.pack_into('<I', out, 4, len(out))
    # sanity re-parse
    info2 = read_axml_strings(bytes(out))
    assert info2['strings'][new_idx] == perm
    assert info2['str_count'] == sc + 1
    print('manifest已插入权限:', perm, '(string idx %d)' % new_idx)
    return bytes(out)

# ---------------- zip rebuild with alignment ----------------
def build_zip(entries):
    """entries: list of (ZipInfo, data_bytes). Returns (sec1, sec3, sec4)."""
    out = io.BytesIO()
    cd = []
    for zi, data in entries:
        name = zi.filename.encode('utf-8')
        method = zi.compress_type
        if zi.filename == 'resources.arsc':
            method = zipfile.ZIP_STORED  # targetSdk 34 要求未压缩且4字节对齐
        crc = zlib.crc32(data) & 0xFFFFFFFF
        if method == zipfile.ZIP_DEFLATED:
            comp = zlib.compress(data, 9)[2:-4]  # raw deflate
        else:
            comp = data
        off = out.tell()
        extra = b''
        if method == zipfile.ZIP_STORED:
            data_off = off + 30 + len(name)
            pad = (4 - data_off % 4) % 4
            if pad and pad < 4: pad += 4
            if pad:
                extra = struct.pack('<HH', 0xd935, pad - 4) + b'\x00' * (pad - 4)
        dt = zi.date_time
        dos_time = (dt[3] << 11) | (dt[4] << 5) | (dt[5] // 2)
        dos_date = ((dt[0] - 1980) << 9) | (dt[1] << 5) | dt[2]
        lh = struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, 0, method, dos_time, dos_date,
                         crc, len(comp), len(data), len(name), len(extra))
        out.write(lh + name + extra + comp)
        cd.append(struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 20, 20, 0, method,
                              dos_time, dos_date, crc, len(comp), len(data),
                              len(name), 0, 0, 0, 0, zi.external_attr, off) + name)
    sec1 = out.getvalue()
    sec3 = b''.join(cd)
    n = len(entries)
    sec4 = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, n, n, len(sec3), len(sec1), 0)
    return sec1, sec3, sec4

# ---------------- v2 signing ----------------
def lp(b): return struct.pack('<I', len(b)) + b

def chunk_digests(sec):
    ds = []
    for i in range(0, max(len(sec), 1), 1024*1024):
        c = sec[i:i+1024*1024]
        ds.append(hashlib.sha256(b'\xa5' + struct.pack('<I', len(c)) + c).digest())
    return ds

def content_digest(sec1, sec3, sec4_norm):
    ds = chunk_digests(sec1) + chunk_digests(sec3) + chunk_digests(sec4_norm)
    return hashlib.sha256(b'\x5a' + struct.pack('<I', len(ds)) + b''.join(ds)).digest()

def get_key(keystore):
    if os.path.exists(keystore):
        key, cert, _ = pkcs12.load_key_and_certificates(open(keystore, 'rb').read(), KS_PASS)
        print('复用已有签名密钥:', keystore)
        return key, cert
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, 'US'),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Android'),
                      x509.NameAttribute(NameOID.COMMON_NAME, 'Android Debug')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365*30))
            .sign(key, hashes.SHA256()))
    p12 = pkcs12.serialize_key_and_certificates(
        b'androiddebugkey', key, cert, None, serialization.BestAvailableEncryption(KS_PASS))
    open(keystore, 'wb').write(p12)
    print('已生成新签名密钥并保存:', keystore)
    return key, cert

def sign_v2(sec1, sec3, sec4, key, cert):
    blk_start = len(sec1)
    eocd_norm = bytearray(sec4)
    struct.pack_into('<I', eocd_norm, 16, blk_start)
    digest = content_digest(sec1, sec3, bytes(eocd_norm))
    digests_seq = struct.pack('<I', 0x0103) + lp(digest)
    cert_der = cert.public_bytes(serialization.Encoding.DER)
    certs_seq = lp(cert_der)
    signed_data = lp(digests_seq) + lp(certs_seq) + lp(b'')
    sig = key.sign(signed_data, padding.PKCS1v15(), hashes.SHA256())
    sigs_seq = struct.pack('<I', 0x0103) + lp(sig)
    spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    signer = lp(signed_data) + lp(sigs_seq) + lp(spki)
    value = lp(signer)
    pair = struct.pack('<Q', 4 + len(value)) + struct.pack('<I', 0x7109871a) + value
    size = len(pair) + 24
    block = struct.pack('<Q', size) + pair + struct.pack('<Q', size) + b'APK Sig Block 42'
    eocd = bytearray(sec4)
    struct.pack_into('<I', eocd, 16, blk_start + len(block))
    return sec1 + block + sec3 + bytes(eocd)

# ---------------- verify ----------------
def verify(apk_path):
    data = open(apk_path, 'rb').read()
    eocd_off = data.rfind(b'PK\x05\x06')
    cd_size, cd_off = struct.unpack('<II', data[eocd_off+12:eocd_off+20])
    assert data[cd_off-16:cd_off] == b'APK Sig Block 42', 'no signing block'
    blk_size = struct.unpack('<Q', data[cd_off-24:cd_off-16])[0]
    blk_start = cd_off - blk_size - 8
    off = blk_start + 8
    pairs = {}
    while off < cd_off - 24:
        plen = struct.unpack('<Q', data[off:off+8])[0]; off += 8
        pid = struct.unpack('<I', data[off:off+4])[0]
        pairs[pid] = data[off+4:off+plen]; off += plen
    v = pairs[0x7109871a]
    signer, _ = rd(v, 0)
    signed, o = rd(signer, 0)
    sigs, o = rd(signer, o)
    spki, o = rd(signer, o)
    digs, p = rd(signed, 0)
    certs, p = rd(signed, p)
    attrs, p = rd(signed, p)
    alg = struct.unpack('<I', digs[:4])[0]
    dg, _ = rd(digs, 4)
    cert_der, _ = rd(certs, 0)
    cert = x509.load_der_x509_certificate(cert_der)
    salg = struct.unpack('<I', sigs[:4])[0]
    sg, _ = rd(sigs, 4)
    cert.public_key().verify(sg, signed, padding.PKCS1v15(), hashes.SHA256())
    sec1 = data[:blk_start]; sec3 = data[cd_off:eocd_off]; sec4 = data[eocd_off:]
    en = bytearray(sec4); struct.pack_into('<I', en, 16, blk_start)
    assert content_digest(sec1, sec3, bytes(en)) == dg, 'digest mismatch'
    assert spki == cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    z = zipfile.ZipFile(apk_path)
    assert z.testzip() is None, 'zip corrupt'
    print('验证通过: v2签名有效, 摘要匹配, zip完整, 条目数=%d' % len(z.infolist()))
    return z

def rd(b, o):
    l = struct.unpack('<I', b[o:o+4])[0]
    return b[o+4:o+4+l], o+4+l

def _find_index(strings, exact, fallback_prefix=None):
    if exact in strings:
        return strings.index(exact)
    if fallback_prefix:
        for i, x in enumerate(strings):
            if x.startswith(fallback_prefix):
                return i
    raise SystemExit("基础 APK 的 manifest 字符串池缺少 %r，无法改包名/名称" % exact)


def main():
    ap = argparse.ArgumentParser(description="构建 FitCoach 手机面板 APK")
    ap.add_argument("--plan", default=DEFAULT_PLAN, help="计划 JSON（默认用内置全身模板）")
    ap.add_argument("--template", default=TEMPLATE, help="单文件 HTML 模板")
    ap.add_argument("--base", default=BASE_APK, help="基础 WebView APK")
    ap.add_argument("--out", default="fitcoach-panel.apk", help="输出 APK")
    ap.add_argument("--keystore", default=None, help="签名密钥 p12；默认在输出目录生成 panel-key.p12")
    ap.add_argument("--package", default="com.fitcoach.panel", help="Android 包名")
    ap.add_argument("--label", default="健身教练面板", help="桌面显示名称")
    ap.add_argument("--version-name", default="1.0", help="版本名")
    ap.add_argument("--version-code", type=int, default=10, help="版本号（整数）")
    ap.add_argument("--unsigned", action="store_true", help="只输出未签名包")
    args = ap.parse_args()

    for path, what in ((args.plan, "计划"), (args.template, "模板"), (args.base, "基础 APK")):
        if not os.path.exists(path):
            raise SystemExit("找不到%s: %s" % (what, path))

    plan = json.load(open(args.plan, encoding="utf-8"))
    if not isinstance(plan, dict) or not isinstance(plan.get("days"), list) or not plan["days"]:
        raise SystemExit("计划 JSON 需要 days 数组，且至少一天")
    for d in plan["days"]:
        if not isinstance(d.get("exercises"), list) or not d["exercises"]:
            raise SystemExit("计划里每个训练日都需要 exercises 数组")

    template = open(args.template, encoding="utf-8").read()
    if "/*__PLAN_JSON__*/null" not in template:
        raise SystemExit("模板缺少占位符 /*__PLAN_JSON__*/null")
    plan_json = json.dumps(plan, ensure_ascii=False).replace("<", "\\u003c")
    html = template.replace("/*__PLAN_JSON__*/null", plan_json).encode("utf-8")

    z = zipfile.ZipFile(args.base)
    ax = z.read("AndroidManifest.xml")
    info = read_axml_strings(ax)
    strings = info["strings"]
    pkg_idx = _find_index(strings, "com.fitplan.tracker")
    label_idx = _find_index(strings, "训练助手")
    ver_idx = _find_index(strings, "2.3")
    new_ax = patch_axml(ax, {pkg_idx: args.package, label_idx: args.label, ver_idx: args.version_name},
                        version_code=args.version_code, min_sdk=21, debuggable=False)
    new_ax = add_permission(new_ax, "android.permission.INTERNET")
    info2 = read_axml_strings(new_ax)
    assert info2["strings"][pkg_idx] == args.package
    assert info2["strings"][label_idx] == args.label
    print("manifest: 包名=%s, 名称=%s, 版本=%s(%d), minSdk=21" % (
        args.package, args.label, args.version_name, args.version_code))

    entries = []
    for zi in z.infolist():
        if zi.filename == "assets/index.html":
            entries.append((zi, html))
        elif zi.filename == "AndroidManifest.xml":
            entries.append((zi, new_ax))
        else:
            entries.append((zi, z.read(zi.filename)))
    sec1, sec3, sec4 = build_zip(entries)

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    if args.unsigned:
        open(out, "wb").write(sec1 + sec3 + sec4)
        print("已写出未签名包:", out, os.path.getsize(out), "bytes")
        return

    ks = args.keystore or os.path.join(os.path.dirname(out) or ".", "panel-key.p12")
    key, cert = get_key(ks)
    apk = sign_v2(sec1, sec3, sec4, key, cert)
    open(out, "wb").write(apk)
    print("已写出:", out, len(apk), "bytes")
    verify(out)


if __name__ == "__main__":
    main()
