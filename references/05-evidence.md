# 05 · 证据与口径来源

> 本文件是随包基线，不是实时检索结果。遇到新问题、新证据、品牌食品、设备字段，按 `11-research-and-interfaces.md` 走多来源检索；只有本文件一条，不足以单独改计划。

分级：**A** 多项 RCT/ meta 一致；**B** 单项高质量 RCT 或一致的观察研究；**C** 专家共识/机制/弱证据；**D** 个案/商业宣传（不采用）。

本技能只把 A/B 写进自动决策，C 只作为讨论与提示，D 不进入脚本。

| # | 结论 | 级别 | 主要来源 | 在本技能中的用法 |
|---|---|---|---|---|
| 1 | 每周每肌群约 10 组是增肌的起点，约 20 组内仍有递增收益，超过个体 MRV 只增疲劳 | A | Schoenfeld BJ, Ogborn D, Krieger JW. *J Sports Sci* 2017;35(11):1073–1082（剂量-反应 meta） | 容量地标 MEV/MAV/MRV；低于 MEV 优先加量 |
| 2 | 容量相等时，练到力竭并不优于留 1–3 次储备 | A | Refalo MC et al. *Sports Med* 2023（proximity-to-failure meta） | 默认 RIR 1–3；RIR 0–1 只用于孤立动作/测试 |
| 3 | 蛋白质 1.6 g/kg/日附近达平台，置信上限约 2.2 g/kg/日 | A | Morton RW et al. *Br J Sports Med* 2018;52:376–384 | 增肌默认 1.8；减脂 2.0–2.2 |
| 4 | 减脂期较高蛋白（约 2.3–3.1 g/kg 去脂体重）有助于保留瘦体重 | B | Helms ER et al. *JISSN* 2014;11:20（自然健美备赛建议） | 减脂期蛋白上调；按去脂体重换算 |
| 5 | 自然训练者的推荐减重速率约 0.5–1.0%/周；过快损害表现与瘦体重 | B | Helms 2014；Garthe I et al. *Int J Sport Nutr Exerc Metab* 2011（0.7 vs 1.4%/周） | `metrics rate` 的减脂带 −0.3 至 −1.0 kg/周 |
| 6 | 增肌期小幅热量盈余即可，速率约 0.25–0.5%/周；热量盈余不是越大越好 | C | Slater GJ et al. *Front Nutr* 2019（能量盈余与增肌）；Iraki J et al. 2019 | 增肌带 +0.1–0.6 kg/周；每 2 周 ±150 kcal 微调 |
| 7 | 每餐约 0.4 g/kg 蛋白、每日 3–5 餐，优于单餐集中摄入 | B | Schoenfeld BJ, Aragon AA. *JISSN* 2018;15:10 | 分餐建议；不强制精确到克 |
| 8 | Mifflin-St Jeor 在一般人群的静息能量估算较准；肥胖者用总体重会高估 | B | Mifflin MD et al. *Am J Clin Nutr* 1990; Frankenfield D et al. *J Am Diet Assoc* 2005（RMR 公式比较） | 默认 Mifflin；BMI≥30 且有 lean mass 时用 Katch |
| 9 | 减重后存在适应性产热，TDEE 低于公式预测 | B | Trexler ET et al. *JISSN* 2014;11:17（metabolic adaptation） | 用 2 周体重实测校准，不迷信公式 |
| 10 | Epley 公式在 ≤5–8 次时较可靠，>10 次明显高估 1RM | C | Epley 1985；NSCA *Essentials of Strength Training*, 4th ed | `metrics e1rm` 在 >10 次标 `reliability: low` |
| 11 | 肌酸 3–5 g/日安全且对力量/瘦体重有小幅获益 | A | Kreider RB et al. *JISSN* 2017;14:18（ISSN position stand） | 仅作为可选基础补剂提及，不主动推销 |
| 12 | 咖啡因 3–6 mg/kg 可改善力量与耐力表现，但影响睡眠 | A | Guest NS et al. *JISSN* 2021;18:1（ISSN position stand） | 训练前可选；睡眠差时建议停 |
| 13 | 膳食纤维 25–35 g/日与代谢/肠道健康相关 | B | *Dietary Guidelines for Americans* 2020–2025 | 默认范围；缓慢增加 |
| 14 | 睡眠不足与运动损伤风险升高相关（非因果） | B | Milewski MD et al. *J Pediatr Orthop* 2014；睡眠与运动表现综述 | 睡眠 <6.5 h 触发减载提案 |
| 15 | ACWR 作为损伤预测工具存在概念与统计缺陷，不宜自动调计划 | B | Impellizzeri FM et al. *Int J Sports Physiol Perform* 2020（ACWR pitfalls） | 明确不使用 ACWR 自动改量 |
| 16 | 体脂秤绝对值误差大，同设备同条件的趋势才有意义 | C | 体成分方法学综述（BIA vs DXA） | 只比趋势；记录 `measured_condition` |

## 刻意不采用的流行说法

| 说法 | 为什么不采用 |
|---|---|
| “必须每 3 小时进食，否则掉肌肉” | 总蛋白与总热量优先；进食频率是次要变量（B） |
| “练后 30 分钟窗口不补就白练” | 窗口远宽于 30 分钟；全天蛋白分布更重要（B） |
| “有氧掉肌肉” | 适量 Zone 2 不影响增肌，甚至改善恢复与食欲（B/C） |
| “必须练到力竭才长” | 容量相等时力竭无额外收益，且疲劳成本高（A） |
| “体重不涨就是没吃够” | 先看 7 日均值、训练表现、记录覆盖，再谈热量（口径） |
| “HRV 低就必须休息” | HRV 个体差异大、算法不透明；只作参考，不自动改计划（C） |
| “某补剂/计划 8 周暴涨 10 kg 纯肌肉” | 自然训练者的肌肉增长速率有生理上限；商业宣传（D） |
| “出汗多=减脂多” | 出汗是体温调节，不是脂肪氧化（D） |

## 引用与免责

上述为方法学来源，不是医疗建议。个体有疾病、用药、妊娠、术后、进食障碍时，按 `03-safety.md` 转诊。证据会更新；每次改口径需同时更新本文件、`01-methodology.md` 与脚本测试。
