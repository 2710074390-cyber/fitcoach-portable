# 11 · 多来源检索与可选接口

这份文件解决一个具体问题：**技能包不能只靠内置的 16 条方法学结论，也不能只搜一个网页就改计划。**

`references/05-evidence.md` 是随包基线，不是实时检索结果。遇到新问题、新证据、品牌食品、补剂、疼痛、设备字段时，按本文件走“本地事实 → 官方指南 → 系统综述 → 数据库 → 记录证据”的顺序。

两条铁律：

1. **本地事实优先**：用户自己的 `profile/goals/plan/state/log` 与 `metrics brief` 高于任何外部网页。
2. **没有第二来源不改计划**：只看到一个来源时，明确标“单源未交叉验证”，只做讨论，不自动改 `plan.json`。

---

## 1. 来源阶梯

| 层级 | 来源 | 能回答什么 | 不能回答什么 | 默认级别 |
|---|---|---|---|---|
| 1 | 本地档案/日志/设备导出 | 用户实际练了什么、吃了什么、体重趋势、数据缺口 | 不能回答“一般人群的最佳做法” | 事实源，不分级 |
| 2 | 官方指南/学会立场声明/国家机构 | 推荐范围、筛查红线、公共卫生口径 | 不解决个体细节 | A/B |
| 3 | 系统综述 / meta 分析 | 某个干预的整体效果、剂量-反应 | 不解决单个动作技术细节 | A/B |
| 4 | 单项 RCT / 高质量队列 | 特定人群、特定方案 | 不能外推到所有人 | B |
| 5 | 机制研究 / 专家共识 / 教科书 | 解释原理、补足空白 | 不能单独作为改计划依据 | C |
| 6 | 社区帖 / 博主 / 商业软文 / 带货页 | 线索、体验、动作名称 | 不能作为证据 | D，不进入决策 |

**用法**：改变计划或给出新结论，至少两条**独立**来源，其中至少一条来自第 2 或第 3 层。两条来源不能是同一篇文章的新闻稿、摘要和转载。

---

## 2. 问题类型路由

| 问题类型 | 先查 | 再查 | 最低来源 | 输出注意 |
|---|---|---|---|---|
| 训练/计划/动作 | ACSM、NSCA、ISSN 立场声明；PubMed 系统综述 | wger 只查动作名称/肌群/器械；不用于效果结论 | 2 | 写清训练年龄、器械、疼痛限制；不要拿运动员研究直接套新手 |
| 饮食/热量/宏量 | 中国居民膳食指南、WHO、USDA/HHS 指南 | PubMed 蛋白质/纤维/能量平衡综述；食物成分库 | 2 | 品牌食品以官方营养标签优先；估算给范围与置信度 |
| 补剂 | NIH ODS、ISSN 立场声明 | PubMed 系统综述；Cochrane | 2 | 先查药物相互作用、肾功能、孕期、反兴奋剂；不推销 |
| 疼痛/康复 | 康复指南、红旗清单 | PubMed 综述；必要时转诊 | 1 份指南 + 红旗筛查 | 不诊断、不读片子、不给康复处方；红旗直接停练就医 |
| 设备/截图字段 | 厂商/平台官方字段说明 | 本地截图/导出；`07`/`09` 字段映射 | 1 份官方说明 | 单位、日期、哪次运动有歧义先问；不上传原始健康数据 |
| 体成分 | DXA/BIA 方法学综述 | 本地同设备、同条件趋势 | 2 | 只比趋势；不把体脂秤绝对值当 DXA |
| 通用健康/运动 | 官方指南/机构页面 | Cochrane、PubMed 综述 | 2 | 不把相关当因果；不写成“研究证明” |

---

## 3. 一次标准检索怎么走

### 第 1 步：先读本地事实

```bash
python3 <skill_dir>/scripts/coach.py metrics brief --json
```

把计划版本、近 7 天训练、体重趋势、睡眠、饮食覆盖、数据缺口先拿出来。**外部资料不能覆盖这些事实。**

### 第 2 步：生成检索计划

```bash
python3 <skill_dir>/scripts/sources.py plan --topic "蛋白粉对肾脏有没有负担" --json
```

输出里有：

- `kind`：`training / nutrition / supplement / pain / device / bodycomp / general`
- `source_ladder`：先查什么、哪些必做、哪些可选
- `queries`：每条查询的 `adapter`、`query`、`url`、`required`
- `minimum_independent_sources`：改计划所需的最低独立来源数
- `safety_note`：该类问题的安全边界

**重要**：`sources.py plan` 只生成“该查什么”，不等于已经查过。必须用宿主工具实际执行 `required=true` 的查询，并打开原文。

### 第 3 步：执行查询

按 `adapter` 选择宿主能力，不要死记工具名：

| adapter | 实际动作 | 没有这个能力时 |
|---|---|---|
| `host_web_search` | 用宿主网页搜索查指南/机构页面 | 让用户贴链接/PDF，或降级到 `05-evidence.md` |
| `host_page_fetch` | 打开网页、PDF、品牌营养页 | 让用户复制正文/截图 |
| `pubmed` | E-utilities 或 PubMed MCP | 用 Europe PMC/OpenAlex，或让用户给 DOI |
| `europepmc/openalex/crossref` | 交叉核对题录、DOI、年份 | 跳过，标“未核对 DOI” |
| `usda_fdc/openfoodfacts` | 查食物成分/包装标签 | 用本地 `foods.json` 或品牌官方标签 |
| `wger` | 查动作名称/肌群/器械 | 用本地 `exercises.json` 或让用户确认动作名 |
| `device_export` | 读本地截图/导出文件 | 让用户发截图，先 `--preview` |
| `custom_json` | 读取只读计划/数据 URL | 让用户粘贴 JSON |

### 第 4 步：打开并核对

每一条来源至少核对：

- 标题、作者/机构、年份、期刊/网站
- 研究设计：指南 / 系统综述 / RCT / 观察 / 机制 / 商业内容
- 人群：训练年限、年龄、性别、疾病、体重状态
- 干预与对照：剂量、频率、时长
- 结局：力量、围度、体重、体脂、疼痛、依从性
- 利益冲突/商业赞助
- 是否只看得到摘要

**没打开的页面不算来源。** 只看到搜索摘要时，写 `abstract-only`，不能写“研究证明”。

### 第 5 步：记录证据

```bash
python3 <skill_dir>/scripts/sources.py record \
  --set question="蛋白粉对肾脏有没有负担" \
  --set source="NIH Office of Dietary Supplements" \
  --set level=B \
  --set year=2024 \
  --set url="https://ods.od.nih.gov/" \
  --set takeaway="健康人群在推荐蛋白摄入范围内，没有明确证据显示乳清蛋白会损伤肾功能" \
  --set applies_to="无慢性肾病的健康训练者"
```

字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `question` | 是 | 这次要回答的问题 |
| `source` | 是 | 机构/作者/文章名，不要只写“网上” |
| `level` | 是 | A/B/C/D |
| `takeaway` | 是 | 一句话结论，不抄大段原文 |
| `url` / `doi` | 否 | 至少有一个可追溯标识 |
| `year` | 否 |  publication year |
| `population` | 否 | 研究人群 |
| `applies_to` | 否 | 适用于用户的哪一部分 |
| `notes` | 否 | 摘要级、利益冲突、局限 |

记录写到 `fitcoach-data/evidence.jsonl`，append-only；`list` 可复查。这样跨对话不用重复搜同一问题，也能审计“当时凭什么改计划”。

### 第 6 步：综合回答

固定四段：

1. **结论**：一句话，能执行。
2. **证据**：2–3 条来源，标级别、年份、DOI/URL。
3. **与你情况的差异**：人群、器械、疼痛、体重、饮食限制。
4. **不确定点**：单源、摘要级、外推、品牌数据缺失。

不要把所有搜到的内容倒给用户；只留支持这个决定的证据。

---

## 4. 证据级别与引用格式

| 级别 | 定义 | 能不能自动改计划 |
|---|---|---|
| A | 多项 RCT/meta 一致，或权威指南强推荐 | 可以，但仍需本地数据支持 |
| B | 单项高质量 RCT、一致观察研究、权威指南弱推荐 | 可以，标注不确定性 |
| C | 专家共识、机制、弱证据、方法学争议 | 只做讨论/提示，不单独改计划 |
| D | 个案、商业宣传、带货页、无来源社媒 | 不采用 |

引用格式：

```text
结论 | 级别 | 来源（作者/机构/年） | DOI 或 URL | 适用人群 | 与本用户的差异
```

示例：

```text
每肌群每周约 10 组是增肌起点，20 组内仍有递增收益 | A | Schoenfeld 2017, J Sports Sci | doi:10.1080/02640414.2016.1210192 | 有训练经验的成人 | 用户当前股四头肌仅 1 组，低于起点；但需先确认动作与 RIR 记录
```

**不要编 DOI、作者、年份、期刊名。** 记不清就只写机构/页面标题，或标注“题录未核对”。

---

## 5. 冲突、缺失与失败

### 5.1 来源冲突

优先级：

```text
最新版官方指南/立场声明
  > 高质量系统综述/meta
  > 单项 RCT
  > 观察研究
  > 机制/专家意见
  > 商业内容
```

但不能机械套优先级：

- 指南针对的是大众，用户是特殊人群（孕期、术后、肾病、进食障碍）→ 以专科指南/医生意见为准。
- 新指南可能基于旧综述；看指南的参考文献截止日期。
- 两项系统综述结论相反 → 并列展示，说明纳入研究/人群/剂量差异，不取平均。
- 一项研究只有摘要 → 标 `abstract-only`，不写成确定结论。

### 5.2 查不到 / 打不开

- 没有搜索工具：明确说“当前宿主没有检索接口，以下基于包内基线”，不要假装搜过。
- 付费墙：只用摘要，标注“全文未获取”；不要引用看不到的结果。
- 中文指南找不到：查国家卫健委、中国营养学会、中华医学会；仍找不到就说明“未找到中文官方口径”。
- 品牌食品查不到：让用户拍营养标签；没有标签就用同类食物范围估算，标置信度。
- 设备字段查不到：以厂商 App 实际页面为准，先 `--preview` 让用户核对。

### 5.3 翻译与检索词

- 中文问题先查中文指南；同时用英文关键词查 PubMed/Europe PMC。
- 不要逐字机翻研究标题；保留英文原题，中文只做解释。
- 检索词从“问题”拆成“人群 + 干预 + 结局”：如“健康成人 + 乳清蛋白 + 肾功能”。
- 运动动作保留英文常用名（squat / bench press / deadlift），避免中文别名漏检。

---

## 6. 可选接口清单

先看清单：

```bash
python3 <skill_dir>/scripts/sources.py catalog --json
```

再看本机配置：

```bash
python3 <skill_dir>/scripts/sources.py check --json
```

`check` 只读 `fitcoach-data/sources.json` 和环境变量，不联网。

### 6.1 内置/宿主接口

| id | 接口 | 访问方式 | 认证 | 最适合 | 失败回退 |
|---|---|---|---|---|---|
| `local_files` | 本地档案/日志 | 文件 | 无 | 用户事实、趋势、计划版本 | 无 |
| `host_web_search` | 宿主网页搜索 | 宿主工具 | 宿主 | 指南、机构页、品牌信息 | 用户贴链接/PDF |
| `host_page_fetch` | 宿主网页/PDF 抓取 | 宿主工具 | 宿主 | 打开原文、核对表格 | 用户复制正文 |
| `device_export` | 健康 App 截图/导出 | 本地文件 | 用户所有 | Apple Health / 安卓健康 | 手工口述 |

**宿主工具按能力找，不按名字找**：能返回网页结果的就算 `host_web_search`；能打开 URL/PDF 的就算 `host_page_fetch`。不同宿主叫法不同，不要因为工具名不叫 `web_search` 就说没有。

### 6.2 文献接口

| id | 接口 | 访问方式 | 认证 | 说明 |
|---|---|---|---|---|
| `pubmed` | PubMed / NCBI E-utilities | REST / MCP | 无；可选 `NCBI_API_KEY` | 无 key 限速 3 请求/秒；有 key 10 请求/秒；可加 `NCBI_EMAIL` |
| `europepmc` | Europe PMC | REST | 无 | 开放获取全文较多，适合交叉核对 |
| `openalex` | OpenAlex | REST | 无 | 跨库检索、引用关系 |
| `crossref` | Crossref | REST | 无 | 核对 DOI/期刊/年份 |
| `cochrane` | Cochrane Library | 网页 | 机构订阅 | 摘要免费，全文可能付费 |

常用端点：

```text
PubMed esearch:
https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term=...&retmode=json

Europe PMC:
https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=...&format=json

OpenAlex:
https://api.openalex.org/works?search=...

Crossref:
https://api.crossref.org/works?query=...
```

### 6.3 食物/动作数据库

| id | 接口 | 访问方式 | 认证 | 说明 |
|---|---|---|---|---|
| `usda_fdc` | USDA FoodData Central | REST | `FDC_API_KEY` | 基础食材/美国包装食品；免费 key；中国食物优先本地表 |
| `openfoodfacts` | Open Food Facts | REST | 无 | 包装食品条码/品牌；社区数据，必须回看标签 |
| `wger` | wger 动作库 | REST | 无 | 动作名称/肌群/器械元数据；AGPL 代码不复制，数据 CC-BY-SA |

常用端点：

```text
USDA FDC:
https://api.nal.usda.gov/fdc/v1/foods/search?api_key=...&query=...

Open Food Facts:
https://world.openfoodfacts.org/cgi/search.pl?search_terms=...&search_simple=1&action=process

wger:
https://wger.de/api/v2/exercise-translation/?language=2&term=...
（拿到 exercise id 后再查 https://wger.de/api/v2/exercise/<id>/ 取肌群/器械）
```

**API key 只放环境变量**，不要写进 `sources.json`、技能包、聊天正文或截图。`check` 会告诉你缺哪个变量，不会读取 key 内容。

### 6.4 自定义只读 JSON

`custom_json` 用于：

- 用户自己的计划链接（手机面板导入 `plan.json`）
- 只读的训练/营养数据端点
- 内部工作流的 JSON 输出

配置示例：

```json
{
  "adapters": {
    "custom_json": {
      "enabled": true,
      "provider": "custom",
      "auth": "none",
      "base_url": "https://example.com/fitcoach/plan.json"
    }
  }
}
```

**只读、无 token、无个人数据**。不要把带签名的私有链接、token、健康记录放进技能包。

---

## 7. 配置 `sources.json`

初始化：

```bash
python3 <skill_dir>/scripts/sources.py init
```

会写到 `fitcoach-data/sources.json`。默认：

- `host_web_search` / `host_page_fetch`：开（但是否真的可用取决于宿主）
- `pubmed`：开（无 key 可用）
- `device_export`：开（用户本地数据）
- `usda_fdc` / `openfoodfacts` / `wger` / `europepmc` / `openalex` / `crossref` / `cochrane` / `custom_json`：关，按需开

最小配置片段：

```json
{
  "version": 1,
  "adapters": {
    "host_web_search": {"enabled": true, "provider": "host", "auth": "host"},
    "pubmed": {"enabled": true, "provider": "ncbi_eutils", "auth": "none"},
    "openfoodfacts": {"enabled": true, "provider": "openfoodfacts", "auth": "none"},
    "usda_fdc": {"enabled": true, "provider": "usda", "auth": "api_key", "api_key_env": "FDC_API_KEY"}
  }
}
```

`check` 的状态含义：

| 状态 | 含义 | 下一步 |
|---|---|---|
| `ready` | 已启用且当前可用 | 直接查 |
| `host-dependent` | 依赖宿主工具 | 确认宿主有搜索/抓取；没有就降级 |
| `needs-key` | 需要 API key 但环境变量缺失 | 设置环境变量，不要写进文件 |
| `needs-config` | 已启用但 `base_url` 等必填项为空 | 在 `sources.json` 补齐配置 |
| `needs-access` | 需要订阅/机构权限 | 只用摘要或换开放来源 |
| `disabled` | 未启用 | 需要时改 `enabled` |

---

## 8. 证据记录 `evidence.jsonl`

```bash
python3 <skill_dir>/scripts/sources.py record --set question=... --set source=... --set level=B --set takeaway=...
python3 <skill_dir>/scripts/sources.py list --json --limit 20
```

- append-only，不覆盖历史。
- 一条记录只对应一个来源；同一问题两条来源就记两条。
- `level` 用 A/B/C/D；D 不进入决策。
- `url`/`doi` 至少有一个，方便未来复查；都没有就写 `notes="题录未核对"`。
- 不要把用户姓名、体重、病历、截图路径写进 `question`/`takeaway`；只写通用问题。

---

## 9. 隐私与安全边界

- 外部搜索只发**通用关键词**：疾病名、动作名、食物名、补剂名；不发姓名、手机号、完整档案、日志、截图、token。
- 不把 `fitcoach-data/` 上传到任何第三方 API。
- API key 只放环境变量；不要写进 `sources.json`、技能包、分享链接。
- 引用第三方数据遵守许可：wger 数据 CC-BY-SA 需署名；Open Food Facts 为 ODbL；USDA FDC 公共领域；Cochrane 摘要/全文按订阅条款。
- 医疗边界不变：不诊断、不读片子、不开药、不给类固醇/SARMs/减重药方案；红旗直接转诊。

---

## 10. 最小检查清单

- [ ] 先跑了 `metrics brief`，本地事实没有被外部来源覆盖
- [ ] 用 `sources.py plan` 选对了问题类型
- [ ] 至少执行了所有 `required=true` 的查询
- [ ] 改计划有 **2 条独立来源**，其中 1 条是指南/立场声明/系统综述
- [ ] 每条来源都实际打开过，不是只看搜索摘要
- [ ] 标了证据级别、年份、DOI/URL、适用人群
- [ ] 冲突没有取平均，而是并列说明
- [ ] 用 `sources.py record` 留了记录
- [ ] 没有编 DOI/作者/年份
- [ ] 没有上传个人健康数据
- [ ] 疼痛/补剂/特殊人群已过安全边界
