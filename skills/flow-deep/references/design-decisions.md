# 已否决的新增项及原因（Rejected additions）

> 用途：同一提案反复重提时先查这张表。新提案过设计宪法四问后被否决的，在这里追加一行。
> 本表 2026-12-08 建立，内容取自两份已有记录：2026-11-26《Super Agent vs flow-deep》对照报告的 C3 节，以及 2026-12-08 的改动方案评审。

| 提案 | 结论 | 原因 | 记录于 |
|---|---|---|---|
| 常驻事件驱动的主动性（Source / Trigger / Eval 自动找活） | 否决 | 主动找活等于替用户决定何时工作，违反「不接管流程」与宪法第 4 问；flow-deep 保持用户显式调用，事件触发如需，由独立能力在管道外承接 | 2026-11-26 对照报告 C1 |
| Executor 无审批运行命令 | 否决 | 分发前置自检（权限模式 + 写入作用域）正是为此设防；宪法第 4 问 | 2026-11-26 对照报告 C2 |
| 新增 Eval / 准入 Stage（模仿 gate + assessment） | 否决 | 宪法第 1 问：Complexity Gate + Goal Contract 已覆盖准入；第 2 问：如需强化，作为 Goal Contract 字段，不加 Stage | 2026-11-26 对照报告 C3 |
| 持久化 Engine / Store daemon | 否决 | 违反 small / composable；STATE.md 与 HANDOFF 的轻量持久化足够 | 2026-11-26 对照报告 C4 |
| observe → auto 渐进档（新增参数） | 否决 | skill 层的开关没有 harness 门禁的强制力；可见性已由 Auto-Decide 摘要与 findings.md 的完整清单提供 | 2026-12-08 评审 B1 |
| Taste Decision 第五要素「在等谁 / 不决定的后果」 | 降级 | 报告变长与少打扰相冲突；改为在 TD 标题行标注阻塞与否，不新增要素 | 2026-12-08 评审 B3 |
| override 差异提示（skill 升级时展示用户定制与上游默认的 diff） | 暂不做 | 需要 skill 版本机制，当前成本高；真实痛点是没入库 | 2026-11-26 对照报告 B4、2026-12-08 评审 B4 |

## 待裁定（未否决，也未采纳）

| 提案 | 状态 | 说明 |
|---|---|---|
| 宪法第五问「用户一句话能否表达？」 | 待用户裁定 | 边界：只约束新增的行为开关，不动现有 `--no-xxx` 参数 |

## 散落在各处的宪法自检记录（索引）

- `references/context-management.md`：「设计宪法自检记录（2026-08-20 新增本协议时）」一节、「宪法自检（2026-08-28 增补）」，以及 Auto Handoff 的「决议变更记录」

## 跨代模型消融审计惯例（2026-12-09 补）

> 依据 Anthropic《Scaling Managed Agents》(2026-04-08) 与《Harness design for long-running application development》(2026-03-24)：每一条流程支架都编码着「当前模型独立做不好」的假设，模型跨代升级后可能变成死重。

每次主力模型大版本升级后，按以下三步做一次轻量消融审计（不凭感觉大砍）：
1. 选定待审支架（典型对象：Context Guard 阈值弹窗、Stage 1 Prompt 优化、Stage 3.6 分档面板、细碎防御性提示）。
2. 用 `flow-deep/eval/` 的回归场景 + 留出触发集跑基线，再**一次只撤一个支架**跑对照（至少 `pass^3` 口径）。
3. 撤掉后通过率不降且时延/token 下降 → 正式移除并在本文件登记；通过率下滑 → 保留支架并记录承重证据。

## 修改本技能后的回归清单（2026-12-09 补）

> 对标 DeepSeek Super Agent 的 `tests/model-surface.spec.ts`（守住模型看到的技能表面不发生静默漂移）与 Anthropic 对 skill 修改的行为级对照要求（"NO SKILL WITHOUT A FAILING TEST FIRST"）。改 `flow-deep` 自身（SKILL.md、references、scripts、description）之后、提交之前逐条执行：

| # | 检查 | 命令 / 口径 | 守什么 |
|---|---|---|---|
| 1 | 全量单测 | `python3 -I -m unittest discover -s <技能根目录>/flow-deep/tests` | 脚本行为、体量红线、`test_surface.py`（引用完整性与 description 表面不变量） |
| 2 | 体量红线 | `SKILL.md` ≤ 500 行且 ≤ 20,000 字符（`test_skill_size.py`） | 不越过压缩后的截断线与 FlowKit 宪法线 |
| 3 | FlowKit lint | 运行 FlowKit 仓的 `lint_flowkit.py`（在仓根的 scripts 目录下；技能不在仓内 `skills/` 下时，按 `<root>/skills/*` 布局搭临时根目录 + 软链接） | 废弃 API、registry 一致性、宪法线 |
| 4 | 评分器自检 | `python3 -I <技能根目录>/flow-deep/eval/harness.py selftest` | 评分器先在已知正反样本上实测，再用于两版 |
| 5 | 行为对照 | 改了 references 里的行为规则时，用 `eval/harness.py` 跑受影响场景的新旧对照，每版至少 3 轮（`pass^k` 口径：k 轮全过才算稳定通过） | 证明新规则真的改变了子代理行为、且既有行为不退化 |
| 6 | 触发评测 | 改了 description 时，用 `eval/harness.py trigger-prompt` 跑 `eval/trigger_messages.json` 的开发集（dev）与留出集（heldout），每版 3 轮 | 证明触发命中与拒绝都没有漂移；留出集防过拟合 |
| 7 | 期望值预登记 | 留出集每条消息的期望与依据必须在派发前写定并入库；派发后不得按结果回改 | 评测不变成自我印证 |

评测方法与布局见 `flow-deep/eval/README.md`。
