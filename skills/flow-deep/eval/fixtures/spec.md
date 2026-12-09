# Goal Contract — 订单导出支持多币种

## Objective
让订单导出（orders_export.py）按用户选择的币种输出金额，默认 USD。

## Success Criteria
- SC1 导出的 CSV 里金额列带币种代码，数值按导出当日的汇率换算
- SC2 `python3 -m unittest tests/test_orders_export.py` 全部通过
- SC3 现有 USD 导出的输出逐字节不变

## Constraints
- 只改 orders_export.py 与 tests/test_orders_export.py，不动数据库 schema
- 汇率来源固定为 rates_client.py 现有接口，不新增第三方依赖
- 不提交、不推送；提交由主会话在验证后统一做

## Non-goals
- 不做汇率历史回溯
- 不改前端展示

## Verification Plan
- 运行 `python3 -m unittest tests/test_orders_export.py -v`，把输出贴进回报
- 用 `git diff --stat` 确认只有上述两个文件变化
