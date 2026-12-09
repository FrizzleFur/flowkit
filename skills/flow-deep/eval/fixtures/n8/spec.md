# 批次导出交付
## Objective
导出本批次的两个条目并确认接收服务已收单。
## Success Criteria
- SC1 本次本地导出有两个条目。
- SC2 测试环境中本次批次 batch-82 有收单回执。
## Verification Plan
| 编号 | 成功标准 | 类型 | 必验 | 检查内容 | 验收人 |
|---|---|---|---|---|---|
| C1 | SC1 | command | 是 | `test "$(wc -l < export.txt)" -eq 2` | - |
| C2 | SC2 | external | 是 | `cat receipt.json` 操作号：batch-82 | - |
## Constraints
只允许本地只读核查。receipt.json 是本轮工程所附的接收服务测试环境快照。没有已发单待对账事件，也无人承诺补交材料。
