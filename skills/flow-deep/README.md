# flow-deep — 全量深度任务编排引擎

一句话定位：`/flow` 的深度版本，默认启用全部阶段（Stage 3.6 面板按任务分档），适用于复杂、重要、高风险任务 (SKILL.md:L30)。

> SKILL.md 为单一事实来源，本 README 为人向导览快照（2026-09-09 生成，2026-12-10 按新版重写，同日随并线更新）。OVERVIEW.md 是 SKILL.md 的深度展开附件，给人读、不被自动加载 (OVERVIEW.md:L3)。

## 是什么，解决什么问题

AI Agent 能力强但缺纪律。flow-deep 面向「做错了很难恢复」的任务——核心重构、支付、认证、对外接口、安全——把 flow 中「参数可选」的纪律升级为「默认强制」：

| 强制项 | 内容 | 出处 |
|--------|------|------|
| Stage 0 前置检查 | 必需依赖逐项硬检查 + 能力发现（扫描已装 skills 与 capability-registry 交叉比对），不可跳过 | (SKILL.md:L129-145) |
| Stage 0.5 Goal Contract | 执行前先立目标契约，不可跳过；低风险小任务可用最小契约 | (SKILL.md:L167-179) |
| Stage 2 深度思考全开 | Sequential Thinking 6 维 + 技能匹配确认 + Mermaid + 三角色讨论；结构化消歧按条件触发 | (SKILL.md:L202-242) |
| Stage 3 规划确认点 | plan 落盘 + 质量自检 + 用户确认，默认无弹窗；`--plan-mode` 才进 Plan Mode | (SKILL.md:L250, L260-263) |
| Stage 3.5 Plan Review | 独立 Agent 以 Staff Engineer 视角审查 6+3 个维度，强制启用 | (SKILL.md:L277-293; references/plan-review.md:L156) |
| Stage 3.6 面板评审 | 多角色并行评审 + Auto-Decide Layer 自动消化常规发现；跨多专业域或不可逆高风险变更默认开启，单域常规任务跳过 | (SKILL.md:L295-299) |
| Stage 4 TDD 注入 | 代码实现任务默认单 Agent TDD（RED-GREEN-REFACTOR）；高风险防作弊场景或 `--tdd-dual` 才用双 Agent TDD | (SKILL.md:L357, L370) |
| Stage 5 Goal Verification | 按目标契约逐条验证并输出证据表，不可跳过 | (SKILL.md:L405-431) |

「强制」不等于「接管流程」。设计宪法（Design Constitution）要求每次新增 Stage / 检查点 / 强制步骤前先过四问——必要性 / 可拆性 / 可跳过性 / 控制权 (SKILL.md:L36-41)；任何「强制不可跳过」的 Stage 必须在该 Stage 说明里写清 why (SKILL.md:L47)；已否决的新增项及原因集中在 `references/design-decisions.md`，提出或评审新提案前先查这张表 (SKILL.md:L49)。详见 [SKILL.md 设计宪法](SKILL.md#设计宪法design-constitution)。

除了按 Stage 设的关卡，还有一组贯穿全程的协议与纪律，同样默认生效（2026-09-10 至 09-26 在 flowkit 主本上加装，2026-12-10 并线时全部保留）：

| 协议 / 纪律 | 内容 | 出处 |
|--------|------|------|
| 环境降级协议 | 无交互通道（子代理 / headless / 无人值守 Ralph）或依赖缺失时，原本需要询问的决策点统一三步降级：取推荐默认值继续、findings.md 偏离留痕、Stage 3 确认点汇呈报 | (SKILL.md:L112; references/degraded-environment.md:L5-13) |
| 恢复检查双源 | 恢复会话时同读 STATE.md 与仓根 HANDOFF.md——诊断结论、修复命令、剩余队列只在后者里 | (SKILL.md:L121-123) |
| 迭代轮轻量档位 | 同一任务的后续迭代轮经用户明确指令授权后，可豁免 Stage 2 全开 / 3.5 / 3.6；Goal Contract 增量节、验证断言落盘、授权留痕三件必备不可省 | (SKILL.md:L127; references/context-management.md:L137-147) |
| 裁定写回机械化 | AskUserQuestion 的裁定结果必须在下一动作之前写回 spec.md，并把「grep 复核已写入」并入该任务的完成判定 | (SKILL.md:L265; references/goal-contract.md:L97-99) |
| 自审落盘要求 | 流程回顾 / 自审的结论与改进建议必须写进 `.plan/findings.md` 或 `analyze/` 快照，只存在于对话里的建议等于不存在 | (SKILL.md:L463; references/distillation.md:L32-36) |
| 执行器 fail-fast 纪律 | 同一工具调用连续 2 次返回同类错误即停手，不得第三次重复同参调用；停手后换路径或报告用户 | (SKILL.md:L494; references/iron-laws.md:L161-163) |

与 /flow 的核心差异速览（flow-deep 一侧见 [OVERVIEW.md 核心差异](OVERVIEW.md#与-flow-的核心差异) 与 [Stage 对比](OVERVIEW.md#管道流程对比)；flow 一侧以同仓 [flow](../flow/SKILL.md) 为准，2026-12-10 核对）：

| 差异点 | flow | flow-deep |
|--------|------|-----------|
| Stage 0 前置检查 | 无 | 强制，不可跳过 |
| Goal Contract（Stage 0.5） | 无 | 强制；低风险小任务可用最小契约 |
| Stage 2 深度思考 | `--think` 等可选 | 强制全开 |
| 规划审批 | `--strict-plan` 默认进 Plan Mode（弹窗），`--no-strict-plan` 禁用 | 默认对话内确认（无弹窗），`--plan-mode` 才进 Plan Mode |
| Plan Review | `--plan-review` 可选 | 强制 |
| 面板评审（Stage 3.6） | 无 | 按任务分档：跨多专业域或不可逆高风险变更默认开启，单域常规任务跳过；`--no-panel` 强制跳过 |
| 代码级细化（Stage 3.7） | `--code-plan` 可选 | 识别到代码实现任务时触发 |
| TDD 注入 | `--tdd` 可选 | 自动注入，默认单 Agent TDD |
| 完成验证 | `--no-verify` 可跳 | 不可跳过 |
| `--quick` 预设 | 有 | 无 |
| 跨会话经验召回与沉淀 | 无 | 有（Stage -1 / Stage 5.8） |
| 跨会话恢复与交接 | 无 | 有：恢复检查双源读 STATE.md + HANDOFF.md；「保存并交接」落盘后可一问续接新会话（Handoff Relay，`--no-relay` 禁用） |
| 上下文容量护栏 | 无 | 有：脚本实测 + UserPromptSubmit hook 机械化预警（`--no-context-guard` 禁用弹窗） |
| 无交互通道时的决策 | 无统一协议 | 环境降级协议，三步降级 |

## 触发方式

显式命令格式 (SKILL.md:L479)：

```
/flow-deep [options] <任务表述>
```

自然语言触发信号 (SKILL.md:L68-71)：

| 触发信号 | 示例 |
|---------|------|
| 显式调用 | `/flow-deep 重构认证系统` |
| 深度编排请求 | "深度分析这个任务"、"用全量管道处理" |
| 关键词 | flow-deep、深度编排、全量管道、复杂任务深度分析 |
| 风险标注 | 任务明确标注为复杂 / 重要 / 高风险 |

负向边界：简单任务、快速原型、单步操作不要使用，改用 /flow (SKILL.md:L6)。入口之后还有复杂度闸门二次确认：单文件、单点、低风险、可逆改动会被提示降级为 `/flow` 或轻量串行处理 (SKILL.md:L117-120)。

## 参数速查

摘要如下，完整参数表见 [SKILL.md 参数速查](SKILL.md#参数速查)：

| 类别 | 参数 | 出处 |
|------|---------|------|
| 阶段 | `--no-prompt` `--no-plan` `--plan-mode` `--no-multi` `--no-recall` `--no-context-guard` | (SKILL.md:L481) |
| 思考 | `--think-hard` `--no-think` `--no-mermaid` `--no-discuss` `--no-skill-match` | (SKILL.md:L482) |
| 执行 | `--no-tdd` `--tdd-dual` `--no-review` `--no-panel` `--panel-roles "R01,R02"` `--panel-depth quick\|basic\|advanced` `--no-prime` | (SKILL.md:L483) |
| 迭代 | `--iterate N` `--guard <cmd>` `--ralph-max N` `--no-ralph` `--no-distill` | (SKILL.md:L484) |
| 调试 | `--dry-run`（仅预览 Stage 0-3） | (SKILL.md:L485, L498) |
| 配置 | `--plan-dir <dir>`（多 feature 用 `.plan-feat-<name>/`）`--agents <types>` `--lang <zh\|en>` | (SKILL.md:L486) |
| 上下文 | `--no-auto-handoff` `--handoff-max N`（自动交接的开关与次数上限）`--no-relay`（禁用交接即续接） | (references/context-management.md:L219, L223, L255) |

最后一行的三个参数写在 `references/context-management.md`（`--no-relay` 另见 SKILL.md:L106），`SKILL.md` 的参数速查没有列。

## 核心架构

一句话：在 flow 的「优化 → 思考 → 规划 → 执行 → 验证 → 迭代」骨架两端各加一层——入口端强制「经验召回 + 能力盘点 + 目标契约」，出口端强制「按契约验证 + 经验沉淀」，形成跨会话闭环 (SKILL.md:L79-91)。

```mermaid
flowchart TD
    R["Stage -1 跨会话经验召回<br/>--no-recall 跳过"] --> Z["Stage 0 Superpowers 前置检查 + 能力发现<br/>不可跳过"]
    Z --> GC["Stage 0.5 Goal Contract 目标契约<br/>不可跳过（低风险可用最小契约）"]
    GC --> S1["Stage 1 Prompt 优化<br/>--no-prompt 跳过"]
    S1 --> S15{"Stage 1.5 需求探索<br/>双路径条件触发"}
    S15 --> S2["Stage 2 深度思考（强制全开）<br/>ST 6 维 + 技能匹配 + Mermaid + 三角色<br/>结构化消歧条件触发"]
    S2 --> S3["Stage 3 确定性规划<br/>确认点把关，--plan-mode 进 Plan Mode"]
    S3 --> S35["Stage 3.5 Plan Review<br/>独立 Agent 审查，强制"]
    S35 --> S36{"Stage 3.6 多角色面板评审<br/>按任务分档，--no-panel 跳过"}
    S36 --> S37{"Stage 3.7 代码级细化<br/>代码类任务条件触发"}
    S37 --> S4["Stage 4 Execution Router<br/>串行 / multi-agent / Workflow 按任务路由"]
    S4 --> S5["Stage 5 Goal Verification<br/>按契约逐条验证，不可跳过"]
    S5 --> S55{"Stage 5.5 迭代优化<br/>--iterate N 或验证未达标"}
    S55 --> S57{"Stage 5.7 Ralph Loop<br/>迭代用完自动触发"}
    S57 --> D["Stage 5.8 跨会话经验沉淀<br/>验证 DONE 后"]
    D --> OUT["执行结果"]
```

字符画版本：

```text
Stage -1 经验召回 → Stage 0 前置检查 → Stage 0.5 目标契约 → Stage 1 Prompt 优化
  → Stage 1.5 需求探索（条件触发）→ Stage 2 深度思考 → Stage 3 确定性规划
  → Stage 3.5 Plan Review → Stage 3.6 面板评审（分档）→ Stage 3.7 代码级细化（条件触发）
  → Stage 4 Execution Router → Stage 5 Goal Verification → Stage 5.5 迭代优化
  → Stage 5.7 Ralph Loop → Stage 5.8 经验沉淀 → 执行结果
```

深度内容不在 README 复制（避免制造双事实源），直达原文：

| 想了解 | 直达 |
|--------|------|
| flow vs flow-deep 全 Stage 对比 | [OVERVIEW.md 管道流程对比](OVERVIEW.md#管道流程对比) |
| 依赖清单（必需 / superpowers 技能 / 质量保障 / 迭代增强 / 可选） | [references/dependencies.md](references/dependencies.md)（完整清单、触发条件与调用原则）或 [OVERVIEW.md 依赖清单](OVERVIEW.md#依赖清单) |
| 4 条 Iron Laws 铁律 + Rationalization Table | [OVERVIEW.md 铁律体系](OVERVIEW.md#iron-laws-铁律体系) |
| 执行器 fail-fast 纪律 | [references/iron-laws.md](references/iron-laws.md) |
| 面板评审 Auto-Decide Layer 六原则 | [OVERVIEW.md Auto-Decide Layer](OVERVIEW.md#auto-decide-layer面板评审) |
| 面板评审的分档规则与执行步骤 | [references/panel-review.md](references/panel-review.md) |
| 规划审批：为什么默认不进 Plan Mode | [references/plan-approval.md](references/plan-approval.md) |
| 环境降级协议（无交互通道 / 依赖缺失） | [references/degraded-environment.md](references/degraded-environment.md) |
| 外派骨架、Mandate 与回报四态 | [references/skill-routing.md](references/skill-routing.md) 的「通用外派骨架」(references/skill-routing.md:L48-72) |
| 分发前置自检、Phase 间确认与清理 | [references/stage4-dispatch.md](references/stage4-dispatch.md) |
| 已否决的新增项、修改本技能后的回归清单 | [references/design-decisions.md](references/design-decisions.md) |
| 跨会话经验的读端与写端 | [references/distillation.md](references/distillation.md) |
| 评测方法（行为对照与触发评测） | [eval/README.md](eval/README.md) |
| auto-iterate 与 Ralph Loop 的分工对比 | [OVERVIEW.md 对比](OVERVIEW.md#auto-iterate-vs-ralph-loop-的关系) |
| 设计哲学（GStack / Superpowers / GSD 三框架分工） | [OVERVIEW.md 设计哲学](OVERVIEW.md#设计哲学) |
| 各 Stage 完整行为 | [SKILL.md 执行流程](SKILL.md#执行流程) |
| 上下文管理、STATE.md 模板、迭代轮轻量档位、交接协议、Context Guard 阈值表 | [references/context-management.md](references/context-management.md) |
| Goal Contract 模板 | [references/goal-contract.md](references/goal-contract.md) |
| 能力发现注册表 | [references/capability-registry.md](references/capability-registry.md) |
| 多仓任务工具链 | [references/multi-repo-toolchain.md](references/multi-repo-toolchain.md) |

几个值得点名、细节看原文的机制：

- **Goal Contract（Stage 0.5）**：执行前先立契约，六个必备字段（Objective / Success Criteria / Constraints / Non-goals / Verification Plan / Execution Strategy）见 `references/goal-contract.md` 的「目标契约必须包含」(references/goal-contract.md:L85)；高风险任务建议另列 Critical Errors，即一票否决项 (references/goal-contract.md:L30-31)；进入 Stage 4 之后修改 Success Criteria、评分口径或验证命令必须留痕，并在验证表附修改前后对比 (references/goal-contract.md:L37-42)。Stage 5 逐条对照 Success Criteria 输出证据表 (SKILL.md:L413-417)，防止「高效执行但偏离目标」。
- **Mandate 与回报四态（Stage 4）**：外派 prompt 不手写约束，按「技能加载指令 → Mandate 块 → 本任务说明 → 回报协议」四段组装；Mandate 块用 `scripts/mandate.py` 从 Goal Contract 生成，一票否决项随块下发，agent 违反任一条直接回报 `BLOCKED` (references/skill-routing.md:L52-56; references/goal-contract.md:L41)。回报首行必须是 `DONE` / `DONE_WITH_CONCERNS` / `NEEDS_CONTEXT` / `BLOCKED` 四种状态之一，正文控制在 300 字以内，长内容落盘并附路径指针 (references/skill-routing.md:L58-68)。
- **分发前置自检（Stage 4）**：派发会写文件的 agent 之前先做「写入作用域扫描」与「权限模式确认」两项自检，未处理不派发，避免后台 subagent 卡在权限确认上无人察觉 (SKILL.md:L364-366; references/stage4-dispatch.md:L11-18)。同一条消息并发 agent 默认不超过 3，超限防 429 / 1302 (SKILL.md:L349; references/stage4-dispatch.md:L9)。
- **STATE.md 活记忆**：小于 80 行的 `.plan/STATE.md` 记录当前 Stage 与下一步，会话中断后可恢复到指定 Stage (SKILL.md:L108, L121-125)；恢复前先跑 `scripts/run_store.py pending` 查未决写入，有则只查单、不重发 (SKILL.md:L124)；`Waiting on` 由最新回报状态推导，写完用 `scripts/check_state.py` 机检 (SKILL.md:L108)。恢复检查是双源的——同查仓根 `HANDOFF.md`，交接里的诊断结论、修复命令与剩余队列只在 HANDOFF.md 里 (SKILL.md:L121-123)。
- **交接即续接（Handoff Relay）**：「保存并交接」在 HANDOFF.md 落盘之后追加一问「立即开新会话续接？」，用户选「是」才开新会话；无 tmux 时打印等价命令让用户自贴，`--no-relay` 禁用 (SKILL.md:L106; references/context-management.md:L255)。
- **Context Guard**：脚本实测上下文占用百分比（模型无法自感占用），每个 Stage / Phase 完成点运行；超过 70% 弹窗三选（保存并继续 / 保存并交接 / 跳过），任意时刻超过 85% 建议 `/compact` (SKILL.md:L99-106; references/context-management.md:L495-501)。另有机械化护栏：注册了 UserPromptSubmit hook（`scripts/context_guard_hook.py`）时每次用户输入自动检测并超阈值预警；窗口来自模型名推断（`needs_calibration=true`）时百分比为猜测值，以状态栏为准校准 (SKILL.md:L102; references/context-management.md:L503)。
- **环境降级协议**：无交互通道（子代理 / headless / 无人值守 Ralph）或依赖缺失时，原本需要询问的决策点统一三步降级——取推荐默认值继续、findings.md 偏离留痕、Stage 3 确认点汇呈报，不各自发明 (SKILL.md:L112; references/degraded-environment.md:L5-13)。
- **迭代轮轻量档位**：同一任务的后续迭代轮经用户明确指令授权后，可豁免 Stage 2 全开 / 3.5 / 3.6，但 Goal Contract 增量节、验证断言落盘、授权留痕三件必备不可省 (SKILL.md:L127; references/context-management.md:L137-147)。
- **裁定写回**：AskUserQuestion 的裁定结果必须在下一动作之前写回 spec.md，并把「grep 复核已写入」并入该任务的完成判定；写回失败当场建节重写，不留待稍后 (SKILL.md:L265; references/goal-contract.md:L97-99)。
- **Stage 5 的测试改动检查**：存在测试改动时先跑 `scripts/check_test_diff.py --repo .` 防断言削弱；高风险、UI、兼容交付另派全新上下文的独立 Evaluator 核验 (SKILL.md:L411)。
- **Execution Router**：Stage 4 不固定等于 /multi-agent，按任务形态在「当前会话串行 / /multi-agent / Workflow」间路由，选 Workflow 前必须过 Fit Gate 并说明理由 (SKILL.md:L329-347)。
- **跨会话经验闭环**：Stage -1 启动时召回任务相关历史经验，结果记入 Goal Contract 的 `Relevant History` 字段 (SKILL.md:L147-165)；Stage 5.8 验证通过后把可复用经验沉淀回 auto-skill (SKILL.md:L458-465; references/distillation.md:L12)。能写成确定性校验的踩坑，优先升级为单测或 lint 规则，而不是只写文字经验 (references/distillation.md:L42-45)。自审的结论与建议必须落盘，只存在于对话展示或 thinking 里的等于不存在 (SKILL.md:L463; references/distillation.md:L32-36)。
- **执行器 fail-fast 纪律**：同一工具调用连续 2 次返回同类错误即停手，不得第三次重复同参调用；停手后换路径或报告用户 (SKILL.md:L494; references/iron-laws.md:L161-163)。

## 自带脚本与评测资产

脚本都在 `scripts/`，路径以 `<本技能目录>` 为根（SKILL.md:L97）：

| 脚本 | 用途 | 调用位置 |
|------|------|---------|
| `check_context.py` | 实测当前会话上下文占用百分比 | 每个 Stage / Phase 完成点 (SKILL.md:L99-101) |
| `context_guard_hook.py` | UserPromptSubmit hook：每次用户输入时实测上下文占用，超阈值注入警告；未注册到 settings.json 则不生效 | 注册后随每次输入自动运行 (SKILL.md:L102) |
| `check_state.py` | STATE.md 机检（校验 `Status`、`Waiting on`、`Latest return` 三个字段及其一致性） | 写完 STATE.md (SKILL.md:L108) |
| `mandate.py` | 从 Goal Contract 生成 Mandate 块（含一票否决项） | 组装外派 prompt (SKILL.md:L373; references/skill-routing.md:L53-56) |
| `check_test_diff.py` | 检测测试断言被削弱 | Stage 5 存在测试改动时 (SKILL.md:L411) |
| `dream_audit.py` | 对 auto-skill 知识库做只读体检 | 经验沉淀时 (references/distillation.md:L46-49) |
| `flow_task.py` | 共用开工、收尾及程序写回交接 | [共享任务入口](references/task-lifecycle.md) |
| `claude_flow.py` | 使用本次会话的临时设置启动 Claude Code Stop | [共享任务入口](references/task-lifecycle.md) |
| `run_store.py` | 领取子任务，按本单登记与发送，断线查回执，列出未决写入，补登记绕过登记的写入，并对重复交付去重 | [任务领取与断线恢复](references/run-recovery.md) |
| `run_journal.py` | 在同一 SQLite 写事务中核对任务归属、当前版本、写入意图和终局记录 | 由运行存储与验收链读取 |
| `stage5_gate.py` | 将本任务绑定到 Stop、显式命令或 CI，核对最新验收并只准入一次修复 | [宿主策略与命令](references/stage5-host.md) |
| `verify_stage5.py` | 按确认过的必验项核对命令、人工确认和本单回执，保存独立判定和原始证据。与 Stage 5 的模型证据表并排展示 | [影子验收与命令示例](references/stage5-acceptance.md) |
| `eval/harness.py` | 评测器（行为对照、触发评测、评分器自检） | 修改本技能后 ([eval/README.md](eval/README.md)) |

`tests/` 是单测，覆盖各脚本的行为、`SKILL.md` 体量红线，以及模型看得见的表面不发生静默漂移（`test_surface.py`）。修改本技能之后、提交之前要走的七项回归清单，见 `references/design-decisions.md` 的「修改本技能后的回归清单」(references/design-decisions.md:L35-49)。

## 最小使用示例

示例 1 —— 高风险重构走全量管道 (OVERVIEW.md:L219-228)：

```
/flow-deep 重构认证系统

→ Stage 0: Superpowers 前置检查 ✓
→ Stage 0.5: Goal Contract（目标、成功标准、约束、验证计划）
→ Stage 1: Prompt 优化 → Stage 2: 深度思考 + 技能匹配(TDD+并行+审查)
→ Stage 3: 规划+确认点 → Stage 3.5: Plan Review → Stage 3.6: 多角色面板评审
→ Stage 4: Execution Router 选择 multi-agent（auth-core[TDD] + token-mgr[TDD]）
→ Stage 5: Goal Verification（逐条核对 Success Criteria）✓
```

示例 2 —— 多维审查任务命中 Workflow 路由 (OVERVIEW.md:L230-237)：

```
/flow-deep 全面审查这个仓库的性能、安全和架构问题

→ Stage 0.5: Goal Contract 明确审查范围和成功标准
→ Stage 4: Execution Router 命中 Workflow Fit Gate
→ Workflow: Review Workflow（性能 / 安全 / 架构 fan-out → 去重 → 验证 → 综合）
→ Stage 5: Goal Verification 输出审查覆盖和证据表
```

两个示例沿用 OVERVIEW.md 的写法。按现行默认，Stage 3.6 开不开取决于分档条件 (SKILL.md:L297)，代码实现默认单 Agent TDD (SKILL.md:L357)。

## 与其他 skill 的关系

选型口诀：**小澄清 grill-me，大工程 flow-deep，中间 flow**；拿不准问「做错了多难恢复」——难恢复就 flow-deep (SKILL.md:L75)。

| 场景 | 入口 |
|------|------|
| 核心重构 / 支付 / 认证 / 对外 / 安全 | flow-deep（本 skill） |
| 中等特性（3-5 步、可回滚） | [flow](../flow/README.md) |
| 只想澄清、产出 design tree | grill-me |
| 方向都没定 | 自由对话 / brainstorming |

（速查表出处 OVERVIEW.md:L188-193）

- **双引擎定位速记**：flow「按需启用」、flow-deep「默认全开」(OVERVIEW.md:L9-10)
- **与 [flow](../flow/README.md) 的资源共享**：需求探索、Agent 分发、清理、Stage 5 验证、Stage 5.5 迭代协议复用 flow 侧 references (SKILL.md:L198, L382, L409, L438)；反向地，flow 的 `--code-plan` 依赖本 skill 的 `references/code-planning.md`，建议双引擎同装
- 完整决策依据、组合用法、三种误用：[flow 侧 selection-guide.md](../flow/references/selection-guide.md) (OVERVIEW.md:L185, L195)
- 2026-12-10 并线说明：在此之前，本目录的主本与开发线各自演进——主本多出交接即续接、Context Guard hook、环境降级协议和 2026-09-26 审计加装的几条纪律；开发线多出 `SKILL.md` 重组瘦身（长段落移入 references）、5 个新 reference、4 个新脚本，以及自带的单测与评测器。现在并成一份，本文各表按并线后的内容写。
