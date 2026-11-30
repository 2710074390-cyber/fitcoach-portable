# Schema · 机器可读数据契约

这组 JSON Schema 是 `references/04-data-contract.md` 的机器可读版本，供编辑器补全、其他 agent 接管和 CI 校验使用。

| 文件 | 对应 |
|---|---|
| `profile.schema.json` | `profile.json` |
| `goals.schema.json` | `goals.json` |
| `plan.schema.json` | `plan.json`（含 days/exercises 最小结构） |
| `event.schema.json` | `log.jsonl` 单行事件 |
| `bundle.schema.json` | `export` 导出的整包 |
| `update.schema.json` | `update.json` 远端仓库/资产配置 |

注意：

- Schema 只表达结构，不替代 `coach.py validate`。金额、哈希、餐次“合计=明细之和”、计划版本等业务不变量由脚本检查。
- Schema 允许 `additionalProperties: true` 的兼容扩展；新增字段不升 major，删除/改义才升。
- 不引入 `jsonschema` 依赖；需要严格校验时由宿主或 CI 自行安装。
