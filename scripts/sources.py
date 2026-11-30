#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多来源检索路由与可选接口清单（不联网、零依赖）。

  python3 scripts/sources.py catalog --json
  python3 scripts/sources.py plan --topic "蛋白粉对肾脏有没有负担" --json
  python3 scripts/sources.py check --json
  python3 scripts/sources.py init
  python3 scripts/sources.py record --set question=... --set source=... --set level=B --set takeaway=...
  python3 scripts/sources.py list --json

设计边界：
- 本脚本只做“该查什么、去哪查、哪些接口可选、当前配置是否齐全”的路由；
- 真正搜索/抓取由宿主 agent 的 web_search / fetch / PubMed MCP 等工具执行；
- 不把检索计划当成检索结果，不联网，不上传任何用户数据。
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
SEED = os.path.join(SKILL_DIR, "assets", "seed", "sources.json")
SCHEMA_VERSION = 1

CATALOG = [
    {
        "id": "local_files",
        "label": "本地档案与日志",
        "class": "local_primary",
        "access": "built-in",
        "auth": "none",
        "enabled_by_default": True,
        "best_for": ["事实源", "训练/饮食/体重/恢复", "计划版本", "设备截图与导出"],
        "privacy": "仅本地",
        "note": "先跑 metrics brief；外部证据不能覆盖本地事实。",
    },
    {
        "id": "host_web_search",
        "label": "宿主网页搜索",
        "class": "web_search",
        "access": "宿主工具",
        "auth": "host",
        "enabled_by_default": True,
        "best_for": ["官方指南", "指南更新", "品牌营养信息", "学会/机构页面"],
        "privacy": "只发通用关键词",
        "note": "不同宿主工具名不同；按能力找，不按工具名找。",
    },
    {
        "id": "host_page_fetch",
        "label": "宿主网页/PDF 抓取",
        "class": "web_fetch",
        "access": "宿主工具",
        "auth": "host",
        "enabled_by_default": True,
        "best_for": ["打开指南/论文/品牌页面", "核对原文与表格"],
        "privacy": "只抓公开页面",
        "note": "引用前必须实际打开；只看到摘要就标 abstract-only。",
    },
    {
        "id": "pubmed",
        "label": "PubMed / NCBI E-utilities",
        "class": "primary_literature",
        "access": "REST / MCP",
        "auth": "none",
        "api_key_env": "NCBI_API_KEY",
        "email_env": "NCBI_EMAIL",
        "enabled_by_default": True,
        "best_for": ["系统综述", "RCT", "运动/营养/康复文献"],
        "privacy": "只查通用词",
        "note": "无 key 可用；限速 3 请求/秒，有 key 10 请求/秒。",
    },
    {
        "id": "europepmc",
        "label": "Europe PMC",
        "class": "primary_literature",
        "access": "REST",
        "auth": "none",
        "enabled_by_default": False,
        "best_for": ["欧洲文献", "开放获取全文", "PubMed 第二来源"],
        "privacy": "只查通用词",
        "note": "适合做交叉验证；不等同于独立研究，避免只换库不换证据。",
    },
    {
        "id": "openalex",
        "label": "OpenAlex",
        "class": "scholarly_index",
        "access": "REST",
        "auth": "none",
        "enabled_by_default": False,
        "best_for": ["跨库检索", "引用关系", "找综述和被引"],
        "privacy": "只查通用词",
        "note": "元数据为主，结论仍要回到原文。",
    },
    {
        "id": "crossref",
        "label": "Crossref",
        "class": "scholarly_index",
        "access": "REST",
        "auth": "none",
        "enabled_by_default": False,
        "best_for": ["DOI/期刊/年份核对", "题录纠错"],
        "privacy": "只查通用词",
        "note": "用来核对 DOI，不用来替代文献阅读。",
    },
    {
        "id": "cochrane",
        "label": "Cochrane Library",
        "class": "evidence_synthesis",
        "access": "web",
        "auth": "subscription",
        "enabled_by_default": False,
        "best_for": ["系统综述", "干预效果"],
        "privacy": "只查通用词",
        "note": "摘要通常免费，全文可能需要订阅；读不到就标摘要级。",
    },
    {
        "id": "usda_fdc",
        "label": "USDA FoodData Central",
        "class": "food_database",
        "access": "REST",
        "auth": "api_key",
        "api_key_env": "FDC_API_KEY",
        "enabled_by_default": False,
        "best_for": ["基础食材成分", "美国包装食品", "每 100 g 营养"],
        "privacy": "只查食物名",
        "note": "免费 key；中国食物优先本地 foods.json/中国食物成分表。",
    },
    {
        "id": "openfoodfacts",
        "label": "Open Food Facts",
        "class": "food_database",
        "access": "REST",
        "auth": "none",
        "enabled_by_default": False,
        "best_for": ["包装食品条码", "品牌产品", "多国产品"],
        "privacy": "只查品牌/条码",
        "note": "社区数据，必须回看包装标签；中国品牌覆盖不全。",
    },
    {
        "id": "wger",
        "label": "wger 动作库",
        "class": "exercise_database",
        "access": "REST",
        "auth": "none",
        "enabled_by_default": False,
        "best_for": ["动作名称", "肌群/器械元数据", "动作替代候选"],
        "privacy": "只查动作名",
        "note": "先查 /exercise-translation/?language=2&term= 找名称，再用 /exercise/<id>/ 取肌群/器械；AGPL 代码不复制，动作数据 CC-BY-SA 需署名。",
    },
    {
        "id": "device_export",
        "label": "健康 App 导出/截图",
        "class": "device_data",
        "access": "本地文件/截图",
        "auth": "user-owned",
        "enabled_by_default": True,
        "best_for": ["Apple Health export.zip", "安卓健康截图/导出", "体脂秤"],
        "privacy": "仅本地",
        "note": "不上传原始健康数据；截图先 preview 再入库。",
    },
    {
        "id": "custom_json",
        "label": "自定义只读 JSON",
        "class": "custom",
        "access": "HTTPS GET",
        "auth": "none/optional",
        "enabled_by_default": False,
        "best_for": ["自己的计划链接", "训练面板 plan.json", "只读数据源"],
        "privacy": "不要放 token/健康数据",
        "note": "只读；可用于手机面板的计划导入。",
        "base_url": "",
    },
]

DEFAULT_CONFIG = {
    "version": SCHEMA_VERSION,
    "updated_at": "",
    "principles": [
        "先本地事实，再外部证据；外部证据不能覆盖用户日志。",
        "改变计划/给出新结论时，至少两个独立来源，其中一个为指南、立场声明或系统综述。",
        "只看到一个来源时标“单源未交叉验证”，不自动改计划。",
        "只查通用关键词，不上传个人健康数据、日志、截图或身份信息。",
        "没打开的页面不算来源；只读到摘要就标 abstract-only。",
    ],
    "adapters": {
        "host_web_search": {"enabled": True, "provider": "host", "auth": "host"},
        "host_page_fetch": {"enabled": True, "provider": "host", "auth": "host"},
        "pubmed": {
            "enabled": True,
            "provider": "ncbi_eutils",
            "auth": "none",
            "api_key_env": "NCBI_API_KEY",
            "email_env": "NCBI_EMAIL",
        },
        "europepmc": {"enabled": False, "provider": "europepmc", "auth": "none"},
        "openalex": {"enabled": False, "provider": "openalex", "auth": "none"},
        "crossref": {"enabled": False, "provider": "crossref", "auth": "none"},
        "cochrane": {"enabled": False, "provider": "cochrane", "auth": "subscription"},
        "usda_fdc": {"enabled": False, "provider": "usda", "auth": "api_key", "api_key_env": "FDC_API_KEY"},
        "openfoodfacts": {"enabled": False, "provider": "openfoodfacts", "auth": "none"},
        "wger": {"enabled": False, "provider": "wger", "auth": "none"},
        "device_export": {"enabled": True, "provider": "local", "auth": "user-owned"},
        "custom_json": {"enabled": False, "provider": "custom", "auth": "none/optional", "base_url": ""},
    },
}

KIND_RULES = [
    ("supplement", [
        "补剂", "肌酸", "咖啡因", "蛋白粉", "乳清", "bcaa", "eaa", "beta-alanine",
        "β-丙氨酸", "supplement", "creatine", "caffeine", "whey", "nitrate", "硝酸盐",
    ]),
    ("pain", [
        "疼", "痛", "伤", "康复", "半月板", "肩峰", "腰突", "腱", "韧带", "关节",
        "pain", "injur", "rehab", "tendon", "ligament", "meniscus", "impingement",
    ]),
    ("device", [
        "手表", "手环", "体脂秤", "截图", "健康 app", "health app", "watch", "garmin",
        "apple watch", "华为", "小米", "oppo", "vivo", "三星", "zepp", "coros", "health connect",
    ]),
    ("bodycomp", [
        "体脂", "体脂率", "瘦体重", "肌肉量", "去脂体重", "bioimpedance", "bia",
        "dxa", "body fat", "lean mass", "body composition",
    ]),
    ("nutrition", [
        "吃", "热量", "蛋白", "碳水", "脂肪", "饮食", "餐", "食物", "营养", "纤维",
        "kcal", "macro", "protein", "carb", "fat", "diet", "fiber", "food", "nutrition",
        "meal", "calorie",
    ]),
    ("training", [
        "训练", "动作", "组", "次数", "rir", "rm", "增肌", "力量", "计划", "深蹲",
        "卧推", "硬拉", "推举", "划船", "频率", "容量", "减载", "program", "hypertrophy",
        "strength", "volume", "deload", "frequency", "squat", "bench", "deadlift",
    ]),
]

KIND_LABELS = {
    "training": "训练/计划",
    "nutrition": "饮食/营养",
    "supplement": "补剂",
    "pain": "疼痛/康复",
    "device": "设备/数据字段",
    "bodycomp": "体成分",
    "general": "通用健康/运动",
}

# 只为检索补英文关键词，不做翻译承诺；agent 仍应按原文核对。
EN_TERMS = [
    ("蛋白粉", "whey protein"), ("乳清", "whey protein"), ("肌酸", "creatine"),
    ("咖啡因", "caffeine"), ("补剂", "supplement"), ("肾脏", "kidney"), ("肾", "kidney"),
    ("肝脏", "liver"), ("血压", "blood pressure"), ("血糖", "blood glucose"),
    ("糖尿病", "diabetes"), ("胆固醇", "cholesterol"), ("痛风", "gout"),
    ("怀孕", "pregnancy"), ("妊娠", "pregnancy"), ("睡眠", "sleep"),
    ("深蹲", "squat"), ("卧推", "bench press"), ("硬拉", "deadlift"),
    ("推举", "overhead press"), ("划船", "row"), ("引体", "pull-up"),
    ("增肌", "muscle hypertrophy"), ("减脂", "fat loss"), ("力量", "strength"),
    ("有氧", "aerobic"), ("拉伸", "stretching"), ("肩", "shoulder"),
    ("膝", "knee"), ("腰", "lower back"), ("肘", "elbow"), ("腕", "wrist"),
    ("体脂", "body fat"), ("瘦体重", "lean mass"), ("肌肉量", "muscle mass"),
    ("热量", "calorie"), ("蛋白", "protein"), ("碳水", "carbohydrate"),
    ("脂肪", "fat"), ("纤维", "fiber"), ("维生素", "vitamin"), ("铁", "iron"),
    ("钙", "calcium"), ("手表", "wearable watch"), ("体脂秤", "body fat scale"),
]


def _english_hint(topic, kind):
    bits = []
    for zh, en in EN_TERMS:
        if zh and zh in topic and en not in bits:
            # 先匹配“蛋白粉→whey protein”，不要再叠加泛词“protein”
            if any(en in b for b in bits):
                continue
            bits.append(en)
    if not bits:
        bits.append({
            "training": "resistance training",
            "nutrition": "nutrition diet",
            "supplement": "dietary supplement",
            "pain": "pain rehabilitation",
            "device": "wearable health data",
            "bodycomp": "body composition",
            "general": "exercise health",
        }.get(kind, "exercise health"))
    return " ".join(bits)


def _now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _default_home():
    return os.environ.get("FITCOACH_HOME") or os.path.join(os.getcwd(), "fitcoach-data")


def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception:
        return default


def _deep_copy(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False))


def _load_default_config():
    seed = _read_json(SEED, None)
    if isinstance(seed, dict) and isinstance(seed.get("adapters"), dict):
        cfg = seed
        cfg.setdefault("principles", DEFAULT_CONFIG["principles"])
        cfg.setdefault("version", SCHEMA_VERSION)
        return cfg
    return _deep_copy(DEFAULT_CONFIG)


def _config_path(home):
    return os.path.join(home, "sources.json")


def _load_config(home):
    path = _config_path(home)
    cfg = _read_json(path, None)
    if not isinstance(cfg, dict):
        cfg = _load_default_config()
        source = "defaults"
    else:
        source = "local"
    if not isinstance(cfg.get("adapters"), dict):
        cfg["adapters"] = _deep_copy(DEFAULT_CONFIG["adapters"])
    cfg.setdefault("principles", DEFAULT_CONFIG["principles"])
    cfg.setdefault("version", SCHEMA_VERSION)
    return cfg, source, path


def _adapter_meta(aid):
    for a in CATALOG:
        if a["id"] == aid:
            return a
    return {"id": aid, "label": aid, "class": "unknown", "access": "unknown", "auth": "unknown"}


def _url(base, query):
    return base + urllib.parse.quote(query, safe="")


def classify(topic):
    low = topic.lower()
    for kind, words in KIND_RULES:
        for w in words:
            if w.lower() in low:
                return kind, "命中关键词「%s」" % w
    return "general", "未命中专科关键词，按通用问题处理"


def _queries_for(kind, topic):
    q = []
    # 纯中文问题用英文关键词查 PubMed；中英混合/英文问题保留原问题，避免机翻失真
    if re.search(r"[A-Za-z]", topic):
        en_topic = topic
    else:
        en_topic = _english_hint(topic, kind)
    official_zh = "%s 指南 共识 2024 2025 2026" % topic
    official_en = "%s guideline position stand 2024 2025 2026" % en_topic
    primary_en = "%s systematic review meta-analysis" % en_topic

    q.append({
        "id": "guideline_zh",
        "adapter": "host_web_search",
        "query": official_zh,
        "url": None,
        "purpose": "中文官方指南/学会共识/国家机构文件",
        "tier": "guideline",
        "required": True,
        "lang": "zh",
    })
    q.append({
        "id": "guideline_en",
        "adapter": "host_web_search",
        "query": official_en,
        "url": None,
        "purpose": "英文 position stand / guideline / 学会文件",
        "tier": "guideline",
        "required": True,
        "lang": "en",
    })
    q.append({
        "id": "pubmed_primary",
        "adapter": "pubmed",
        "query": primary_en,
        "url": _url("https://pubmed.ncbi.nlm.nih.gov/?term=", primary_en),
        "purpose": "系统综述/meta 分析；优先近 5 年",
        "tier": "primary",
        "required": kind != "device",
        "lang": "en",
    })

    if kind == "nutrition":
        q.append({
            "id": "food_database",
            "adapter": "openfoodfacts",
            "query": topic,
            "url": _url("https://world.openfoodfacts.org/cgi/search.pl?search_terms=", topic) + "&search_simple=1&action=process",
            "purpose": "包装食品/品牌营养标签；把食物名单独拿出来查，整句只作占位；没有结果就改用品牌官网或 USDA",
            "tier": "database",
            "required": False,
            "lang": "zh/en",
        })
        q.append({
            "id": "usda_fdc",
            "adapter": "usda_fdc",
            "query": topic,
            "url": "https://fdc.nal.usda.gov/",
            "purpose": "基础食材每 100 g 成分；把食物名单独拿出来查；中国食物优先本地表",
            "tier": "database",
            "required": False,
            "lang": "en",
        })
    if kind == "supplement":
        q.append({
            "id": "supplement_official",
            "adapter": "host_web_search",
            "query": "%s site:ods.od.nih.gov OR site:jissn.biomedcentral.com" % en_topic,
            "url": None,
            "purpose": "NIH ODS / ISSN 立场声明；不要用带货页做证据",
            "tier": "guideline",
            "required": True,
            "lang": "en",
        })
    if kind == "training":
        q.append({
            "id": "exercise_meta",
            "adapter": "wger",
            "query": en_topic,
            "url": _url("https://wger.de/api/v2/exercise-translation/?language=2&term=", en_topic),
            "purpose": "动作名称/肌群/器械元数据；先取 translation 的 exercise id，再查 exercise 详情",
            "tier": "database",
            "required": False,
            "lang": "en",
        })
    if kind == "pain":
        q.append({
            "id": "pain_guideline",
            "adapter": "host_web_search",
            "query": "%s rehabilitation guideline red flags" % topic,
            "url": None,
            "purpose": "康复指南与红旗；只用于分诊，不做诊断",
            "tier": "guideline",
            "required": True,
            "lang": "en",
        })
    if kind == "device":
        q.append({
            "id": "device_docs",
            "adapter": "host_web_search",
            "query": "%s 数据导出 字段 Apple Health Health Connect" % topic,
            "url": None,
            "purpose": "厂商/平台官方字段说明，解决单位与字段歧义",
            "tier": "guideline",
            "required": True,
            "lang": "zh/en",
        })
    if kind == "bodycomp":
        q.append({
            "id": "bodycomp_method",
            "adapter": "pubmed",
            "query": "bioelectrical impedance DXA body composition validation",
            "url": _url("https://pubmed.ncbi.nlm.nih.gov/?term=", "bioelectrical impedance DXA body composition validation"),
            "purpose": "体脂秤与 DXA 的方法学差异；只比同设备趋势",
            "tier": "primary",
            "required": True,
            "lang": "en",
        })
    if kind == "general":
        q.append({
            "id": "cochrane_review",
            "adapter": "cochrane",
            "query": en_topic,
            "url": _url("https://www.cochranelibrary.com/search?q=", en_topic),
            "purpose": "系统综述交叉验证；摘要免费，全文可能需订阅",
            "tier": "synthesis",
            "required": False,
            "lang": "en",
        })
    return q


def _source_ladder(kind):
    ladder = [
        {"tier": "local", "adapter": "local_files", "must": True,
         "what": "先读 profile/goals/plan/state/log 与 metrics brief"},
        {"tier": "guideline", "adapter": "host_web_search", "must": True,
         "what": "官方指南/学会立场声明/国家机构文件"},
        {"tier": "primary", "adapter": "pubmed", "must": kind != "device",
         "what": "系统综述/meta 分析；没有就读高质量 RCT"},
        {"tier": "crosscheck", "adapter": "europepmc/openalex/crossref", "must": False,
         "what": "换库交叉核对题录、DOI、年份；不把换库当第二项独立证据"},
    ]
    if kind == "nutrition":
        ladder.append({"tier": "database", "adapter": "usda_fdc/openfoodfacts", "must": False,
                       "what": "食物成分/包装标签；品牌以官方标签优先"})
    if kind == "training":
        ladder.append({"tier": "catalog", "adapter": "wger", "must": False,
                       "what": "动作元数据；不用于效果结论"})
    if kind == "device":
        ladder.append({"tier": "device", "adapter": "device_export", "must": True,
                       "what": "本机截图/导出；字段映射以官方说明为准"})
    return ladder


def _conflict_policy():
    return [
        "指南/立场声明 > 系统综述/meta > 单项 RCT > 观察研究 > 机制/专家意见 > 商业内容。",
        "先看人群、干预、对照、结局是否与用户情况匹配；不匹配就不能直接套。",
        "指南更新与旧 meta 冲突时，优先最新版指南，并把旧证据作为背景。",
        "两个来源结论不一致时并列展示，不取平均、不挑支持自己观点的一条。",
        "只有摘要/新闻稿时标 abstract-only；不能写成“研究证明”。",
        "商业品牌页只用于营养成分/配料表，不用于功效结论。",
    ]


def _safety_note(kind):
    notes = {
        "pain": "疼痛问题先做红旗筛查；不诊断、不读片子、不给康复处方。胸痛、晕厥、异常呼吸困难、静息剧痛、放射痛、酱油色尿 → 停练就医。",
        "supplement": "补剂先看药物相互作用、肾功能、孕期/哺乳、比赛反兴奋剂要求；不推销、不开处方。",
        "nutrition": "不鼓励极端断食、脱水减重、长期低于 BMR 的缺口；品牌营养先看官方标签。",
        "bodycomp": "体脂秤绝对值误差大；只比同设备、同条件趋势；不把 BIA 当 DXA。",
        "device": "截图先裁掉姓名/手机号/二维码；原始健康数据不上传外部 API。",
        "training": "疼痛 >5/10、持续加重或夜间痛 → 该动作减量/停练并转诊；不用 ACWR/HRV 自动改计划。",
        "general": "不是医疗建议；有疾病、用药、妊娠、术后、进食障碍时按 03-safety.md 转诊。",
    }
    return notes.get(kind, notes["general"])


def build_plan(topic, kind="auto"):
    topic = (topic or "").strip()
    if not topic:
        raise ValueError("--topic 不能为空")
    if kind == "auto":
        kind, why = classify(topic)
    else:
        if kind not in KIND_LABELS:
            raise ValueError("--kind 必须是 auto/%s" % "/".join(KIND_LABELS))
        why = "用户指定类型"
    queries = _queries_for(kind, topic)
    minimum = 1 if kind == "device" else 2
    return {
        "ok": True,
        "schema_version": SCHEMA_VERSION,
        "topic": topic,
        "kind": kind,
        "kind_label": KIND_LABELS[kind],
        "why": why,
        "local_first": "先跑 metrics brief --json；本地事实优先于任何外部来源。",
        "minimum_independent_sources": minimum,
        "minimum_applies_to": "改变计划或给出新结论时；设备字段映射只需 1 份官方说明。",
        "single_source_label": "单源未交叉验证",
        "source_ladder": _source_ladder(kind),
        "queries": queries,
        "conflict_policy": _conflict_policy(),
        "evidence_levels": "A 多项 RCT/meta 一致；B 单项高质量 RCT/一致观察；C 专家共识/机制/弱证据；D 个案/商业宣传，不进入决策。",
        "safety_note": _safety_note(kind),
        "citation_format": "结论 | 级别 | 来源（作者/机构/年） | DOI 或 URL | 适用人群 | 与本用户的差异",
        "next_actions": [
            "跑 metrics brief --json，确认本地事实与数据缺口",
            "只执行标 required=true 的查询；用宿主搜索/抓取工具实际打开原文",
            "核对标题、年份、研究设计、人群、结局；不要只看搜索摘要",
            "用 sources.py record 记录每条来源；至少两条独立来源才改计划",
            "回答时写清“结论/证据/与你情况的差异/不确定点”",
        ],
        "optional_interfaces": "先跑 sources.py catalog；再跑 sources.py check 看本地配置。没有接口就降级为包内 05-evidence.md，并明确说明未实时检索。",
    }


def cmd_catalog(args):
    cfg, source, path = _load_config(args.home)
    items = []
    for a in CATALOG:
        item = dict(a)
        c = cfg["adapters"].get(a["id"], {})
        item["enabled"] = bool(c.get("enabled", a.get("enabled_by_default", False)))
        item["provider"] = c.get("provider", a.get("access"))
        item["base_url"] = c.get("base_url", a.get("base_url", ""))
        items.append(item)
    data = {
        "ok": True,
        "schema_version": SCHEMA_VERSION,
        "source_file": path,
        "source_origin": source,
        "principles": cfg["principles"],
        "adapters": items,
        "note": "catalog 只列能力与接口，不代表已经联网或已经检索。",
    }
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("多来源接口清单（%d 项）" % len(items))
        for a in items:
            print("- %-16s %s | %s | 默认%s" % (a["id"], a["label"], a["access"], "开" if a["enabled"] else "关"))
        print("\n配置文件: %s (%s)" % (path, source))


def cmd_check(args):
    cfg, source, path = _load_config(args.home)
    rows = []
    for a in CATALOG:
        c = cfg["adapters"].get(a["id"], {})
        enabled = bool(c.get("enabled", a.get("enabled_by_default", False)))
        auth = c.get("auth", a.get("auth"))
        key_env = c.get("api_key_env") or a.get("api_key_env")
        email_env = c.get("email_env") or a.get("email_env")
        key_present = None
        if key_env:
            key_present = bool(os.environ.get(key_env))
        if not enabled:
            status = "disabled"
            next_step = "需要时在 sources.json 把 enabled 改为 true"
        elif a["access"] == "宿主工具":
            status = "host-dependent"
            next_step = "在宿主确认有 web_search / fetch 能力；没有就降级"
        elif auth == "subscription":
            status = "needs-access"
            next_step = "确认机构订阅；读不到全文就只用摘要"
        elif auth == "api_key" and key_env and not key_present:
            status = "needs-key"
            next_step = "设置环境变量 %s（不要写进技能包）" % key_env
        elif a["id"] == "custom_json" and not c.get("base_url"):
            status = "needs-config"
            next_step = "在 sources.json 的 custom_json.base_url 填入只读 HTTPS 地址"
        elif a["id"] == "device_export":
            status = "ready"
            next_step = "用户发截图/导出文件；先 preview"
        elif auth == "none" and key_env and not key_present:
            status = "ready"
            next_step = "可选 key 未设置；无 key 也可用，限速更低"
        else:
            status = "ready"
            next_step = "可用；只查通用词，不上传个人数据"
        rows.append({
            "id": a["id"],
            "label": a["label"],
            "enabled": enabled,
            "auth": auth,
            "key_env": key_env,
            "key_present": key_present,
            "email_env": email_env,
            "email_present": bool(os.environ.get(email_env)) if email_env else None,
            "status": status,
            "next_step": next_step,
        })
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    data = {
        "ok": True,
        "schema_version": SCHEMA_VERSION,
        "source_file": path,
        "source_origin": source,
        "served_at": _now(),
        "summary": counts,
        "adapters": rows,
        "privacy_note": "check 只读配置与环境变量，不联网、不上传任何数据。",
    }
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("接口配置检查（%s）" % ("本地 sources.json" if source == "local" else "内置默认"))
        for r in rows:
            print("- %-16s %-14s %s" % (r["id"], r["status"], r["next_step"]))
        print("\n汇总: " + ", ".join("%s=%d" % (k, v) for k, v in sorted(counts.items())))


def cmd_init(args):
    os.makedirs(args.home, exist_ok=True)
    path = _config_path(args.home)
    if os.path.exists(path) and not args.force:
        data = {"ok": True, "created": False, "path": path,
                "note": "sources.json 已存在；加 --force 才覆盖"}
        print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else data["note"])
        return
    cfg = _load_default_config()
    cfg["updated_at"] = _now()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    data = {"ok": True, "created": True, "path": path,
            "note": "已写入默认配置；API key 只放环境变量，不要写进文件"}
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else data["note"])


def _parse_sets(items):
    out = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError("--set 需要 key=value: %s" % item)
        k, v = item.split("=", 1)
        k = k.strip()
        if not k:
            raise ValueError("--set 的 key 不能为空")
        out[k] = v
    return out


def cmd_record(args):
    vals = _parse_sets(args.set)
    required = ["question", "source", "level", "takeaway"]
    missing = [k for k in required if not vals.get(k)]
    if missing:
        raise ValueError("缺少必填字段: %s" % ", ".join(missing))
    level = vals["level"].strip().upper()
    if level not in ("A", "B", "C", "D"):
        raise ValueError("level 必须是 A/B/C/D")
    allowed = {"question", "source", "level", "takeaway", "url", "doi", "year",
               "population", "applies_to", "accessed_at", "notes"}
    extra = [k for k in vals if k not in allowed]
    if extra:
        raise ValueError("不认识的字段: %s" % ", ".join(extra))
    os.makedirs(args.home, exist_ok=True)
    path = os.path.join(args.home, "evidence.jsonl")
    rec = {
        "ts": _now(),
        "question": vals["question"],
        "source": vals["source"],
        "level": level,
        "takeaway": vals["takeaway"],
        "url": vals.get("url") or None,
        "doi": vals.get("doi") or None,
        "year": vals.get("year") or None,
        "population": vals.get("population") or None,
        "applies_to": vals.get("applies_to") or None,
        "accessed_at": vals.get("accessed_at") or _now(),
        "notes": vals.get("notes") or None,
    }
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
    data = {"ok": True, "record": rec, "path": path,
            "note": "已追加；下一步确认是否还有第二条独立来源"}
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else
          "已记录 [%s] %s" % (level, vals["source"]))


def cmd_list(args):
    path = os.path.join(args.home, "evidence.jsonl")
    records = []
    skipped = 0
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except Exception:
                    skipped += 1
    limit = max(1, int(args.limit))
    shown = records[-limit:]
    levels = {}
    sources = {}
    for r in records:
        levels[r.get("level", "?")] = levels.get(r.get("level", "?"), 0) + 1
        sources[r.get("source", "?")] = sources.get(r.get("source", "?"), 0) + 1
    data = {
        "ok": True,
        "path": path,
        "count": len(records),
        "skipped": skipped,
        "summary": {"levels": levels, "sources": sources},
        "records": shown,
    }
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("证据记录 %d 条（显示最近 %d 条）" % (len(records), len(shown)))
        for r in shown:
            print("- [%s] %s | %s | %s" % (r.get("level"), r.get("source"), r.get("question"), r.get("takeaway")))
        if skipped:
            print("跳过损坏行: %d" % skipped)


def build_parser():
    p = argparse.ArgumentParser(prog="sources.py", description="fitcoach-portable 多来源检索路由与可选接口")
    p.add_argument("--home", default=_default_home(), help="数据目录；默认 $FITCOACH_HOME 或 ./fitcoach-data")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("catalog", help="列出可选来源与接口")
    s.set_defaults(func=cmd_catalog)

    s = sub.add_parser("plan", help="为问题生成多来源检索计划")
    s.add_argument("--topic", required=True, help="要查的问题或主题")
    s.add_argument("--kind", default="auto",
                   choices=["auto", "training", "nutrition", "supplement", "pain", "device", "bodycomp", "general"])
    s.set_defaults(func=lambda a: _print_plan(build_plan(a.topic, a.kind), a))

    s = sub.add_parser("check", help="检查接口配置（不联网）")
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("init", help="写入默认 sources.json")
    s.add_argument("--force", action="store_true", help="覆盖已有配置")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("record", help="追加一条证据记录")
    s.add_argument("--set", action="append", help="key=value，可多次；必填 question/source/level/takeaway")
    s.set_defaults(func=cmd_record)

    s = sub.add_parser("list", help="列出证据记录")
    s.add_argument("--limit", default=20, help="显示最近 N 条，默认 20")
    s.set_defaults(func=cmd_list)

    for sp in sub.choices.values():
        sp.add_argument("--home", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    return p


def _print_plan(data, args):
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    print("主题: %s" % data["topic"])
    print("类型: %s（%s）" % (data["kind_label"], data["why"]))
    print("最低独立来源: %d（%s）" % (data["minimum_independent_sources"], data["minimum_applies_to"]))
    print("\n检索步骤:")
    for item in data["source_ladder"]:
        print("- [%s] %s%s: %s" % (item["tier"], item["adapter"],
                                   "（必做）" if item["must"] else "（可选）", item["what"]))
    print("\n查询清单:")
    for q in data["queries"]:
        print("- %s%s | %s | %s" % ("[必做] " if q["required"] else "[可选] ", q["query"],
                                    q["adapter"], q["purpose"]))
        if q.get("url"):
            print("  %s" % q["url"])
    print("\n安全: %s" % data["safety_note"])
    print("提示: 这只是检索计划；必须实际打开来源，再用 sources.py record 记录。")


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except Exception as e:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2))
            sys.exit(2)
        raise


if __name__ == "__main__":
    main()
