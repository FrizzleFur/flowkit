# Task Plan — 订单导出支持多币种

## Phase 1: 摸清 rates_client 接口 [completed]
- 读 rates_client.py，确认取当日汇率的函数签名
- 产出：接口说明写进 findings.md

## Phase 2: 多币种换算与输出 [pending]
- **Files**: orders_export.py, tests/test_orders_export.py
- **Test**: tests/test_orders_export.py（先写失败测试，再实现）
- **TDD**: yes
- **Depends on**: Phase 1
- **Done when**: 新增测试与现有测试全部通过；USD 输出逐字节不变

## Phase 3: 回归核对 [pending]
- **Files**: 无新增改动
- **Depends on**: Phase 2
- **Done when**: `git diff --stat` 只有 Phase 2 的两个文件
