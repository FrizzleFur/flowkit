---
name: flow-deep
description: >
  当用户说 /flow-deep、深度编排、全量管道、这个任务很重要、要仔细处理、确保万无一失时使用此技能。
  当任务标注为复杂/重要/高风险、需要"深度分析"、用户强调要认真处理，或任务是核心重构、支付/认证/安全相关的复杂改动、跨模块多步骤、需要审查与验证闭环时，都应使用此技能。
  简单任务、快速原型、单步操作不要使用，改用 /flow。
user-invocable: true
allowed-tools:
  - Read
  - Write
  - Edit
  - Bash
  - Glob
  - Grep
  - WebFetch
  - WebSearch
  - AskUserQuestion
  - Agent
  - SendMessage
  - TaskList
  - TaskCreate
  - TaskUpdate
  - TaskGet
  - EnterPlanMode
  - ExitPlanMode
---

# Flow Deep - 全量深度任务编排引擎

`/flow` 的深度版本，默认启用全部阶段（Stage 3.6 面板按任务分档），适用于复杂、重要、高风险任务。

## 设计宪法（Design Constitution）

> 灵感来自 Matt Pocock 的 skill 哲学：skill 应 small / composable / adaptable，不应"接管流程"（owning the process）到剥夺用户控制、使流程 bug 难以修复。重型引擎最大的内在风险是持续膨胀导致接管过度。

flow-deep 用以下自检守住"用户控制"。每次新增 Stage / 检查点 / 强制步骤前，逐条过一遍，并在 plan 或 PR 描述里显式记录回答（使自检可追溯，非走形式）：

1. **必要性** — 这个步骤解决的问题，是否无法用已有的可复用纪律（capability-registry 里的条目）覆盖？
2. **可拆性** — 它能否从强制 Stage 降级为按需启用的 model-invoked 纪律？
3. **可跳过性** — 用户是否有清晰的 `--no-xxx` 逃生阀？
4. **控制权** — 它是在帮用户决策，还是在替用户决策？

三条铁律：

- 编排层只做"决定调用什么、管理 Stage 间控制流"；纪律层做"被注入或被调用的复用能力"。两层职责不混（详见 `references/capability-registry.md` 的"层级二分"）。
- 宁可把能力做成 registry 里"可用但默认不启用"的条目，也不要默认塞进管道。
- 任何"强制不可跳过"的 Stage 必须在该 Stage 说明里写清 why，否则默认可跳过。

已否决的新增项及原因集中在 `references/design-decisions.md`；提出或评审新提案前先查这张表，避免同一提案反复重提。

## 必需依赖

依赖分五类（必需 / superpowers 技能 / 质量保障 / 迭代增强 / 可选），完整清单、触发条件与调用原则见 `references/dependencies.md`。Stage 0 按其中的「必需依赖」表逐项检查；Stage 2 第 6 维与 Stage 4 按「superpowers 技能依赖」表匹配。

**能力发现机制**: 除 `references/dependencies.md` 的依赖表外，Stage 0 会扫描 `<技能根目录>/` 并与 `references/capability-registry.md` 交叉比对，发现并注册所有已安装能力。详见 Stage 0 说明。

**注意**: Context7 等其他 MCP 服务不属于本管道必需依赖，仅在具体任务需要时按需调用。

### References 加载时序

> references 文件**按需读取**，不要在触发时一次性加载。详细加载时序表见 `references/context-management.md` 的 "References 加载时序" 章节。

关键路径: Stage 0 → capability-registry（含关键能力检测命令）+ dependencies + STATE.md | Stage 2 第 6 维 → capability-registry（能力规划）| Stage 3 → plan-quality + context-management（多仓任务加 multi-repo-toolchain；--plan-mode 路径加 plan-approval）| Stage 3.5 / 3.6 → plan-review / panel-review（各含执行步骤）| Stage 4 → skill-routing + fallback-protocol + stage4-dispatch

## 触发条件

**TRIGGER when user:**
- 显式调用 `/flow-deep <任务描述>`
- 请求深度编排："深度分析这个任务"、"用全量管道处理"
- 使用关键词：flow-deep、深度编排、全量管道、复杂任务深度分析
- 任务明确标注为复杂/重要/高风险

## 选型指南：何时用 flow-deep vs flow vs grill-me

**口诀**：小澄清 grill-me，大工程 flow-deep，中间 flow。拿不准问"做错了多难恢复"——难恢复就 flow-deep。

速查表（场景 → 入口）与组合用法见 `OVERVIEW.md`。

## 核心架构

```
Stage -1: 跨会话经验召回 → Stage 0: Superpowers 检查 (强制) → Stage 0.5: Goal Contract (目标契约)
  → Stage 1: Prompt 优化 (--no-prompt)
  → Stage 2: 深度思考 (全开: ST+Mermaid+三角色+技能匹配)
    → Stage 3: 确定性规划 (plan-quality 标准 + 用户确认点; --plan-mode 进 Plan Mode)
      → Stage 3.5: Plan Review (独立 Agent 审查，强制)
        → Stage 3.6: 多角色面板评审 (--no-panel 可跳过)
          → Stage 3.7: 代码级细化 (条件触发)
            → Stage 4: Execution Router (串行 / multi-agent / Workflow)
              → Stage 5: Goal Verification (按目标契约逐条验证) → [Stage 5.5: 迭代优化 (--iterate N)] → [Stage 5.7: Ralph Loop 强制持续 (自动触发)] → Stage 5.8: 跨会话经验沉淀 (验证通过后)
```

## 上下文管理

> 详细策略见 `references/context-management.md`

**本技能目录**与**技能根目录**: Skill 加载信息给了 SKILL.md 路径，本技能目录就用它所在的目录，技能根目录是它的上一级；否则按 `~/.agents/skills/flow-deep`、`~/.claude/skills/flow-deep` 的顺序取第一个有 `SKILL.md` 的目录。解析一次、记住绝对路径；下文与各 references 里的 `<本技能目录>`、`<技能根目录>` 都要替换成它。

**容量检测（Context Guard）**: 每个 Stage / Phase 完成点运行
`python3 <本技能目录>/scripts/check_context.py --threshold 70`
读取当前会话 transcript 的真实 usage 得到百分比（模型无法自感 context 占用，必须脚本实测；1M 窗口加 `--window 1000000`）。
**机械化护栏**: 已注册 UserPromptSubmit hook（`<本技能目录>/scripts/context_guard_hook.py`）时每次用户输入自动检测；窗口校准纪律见 `references/context-management.md` 的「Context Guard 阈值表」。

阈值与对应动作见 `references/context-management.md` 的「Context Guard 阈值表」。Stage / Phase 边界（脚本实测）超过 70% 时 AskUserQuestion（保存并继续 / 保存并交接 / 跳过）。

弹窗决策先于压缩：用户选「保存并继续」时先做 checkpoint（更新 STATE.md/progress.md/task_plan.md）再按压缩矩阵处理。同一 Stage 边界最多弹一次，选「跳过」则下个边界重新检测。保存与 HANDOFF.md 协议（含交接即续接 Handoff Relay，`--no-relay` 禁用）见 `references/context-management.md` 的「主动 Checkpoint 与 Handoff」。检测脚本失败（exit 2）时静默降级为原压缩矩阵，不阻塞管道。`--no-context-guard` 禁用。

STATE.md 活记忆（< 80 行）维护在 `.plan/STATE.md`，模板和恢复协议见 `references/context-management.md`；`Waiting on` 由最新回报状态推导，写完用 `scripts/check_state.py` 机检。

## 执行流程

> 无交互通道或依赖缺失时，原本需要询问的决策点统一按 `references/degraded-environment.md` 的「环境降级协议」三步降级，不要各自发明。

### 前置处理

1. **解析参数**: 从用户输入中提取 `--` 参数和任务表述
2. **复杂度闸门 (Complexity Gate)**: 判断任务是否真的适合全量 flow-deep（与选型指南分工：选型指南是用户入口决策，本闸门是入口后执行级确认——用户若已按选型指南选定，仅确认不重复判断）:
   - 若任务是单文件、单点、低风险、可逆改动 → 提示降级为 `/flow` 或轻量串行处理
   - 若用户坚持继续使用 `/flow-deep` → 仅保留 Goal Contract、Minimal Plan、Verification，不默认进入 Stage 2 全开、Plan Review、Panel Review 和 multi-agent
   - 若任务复杂、重要、高风险、跨模块、多步骤或需要审查/验证闭环 → 继续完整流程
3. **恢复检查（双源）**: 检查 `--plan-dir` (默认 `.plan`；多 feature 项目用 `.plan-feat-<name>/`) 下是否存在 `STATE.md`，**并同查仓根 `HANDOFF.md`**（若在）:
   - **多 feature 检测**: 若项目根有多个 `.plan-feat-*/` 目录，询问用户本次属于哪个 feature，用对应目录作为 `--plan-dir`（参见 planning-with-files 的 Plan Directory Strategy；feature 名来源：用户指定 > git 分支名 > 任务关键词）
   - 若存在 STATE.md → 读取 STATE.md **+ HANDOFF.md（若有：其中含诊断结论/修复命令/关键纪律/剩余队列，是交接的完整体，只读 STATE 会丢这些）**，向用户展示上次中断位置，询问"恢复上次进度"还是"重新开始"
   - 若恢复 → 先跑 `python3 -I -B <本技能目录>/scripts/run_store.py pending --repo .` 查未决写入，有则按 `references/run-recovery.md` 只查单、不重发；再跳到 STATE.md 记录的 `next_action` 对应的 Stage
   - 若重新开始 → 备份旧 STATE.md 为 `STATE.md.bak`，继续正常流程
4. **确认任务**: 向用户展示解析结果，确认任务范围、复杂度判断和参数配置
5. **迭代轮轻量档位**: 同一任务的后续迭代轮经用户明确指令授权后可豁免 Stage 2 全开 / 3.5 / 3.6，但**三件必备不可省**——见 `references/context-management.md` 的「迭代轮轻量档位」

### Stage 0: Superpowers 前置检查 + 能力发现

**调用**: `using-superpowers` 技能

**行为**:
1. 调用 `Skill` tool 加载 `using-superpowers`
2. 按"必需依赖"表逐项检查（L1 硬检查）
3. **能力发现**（L2-L5 动态扫描）:
   a. 扫描 `<技能根目录>/` 目录获取已安装 skills 列表
   b. 读取 `references/capability-registry.md` 获取已知能力索引
   c. 交叉比对，生成"当前会话可用能力矩阵"
   d. 未在 registry 中注册的新 skill 标记为"未知能力"（可被 Stage 2 考虑使用）
   e. **关键能力检测**: 显式检查 `auto-iterate` skill、`ralph-loop` 插件、`prime-agent` CLI 三项并标记状态（`iterate_available` / `ralph_loop_available` / `prime_available`）；每项用 `references/capability-registry.md` 的「关键能力检测命令」中给定的确定性检测命令，禁止以目录猜测等替代方法。
4. 向用户展示：必需依赖状态 ✓/✗ + 可用能力概览（含 iterate_available、ralph_loop_available 和 prime_available 状态；prime_available=false 时注明"security-audit/code-verification 将降级为原生 Agent"）
5. 如有必需依赖不可用，报告缺失项并询问用户是否继续

**不可跳过**

### Stage -1: 跨会话经验召回（Cross-Session Recall）

**调用**: auto-skill 的知识库/经验库读取机制

**核心理念**: flow-deep 每次启动时强制做一次针对性经验召回，确保任务相关历史经验一定被加载，不依赖 auto-skill 的被动话题切换判断。这是跨会话 loop 的"读"端。

**行为**:
1. 从用户任务表述抽取 3-8 个核心关键词（去重、统一大小写）
2. 读取 auto-skill 的 `knowledge-base/_index.json` 和 `experience/_index.json`
3. 用关键词匹配所有分类/技能的 `keywords` 字段（不做优先级排序，匹配到多少读多少）
4. 命中条目加载进当前会话（读对应 `.md` 文件全文）
5. 在 Stage 0.5 Goal Contract 中增加 `Relevant History` 字段，记录召回经验摘要（来源文件 + 一句话精华）
6. 向用户简报：召回了哪些经验条目，供后续规划参考

与 auto-skill 的关系（为什么 Stage -1 要强制重做一次匹配）见 `references/distillation.md` 的「Stage -1 与 auto-skill 的关系」。

**STATE.md 写入**: 记录召回的经验条目（文件路径列表），供恢复时复用。

**跳过条件**: `--no-recall`

### Stage 0.5: Goal Contract（目标契约）

在 Prompt 优化、深度思考和规划之前，先建立目标契约，防止高效执行但偏离用户真正目标。

目标契约必须包含的六个字段（Objective / Success Criteria / Constraints / Non-goals / Verification Plan / Execution Strategy）见 `references/goal-contract.md` 的「目标契约必须包含」。

**行为**:
1. 从用户原始任务中提取上述字段
2. 若 Objective 或 Success Criteria 不清晰，优先使用 AskUserQuestion 澄清，不直接进入 Stage 1
3. 将 Goal Contract 写入 `--plan-dir/spec.md` 或 findings.md 的开头，供后续 Stage 3/4/5 复用
4. 后续计划、执行和验证必须回看该契约；如果目标变化，回到 Stage 0.5 更新契约后再继续

**不可跳过**，但低风险小任务可使用最小 Goal Contract（1 个 Objective + 1-3 条 Success Criteria + Verification Plan）。

### Stage 1: Prompt 优化

**调用**: `/prompt <任务表述>`

**输入**: 用户的原始任务表述
**输出**: 优化后的任务表述（评分报告 + 优化版本）

**行为**:
- 使用 prompt 技能对任务表述进行评分和优化
- 将优化后的版本作为后续阶段的输入
- 如果评分 >= 8/10，提示用户原始表述已足够好，询问是否跳过
- 如果 `references/spec-template.md` 存在，在优化后按模板生成结构化 spec 写入 `--plan-dir/spec.md`（仅 3+ 步骤或有明确功能需求时）

**跳过条件**: `--no-prompt`

### Stage 1.5: 需求探索（条件触发）

触发条件（双路径）、判断要点、核心行为与追问要点见 `references/clarify-checklist.md` 的「Stage 1.5 需求探索」；完整协议见 `<技能根目录>/flow/references/needs-exploration.md`。

**跳过条件**: 既非主干明确（无实现路径 / 技术选型 / 明确边界），且不确定项 < 3 且所有明确度 >= 7（任务已足够清晰）

### Stage 2: 深度思考（强制启用）

> 2a-2d 的编号是主题划分而非强制执行顺序——各子步按数据依赖自由编排（如消歧 2d 的对象是 spec.md 静态产物、与 2a 思考无数据依赖时可先行落盘），落盘时各自如实记录实际顺序。

#### 2a. Sequential Thinking

调用 Sequential Thinking MCP（默认 4K，`--think-hard` 升级为 10K），覆盖 6 个维度：
1. 任务分解 → 2. 依赖分析 → 3. 风险评估 → 4. 资源需求 → 5. 执行策略 → **6. 完整能力规划**

第 6 维（能力规划）的输入、`agent_hint.capabilities`、覆盖审计与默认匹配规则见 `references/capability-registry.md` 的「Stage 2 第 6 维：能力规划」。

完成后展示思考结论并记录到 findings.md。**禁用**: `--no-think`

**技能匹配确认钩子**（第 6 维度完成后）:
- 如果第 6 维度匹配到 2+ 个 superpowers 技能，使用 AskUserQuestion 确认匹配结果
- 展示每个匹配到的技能及其适用原因，让用户确认或调整
- 问题示例: "分析匹配到以下技能: TDD(C10) + writing-plans(C11) + code-review(C12)。是否全部启用？"
- 用户可调整后再进入 Stage 2b

#### 2d. 结构化消歧（条件触发）

如果 `references/clarify-checklist.md` 存在且 `--plan-dir/spec.md` 存在，按 8 维消歧清单扫描 spec.md，识别 Partial/Missing 项，取 Top 5 向用户提问。每个回答增量写回 spec.md。详见 `references/clarify-checklist.md`。

#### 2b. Mermaid 可视化

生成任务结构的可视化图表。因 excalidraw 等图形工具在终端中不可渲染，输出规范遵循全局 CLAUDE.md Mermaid 图表规范（Mermaid 代码块 + ASCII 字符画双输出），确保用户在终端能直接看到图表结构。

**图表类型**（按需选择 1-2 类）:
- 任务分解图 / 依赖关系图 / 执行流程图

**可选增强**: 若需 SVG 持久化，通过 `node <技能根目录>/mermaid/render.mjs <file>` 保存。

**可选增强（show-me，2026-09-07 用户裁定接入）**: 当方案依赖用户可能不熟悉的概念/机制（如引入新模式、新框架语义），或任务结构更适合 call tree/diff/pseudocode 形态表达时，调用 show-me skill 做形态速览与概念讲解——分工：mermaid+ASCII 管流程图，show-me 管结构速览与陌生概念可视化，不互斥。

**注意**: excalidraw 终端不可渲染，仅用于用户明确要求的高质量导出场景。

**禁用**: `--no-mermaid`

#### 2c. 三角色讨论

根据任务类型自动选择三个最相关角色，两轮讨论后综合最佳方案。结果记录到 findings.md。**禁用**: `--no-discuss`

### Stage 3: 确定性规划（用户确认点把关）

**遵循**: `planning-with-files` 模板格式 + `references/plan-quality.md` 质量标准

> **SDD 增强**: 如果 `--plan-dir/spec.md` 存在，基于 FR-xxx 和 US-xxx 组织 plan（生成 Coverage Matrix）；如果 `references/constitution-checklist.md` 存在，执行 Constitution Gates 检查——时点是 **task_plan.md 开始落盘之前**（作为规划的准入检查，而非落盘后补做）。

> **默认不进 Plan Mode（对话内确认，无弹窗）**；`--plan-mode` 显式进入 Plan Mode。反转依据与两条路径的完整说明见 `references/plan-approval.md`。

**行为（默认路径，无弹窗）**:

1. 用 Glob/Grep/Read 探索代码库，理解现有结构（**多仓/跨文件任务**：先按 `references/multi-repo-toolchain.md` 做环境与准备分档，探索优先 codegraph 定位、修改规划按 C36 四段式）。**探索纪律：只读，不修改任何代码**——本 Stage 的产出是 plan 文件，不是代码变更
2. 基于优化后的表述和深度思考结论，设计实现方案，直接形式化写入 `--plan-dir` 指定目录（遵循 planning-with-files 模板 + plan-quality.md Checklist）:
   - `task_plan.md` — 分阶段任务计划
   - `findings.md` — 研究发现（含思考/讨论结论）
   - `progress.md` — 执行进度追踪
3. 对 plan 执行 plan-quality.md 中的 Quality Checklist 自检
4. **用户确认点（Plan Mode 弹窗的替代关卡，不可跳过）**: 向用户展示 plan 全文 + 质量评分，AskUserQuestion 三选:
   - 批准 → 进入 Stage 3.5 独立审查
   - 修改 → 按用户意见修订后重新展示确认
   - 重新规划 → 退回本 Stage 第 1 步
5. 可选（show-me）: 方案依赖不熟悉概念、或用户需要人类向方案总览时，用 show-me 生成 HTML 方案页——task_plan.md 是给 agent 执行的（机器向），方案页是给人看懂方案的（人类向），两者不合并（2026-09-07 用户裁定接入）
6. **裁定写回机械化（2026-09-26 审计加装）**: 任何 AskUserQuestion 用户裁定的结果，必须在**下一动作之前**写回 spec.md（无 Clarifications 节先建节），并把「grep 复核已写入」并入该 Task 的完成判定。写回失败（如目标节不存在）时**当场建节重写，禁止留待稍后**。实测失守模式见 `references/goal-contract.md` 的「裁定写回」。

规划要点（每个 Phase 标注可否并行、Phase 间依赖明确、每个 Phase 有完成标准）见 `references/plan-quality.md` 的「规划要点」。

**STATE.md 写入**: 规划完成后，创建或更新 `.plan/STATE.md`:
- 记录 `current_stage: 3`、Phase 分解结果、Stage 2 核心结论
- 记录技能匹配矩阵摘要
- 设置 `next_action` 为 "Stage 3.5 Plan Review"（强制，Stage 3 的下一站）；3.5 通过后按序更新: "Stage 3.6 多角色面板评审" → "Stage 3.7 代码级细化"（代码任务）/ "Stage 4 智能执行"（非代码任务）
- 详见 `references/context-management.md` 的 STATE.md 模板

**跳过条件**: `--no-plan`

### Stage 3.5: Plan Review — 独立 Agent 审查（强制）

**触发条件**: 强制启用（flow-deep 定位为高风险任务，Plan Review 不可跳过）
**参考文档**: `references/plan-review.md`

**核心理念**: 用独立 Agent（全新上下文）审查 plan，消除"沉没成本偏差"。

**行为要点**（完整七步见 `references/plan-review.md` 的「Stage 3.5 执行步骤」）:

1. **暂停，向用户展示审查报告** — 半自动: 等待用户确认
2. 用户决策:
   - APPROVED → 继续 Stage 3.6
   - APPROVED_WITH_NOTES → 选择性采纳建议，更新 plan 后继续
   - NEEDS_REVISION → 退回 Stage 3 修改 plan
3. 审查结果写入 findings.md 的 Plan Review 章节

**Agent Prompt 模板**: 详见 `references/plan-review.md`

### Stage 3.6: 多角色面板评审（分档启用）

**触发条件**: 跨多专业域权衡（架构/安全/性能/数据/前端 ≥ 2 域）或不可逆高风险变更默认开启；单域常规复杂任务由 Stage 3.5 + Stage 5 独立验证覆盖（分档规则见 `references/panel-review.md`）
**参考文档**: `references/panel-review.md`
**跳过条件**: `--no-panel` 或未命中多域/高风险分档条件

**核心理念**: "Design Review Board"——多视角交叉验证，消除单角色盲区。与 Stage 3.5 的分工：3.5 是广度优先的快速 sanity check，3.6 是深度优先的专业维度评审。通过 **Auto-Decide Layer** 自动处理 80% 常规发现，只上浮 **Taste Decisions** 给用户。

> **原生对标**: 对应 Claude Code 原生 `/code-review <level>` 多智能体审查；`--panel-depth`（quick/basic/advanced）即 level 参数（工作量分级），与 Stage 3.5 的 `/review` 单次审查构成二分。

**行为要点**（完整七步见 `references/panel-review.md` 的「Stage 3.6 执行步骤」）:

1. **Final Approval Gate** — 只展示需要用户决策的内容:
   - Auto-Decide 摘要（按原则分组的统计）
   - Taste Decisions（每项含背景、来源、选项、推荐）
   - Blocked Issues（CRITICAL 级必须解决）
2. 用户决策:
   - APPROVE_ALL → 采纳全部建议 + Auto-Decide 结果 → Stage 3.7
   - SELECTIVE_ADOPT → 部分采纳（用户标注修改）→ Stage 3.7
   - REVISE_PLAN → 退回 Stage 3 修改 plan

**STATE.md 写入**: 面板评审完成后:
- 更新 `current_stage: 3.6`，记录角色选择、Auto-Decide 统计和综合结论
- 设置 `next_action` 为 "Stage 3.7 代码级细化"

### Stage 3.7: 代码级细化（条件触发）

**触发条件**: Stage 2 第6维（技能匹配）识别到 `code-implementation` 类型任务
**调用**: `superpowers:writing-plans`（通过 Skill tool 加载完整技能）
**跳过条件**: 任务不涉及代码实现（纯分析/研究/文档任务）
**读取**: `references/code-planning.md` — 输出格式、agent_hint 字段定义、TDD 步骤模板

> **注意**: 必须通过 Skill tool 加载 writing-plans 完整规范（包括 bite-sized 任务粒度、No Placeholders 规则、Self-Review checklist），而非自行简化。

### Stage 4: Execution Router（智能执行路由）

**核心理念**: Stage 4 不固定等于 `/multi-agent`。先根据 Goal Contract、task_plan.md 和并行收益选择执行后端，再启动执行。

**执行后端选择**:

| 条件 | 执行方式 |
|---|---|
| 单文件、单点、强顺序依赖或低风险改动 | 当前会话串行执行 |
| 2+ 独立子任务可并行，但不需要复杂控制流 | `/multi-agent` |
| 多维度审查、fan-out、loop-until-dry、发现→去重→验证→综合、或用户明确要求 Workflow | `Workflow` |
| 并行编辑同一仓库且存在冲突风险 | Workflow + worktree isolation，或退回串行 |

**Workflow Fit Gate**:
- 适合 Workflow：性能/安全/架构等多维审查、批量迁移、并行研究、独立验证、需要确定性 pipeline/parallel 控制流的任务
- 不适合 Workflow：简单单步修改、单文件错别字修正、需要连续人类判断的任务、编排成本明显高于收益的任务
- 选择 Workflow 前，必须说明为什么 Workflow 比串行或 `/multi-agent` 更合适；若用户未明确授权大规模编排，先征询确认

**默认调用**: `/multi-agent` 技能（注入 superpowers 技能指令）；当 Workflow Fit Gate 命中且用户授权时，使用 Workflow 作为执行后端。

**规模档位（与 Claude Code 原生 `/config` 动态工作流规模对齐）**: 选择 `/multi-agent` 时，按 multi-agent SKILL.md 的规模档位表设定并发代理数 —— small(1-2) / medium(3，默认安全上限) / large(>3，必须分批每批 ≤3)。**硬约束**（2026-08-24 二次校准，官方文档+两次实测；2026-09-11 上调同消息上限 2→3）: 有效并发 = 主会话（恒 1 路）+ 运行中 subagent + 其他活跃会话，同一条消息并发 agent 默认 ≤ 3 防 429/1302（4 并发+主会话实测触发、6 并发必触发；GLM Coding Plan 套餐口径 Lite 1 项目 / Pro 1-2 / Max 2+）；触发后暂停分发新 agent、主 Agent 用 Bash/grep/Tavily 接管关键路径、退避恢复。

**行为**:
1. 读取 Goal Contract、task_plan.md 中的任务分解
2. 读取 Stage 3.7 生成的每个 Phase 的 `agent_hint`（定义见 `references/code-planning.md`）
3. 识别可并行的子任务组
4. 为每个子任务分配合适的 Agent 类型（`agent_hint.subagent`）
5. **根据技能路由规则为每个 Agent 注入对应指令**（`agent_hint.type` → 路由表）
6. 代码实现任务默认单 Agent TDD 模式（减少串行紧耦合传话损耗）；仅高风险防作弊场景或用户显式 `--tdd-dual` 时启用双 Agent TDD（详见 `references/skill-routing.md`）
7. 并发启动 Agent 执行

#### Agent 分发方式（tmux 分屏优先，无 tmux 自动降级）

适用于 Stage 0~5 所有阶段。检测 `[ -n "$TMUX" ]` 并显式写出判定行后再分发（跳过检测 ≠ NO_TMUX）: Agent(name) 唯一命名并行分发（TeamCreate/team_name 已废弃）；在 tmux 且 pane 正常 → 自动分屏可视化；不在或 pane 故障 → **静默降级**为无分屏并发（不提示安装、不重试；Delegate 协议与规模档位不变）。

#### 分发前置自检：权限模式与写入作用域（执行型 agent 必做）

派发会写文件的 agent 前完成两项自检（写入作用域扫描、权限模式确认），未处理不派发。步骤与后果说明见 `references/stage4-dispatch.md`。

#### 技能路由规则（详细指令见 references/skill-routing.md）

- 代码实现类 Agent → 注入 TDD 工作流指令（RED-GREEN-REFACTOR）
- 代码审查类 Agent → 注入 Spec 合规 + 代码质量审查指令
- 并行分发策略 + Agent 完成后清理流程 → 详见 `references/skill-routing.md`
- 所有类型通用：外派 prompt 按「通用外派骨架」组装（技能加载 → Mandate → 任务 → 回报四态）；Mandate 用 `scripts/mandate.py` 从 spec.md 生成，不手写 → 详见 `references/skill-routing.md`

每个 Phase 的 Agent 完成后，进入下一个 Phase 前做快速确认:
三项快速确认与确认失败时的处理见 `references/stage4-dispatch.md`。

#### Agent 与 Pane 自动清理

> **适用范围（2026-08-28 补）**: 本节适用 **Stage 0-5 全部 agent 分发点**——含 Stage 3.5 plan-reviewer、Stage 3.6 面板等评审型 agent，非仅 Stage 4 执行 agent。任何「Agent completed 且不被复用」时点即应关闭。NO_TMUX 降级模式下清理对象是 **TaskStop 该命名 agent**（mailbox 型 agent 完成后静默 idle 不自动退出，「kill pane」仅为 tmux 附加动作，不能替代 agent 本体关闭）。实测教训：panel 五席评审返回后 idle 未清——规则挂在 Stage 4 语境 + pane 措辞掩盖 agent 本体清理，两因叠加未触发。

> 完整清理脚本（即时清理 + 孤儿清理 + 全局清理）见 `<技能根目录>/flow/references/cleanup-procedure.md`

- 即时清理: Agent completed 且不被复用 → `TaskStop <name>`（NO_TMUX 唯一动作）/ shutdown → kill pane（IN_TMUX 附加）

#### 退回 Plan 协议（Stage 4 异常处理）

**核心理念**: 执行中遇到意外时，第一反应是"plan 哪里假设错了"，而不是"让我直接修"。

> 完整协议（含异常分类、Fallback 操作步骤、特殊情况处理）见 `references/fallback-protocol.md`

**关键规则**: 执行偏差 → 直接修复 | Plan 假设有误 → 触发 Plan Fallback（暂停→记录→分析→更新→确认→继续）| 同一 Phase 2 次 Fallback → 退回 Stage 2

**串行替代**: 当 `--no-multi` 时，在当前会话中按 task_plan.md 顺序逐步执行，每完成一个 Phase 更新 progress.md。

**STATE.md 写入**: 每个 Phase 的 Agent 完成后:
- 更新 `current_phase` 和 `completed_phases` 列表
- 记录该 Phase 的关键决策 (为什么选择 X 而非 Y)
- 更新 `progress` 百分比
- 设置 `next_action` 为下一个 Phase 或 "Stage 5 验证"
- 若上下文压力 > 75%，同时更新 `blockers` 并触发压缩

**跳过条件**: `--no-multi`

### Stage 5: Goal Verification（按目标契约完成验证）

**调用**: `superpowers:verification-before-completion`（通过 Skill tool 加载完整技能）

> 完整验证协议（含行为步骤、铁律、证据要求）见 `<技能根目录>/flow/references/stage5-verification.md`

**铁律**: No completion claims without fresh verification evidence. 禁止 "should work"、"probably"。存在测试改动时先跑 `python3 <本技能目录>/scripts/check_test_diff.py --repo .` 防断言削弱；高风险/UI/兼容交付派全新上下文独立 Evaluator 核验（详见 `<技能根目录>/flow/references/stage5-verification.md`）。

逐条核对 Stage 0.5 的 Success Criteria。按 references/stage5-acceptance.md 取证；按 references/stage5-host.md 绑定宿主后，以闸门结论和唯一准入为准，5.5/5.7 不再独立发起续跑。并排报告程序判定与下列证据表：

| Success Criteria | Evidence | Status |
|---|---|---|
| 来自 Goal Contract 的成功标准 | 命令输出 / 文件路径 / 测试结果 / 人工检查点 | Pass / Fail / Needs Review |

**完成状态只能使用**:
- `DONE`：所有 Success Criteria 均有新鲜证据证明通过
- `PARTIAL`：部分标准未完成，但剩余项、原因和下一步已明确列出
- `BLOCKED`：需要用户输入、权限、外部系统或需求确认

若任一 Success Criteria 为 `Fail` 或关键项为 `Needs Review`，不能声明 DONE，必须进入 Stage 5.5，或按失败类型回退：
- 执行偏差 → 返回 Stage 4 最小修复
- Plan 假设错误 → 返回 Stage 3 更新计划
- 目标或成功标准不清 → 返回 Stage 0.5 更新 Goal Contract

**STATE.md 写入**: 验证完成后设置 `current_stage: 5`，记录 Goal Verification 表。若全部通过: `status: completed`。若有失败: `next_action` 为 "Stage 5.5 迭代修复" 或对应回退 Stage。

**不可跳过**

### Stage 5.5: 自主迭代优化（参数控制）

**触发条件**: `--iterate N` 参数 或 Stage 5 验证结果中有未达标项
**调用**: `auto-iterate` skill（如果可用）；否则使用内置降级模式

> 完整协议（含参数构造、渐进式 Guard 策略、auto-iterate 集成、降级模式）见 `<技能根目录>/flow/references/stage55-iteration.md`

**渐进式 Guard 策略**（推荐）: 早期冒烟测试 → 中期集成测试 → 后期全量测试。全量 guard 太早会扼杀创新方向探索。

**与 auto-iterate 集成**: 已安装 → 完整迭代协议（Guard 双检查、卡住策略、崩溃恢复） | 未安装 → 降级简化循环（分析→变更→commit→验证→keep/revert）

**每 5 轮迭代打印进度摘要，N 轮用完后打印最终总结**

**跳过条件**: 不使用 `--iterate` 参数且 Stage 5 全部达标

### Stage 5.7: Ralph Loop 强制持续（自动触发）

**触发条件**: Stage 5.5 迭代用完仍未达标 + Ralph Loop 插件已安装 + `--no-ralph` 未设置
**调用**: Ralph Loop 插件（Stop Hook 机制）
**参考**: `references/ralph-integration.md`

**STATE.md 写入**: 启动时 `current_stage: 5.7` + `ralph_status: active`；每轮更新 `ralph_iteration`；完成时 `ralph_status: completed`

**跳过条件**: Stage 5.5 全部达标 | `--no-ralph` | Ralph Loop 插件未安装

### Stage 5.8: 跨会话经验沉淀（Cross-Session Distillation）

**触发条件**: Stage 5 Goal Verification 为 DONE（所有 Success Criteria 均有新鲜证据证明通过）
**调用**: auto-skill 的记录机制（第 5 步）

核心理念、五步行为、沉淀维度参考、自审落盘要求与 STATE.md 写入见 `references/distillation.md`。

**跳过条件**: `--no-distill` 或 Goal Verification 非 DONE

Stage 5 验证通过后的收尾工作:

1. **tmux 全局清理**（IN_TMUX 时）: shutdown 全部剩余 Agent → 倒序 kill 非 MAIN_PANE → 验证（TeamDelete 已废弃，无需调用）
2. 汇总所有 Agent 的执行结果
3. 更新 progress.md 和 task_plan.md 状态
4. **最终 STATE.md 写入**: 设置 `status: completed`，记录总结和后续建议，清空 `next_action`
5. 向用户展示最终结果和总结
6. 如有未完成的任务，提示后续步骤

## 参数速查

```
/flow-deep [options] <任务表述>

阶段: --no-prompt | --no-plan | --plan-mode(Stage3 进 Plan Mode, 有审批弹窗) | --no-multi(串行) | --no-recall | --no-context-guard(禁用上下文容量检测弹窗)
思考: --think-hard(10K) | --no-think | --no-mermaid | --no-discuss | --no-skill-match
执行: --no-tdd | --tdd-dual | --no-review | --no-panel | --panel-roles "R01,R02" | --panel-depth quick|basic|advanced | --no-prime
迭代: --iterate N | --guard <cmd> | --ralph-max N | --no-ralph | --no-distill
调试: --dry-run(仅计划)
配置: --plan-dir <dir>（多 feature 用 .plan-feat-<name>/） | --agents <types> | --lang <zh|en>
```

## 注意事项

- Stage 0 不可跳过，Stage 2 默认全开（与 /flow 的核心区别）
- 每个阶段完成后向用户展示简报并确认，失败时不自动跳过
- ST 完成后将每一步 thought 排序展示
- **执行器 fail-fast 纪律（2026-09-26 审计加装）**: 同一工具调用**连续 2 次返回同类错误**（如 TaskStop "No task found"）即停手——不得第三次重复同参调用；此纪律适用于全部工具，处置与实测失守模式见 `references/iron-laws.md` 的「执行器 fail-fast 纪律」。

### 通用参数行为

`--plan-mode` Stage 3 显式进 Plan Mode（默认不进，对话内确认无弹窗） | `--dry-run` 仅预览 Stage 0-3 | `--agents <types>` 覆盖 Agent 类型 | `--lang <zh|en>` 输出语言 | `--no-tdd` 禁用 TDD | `--tdd-dual` 双 Agent TDD | `--no-review` 跳过代码审查 | `--no-prime` 禁用 prime-agent 自动路由（security-audit/code-verification 退回 Claude Code 原生）
