# Stage X: 上下文管理详细指令

> 本文件由 flow-deep SKILL.md 引用，在长时间运行时按需执行。

## 目录

  - 概念
  - 文件模板
  - 更新规则
  - 恢复协议
  - 迭代轮轻量档位
  - 大小控制
- 触发条件
- 主动 Checkpoint 与 Handoff 协议（Context Guard）
  - 检测方法
  - 四选项语义（超阈值时 AskUserQuestion）
  - 保存动作清单（选项 a/b 共同部分）
  - 自动交接协议（Auto Handoff，2026-08-28 新增）
  - HANDOFF.md 模板（选项 b 生成，写入 `<plan-dir>/HANDOFF.md` 并在终端展示全文）
  - 与恢复协议的衔接
  - 设计宪法自检记录（2026-08-20 新增本协议时）
- 压缩矩阵
  - Stage 2 输出压缩
  - Stage 3.7 输出压缩
  - Stage 4 中间结果压缩
- 符号系统（快速压缩）
- 恢复检查点
- 与 /compact 的协作
- 避免压缩的内容
- 示例：Stage 2 完成后压缩
- References 加载时序
- Context Guard 阈值表（原 SKILL.md「上下文管理」正文）

## STATE.md 活记忆

### 概念

STATE.md 是 flow-deep 管道的跨会话持久化文件，存放在 `<plan-dir>/STATE.md`（默认 `.plan/STATE.md`；多 feature 项目用 `.plan-feat-<name>/STATE.md` 隔离上下文）。它解决的核心问题: 当对话上下文被 `/clear` 或因 token 溢出重置时，flow-deep 能从精确位置恢复，而不是从头开始。

**Run ID 与 Workflow Name（借鉴 OTel workflow.run_id / workflow.name 语义）**: 每次工作流运行分配唯一 Run ID（如 `flow-deep-20260707-1430-pay-refactor`），用于：① 跨会话恢复时明确"这是哪个 run" ② Stage 5.8 经验沉淀时标注来源 run，便于回溯 ③ 多 feature 并行时（.plan-feat-<name>/）避免运行串台。这是文件层的命名空间，不依赖 OTel 基础设施——原生 OTel 属性面向配了 OpenTelemetry 后端的用户，skill 层只在 STATE.md 借鉴其"运行实例可追溯"的思路。

**设计借鉴**: 源自 GSD 的 STATE.md 模式 -- 一个精简的 (< 80 行) 活记忆文件。

### 文件模板

```markdown
# Flow-Deep State

## Task Reference
Run ID: flow-deep-[YYYYMMDD-HHMM]-[slug]  # 唯一运行标识（借鉴 OTel workflow.run_id；溯源+多feature隔离）
Workflow Name: [任务简短标识]  # 对应 OTel workflow.name
Task: [任务表述]
Plan Dir: .plan/  # 或 .plan-feat-<name>/（多 feature 项目，参见 planning-with-files）

## Current Position
Stage: [0-5 / completed]
Phase: [current-phase-id / null]
Status: [initializing / thinking / planning / executing / verifying / completed]
Waiting on: [user / agent / external / none]  # 在等谁——由 Latest return 按下方「Waiting on 推导规则」推导，不凭感觉填
Latest return: [none / DONE / DONE_WITH_CONCERNS / NEEDS_CONTEXT / BLOCKED]  # 最近一次 agent 回报的首行状态；本次运行还没有回报填 none
Last Updated: [YYYY-MM-DD HH:MM]

Progress: [N/M phases done, ~X%]

## Stage 2 Conclusions (compact)
**Core Decision**: [一句话核心结论]
**Phases**: [N phases, M parallelizable]
**Risk Top-3**: [risk-1, risk-2, risk-3]
**Skill Match**: [TDD / parallel / review / iterate]

## Phase Progress

| Phase | Description | Status | Key Decision |
|-------|-------------|--------|-------------|
| 1 | [desc] | completed | [decision or -] |
| 2 | [desc] | in_progress | - |
| 3 | [desc] | pending | - |

## Decisions Log
- [Stage/Phase] [decision]: [why] — [timestamp]

## Blockers / Concerns
- (none / or list active blockers)

## Session Continuity
Last Session: [YYYY-MM-DD HH:MM]
Stopped At: [what was happening]
Next Action: [specific action to resume — must be actionable without reading other files]
Auto Handoff: [disabled / enabled(YYYY-MM-DD HH:MM 用户选择)]
Handoff Count: [N / max（默认 3，--handoff-max 调整）]
```

### Waiting on 推导规则

`Waiting on` 回答「现在在等谁」，恢复会话时一眼判断要不要找人。它是 `Latest return` 加当前事实的推导结果，不是印象：

| 情况（自上而下，先命中先算） | Waiting on |
|---|---|
| 有等你裁定的事项：Plan 确认点、Taste Decision、Context Guard 弹窗、Plan Fallback 的确认；或 Latest return 是 BLOCKED / NEEDS_CONTEXT 且还没补上下文重新派发 | user |
| 有 agent 正在运行（包括补了上下文重新派发的） | agent |
| 在等外部系统：CI、网络、第三方服务 | external |
| 其余 | none |

已接入 [共享任务入口](task-lifecycle.md) 的运行，由开工、收尾更新标准字段。程序生成区以外继续写人工说明。旧流程写完 STATE.md 用脚本机检取值与一致性：`python3 <本技能目录>/scripts/check_state.py <plan-dir>/STATE.md`（退出码 1 会逐条列出原因）。

### 更新规则

| 触发时机 | 更新区块 | 注意事项 |
|----------|---------|---------|
| Stage 0-2 | (无 STATE.md) | 不创建文件。这些阶段快速且依赖对话上下文，中断时直接从对应 Stage 重做 |
| Stage 3 完成 | Current Position, Stage 2 Conclusions, Phase Progress | 首次创建 STATE.md |
| Stage 3.5 完成 | Phase Progress (Plan Review 结论) | 强制启用 |
| Stage 3.6 完成 | Phase Progress (Panel Review 结论) | 按任务分档启用 |
| Stage 3.7 完成 | Phase Progress (agent_hints 摘要) | 仅代码任务触发 |
| Stage 4 每个 Phase 完成 | Current Position, Phase Progress, Decisions Log | 记录该 Phase 的关键决策 |
| 每次收到 agent 回报 | Current Position (Latest return, Waiting on), Blockers | 先改 Latest return，再按「Waiting on 推导规则」改 Waiting on；BLOCKED / NEEDS_CONTEXT 写进 Blockers |
| Stage 5 完成 | Current Position (status), Blockers | 记录未通过项 |
| Context Guard 保存（选项 a/b/d） | Session Continuity, Phase Progress | 必须写 Next Action；选项 b/d 额外生成 HANDOFF.md；选项 d 额外写 Auto Handoff / Handoff Count |
| 执行后处理 | Current Position (completed), 清空 Next Action | 最终状态 |
| 暂停/中断 | Session Continuity | 必须写 Next Action |

### 恢复协议

当 flow-deep 启动时检测到 `.plan/STATE.md` 存在:

1. **HANDOFF 入口**: 若用户以 HANDOFF.md 内容（或"读 .plan/HANDOFF.md"）开场，按其指引进入下述流程；恢复完成后可删除 HANDOFF.md（STATE.md 才是持久锚点）
2. **读取** STATE.md 的 Current Position 和 Session Continuity
   - `Waiting on` 为 user 时，恢复后的第一件事是把待裁定的事项重新摆给用户
3. **展示** 给用户: "上次停在 Stage X Phase Y: [last action]。是否恢复?"
4. **恢复路径**:
   - Stage 0-2 中断 → 从中断的 Stage 重新开始 (这些阶段快速且依赖上下文)
   - Stage 3 中断 → 重新规划 (规划依赖思考上下文)
   - Stage 4 中断 → 从 STATE.md 的 Phase Progress 继续 (执行结果已 git commit)
   - Stage 5 中断 → 直接重新验证
5. **重新开始**: 备份 STATE.md → STATE.md.bak，重新走全流程

### 迭代轮轻量档位（同任务后续轮 · 2026-09-26 审计加装）

> 实测背景：wiki 建设任务第二/三轮（按 SOP 扩产模块页）四件套逐字节冻结、豁免 3.5/3.6，流程真实合理但**零留痕**——独立审计判「事实脱管」。本档位让扩产轮合法化而非脱管。

同一任务的后续迭代轮（如 wiki 逐模块扩展、批量同类改动），经用户以明确指令授权（「继续第 N 模块」级）后，可豁免 Stage 2 全开 / 3.5 / 3.6，但**三件必备不可省**：

1. **Goal Contract 增量节**：spec.md 追加本轮目标（哪怕三行——轮次、对象、完成标准）
2. **验证断言落盘**：命令与输出记入 findings.md（禁止只留对话/STATE 一行——「做了但没落盘」在审计中等于证据链断裂）
3. **授权留痕一行**：findings/STATE 记「本轮按迭代轮轻量档位走，授权来源 = 用户 <原话>，豁免 2/3.5/3.6」

另：tmux 真进程子代理（split-window + claude CLI 形态）与主会话共享 .plan/ 时的写入协调——**先读后写或限定追加区**，禁止盲写整文件（多写者并发覆盖隐患）。

### 大小控制

STATE.md 必须 < 80 行。如果超过:
- Decisions Log 只保留最近 5 条 (完整记录在 findings.md)
- Blockers 只保留活跃项 (已解决的删除)
- Phase Progress 用表格而非列表

**原则**: STATE.md 是"读取一次即知当前位置"的摘要，不是详细档案。详细信息引用 task_plan.md / findings.md / progress.md。

---

## 触发条件

| 条件 | 检测方式 | 优先级 |
|------|---------|--------|
| Stage/Phase 边界脚本实测 > 70% | `scripts/check_context.py`（transcript usage 真值） | P0 |
| System warning "context exceeds N%" | 系统提示（出现时通常已晚，兜底信号） | P1 |
| Agent 返回 usage > 100K tokens | 工具返回 | P2 |

> 模型无法自感 context 占用，百分比必须来自脚本实测，不做"人工判断"式预估。

## 主动 Checkpoint 与 Handoff 协议（Context Guard）

> 目的：在 auto-compact / context 溢出**之前**，把进度锚定到文件系统，让下一个 agent 能无损续接。
> 与被动压缩的区别：压缩是"继续本会话"的续命手段；checkpoint 是"可控交接"的存档手段。两者互补，弹窗决策先于压缩。

### 检测方法

每个 Stage / Phase 完成点运行（Stage 3 起与下方「更新规则」表的 STATE.md 更新时机同步；Stage 0-2 边界单独执行，此时尚无 STATE.md）：

```bash
python3 <本技能目录>/scripts/check_context.py --threshold 70
```

- 原理：读取当前会话 transcript（`~/.claude/projects/<cwd-key>/<session>.jsonl`）最后一条 assistant 消息的 usage（input + cache_read + cache_creation + output），除以窗口大小。这是 Claude Code 汇报的真值，非估算。
- exit code：`0` 正常（不弹窗）| `1` 超阈值（进入弹窗）| `2` 检测失败（**静默降级**为原压缩矩阵，不阻塞管道）。
- 输出含 `session=` 和 `first_msg=`（会话首条消息摘要）——并行多会话时据此核对是否读对了会话。**注意**：skill 由框架注入前导时，first_msg 显示的是环境信息（如 "Base directory for this skill: ..."）而非任务本体，此时以两条信号判定：① `mtime` 与检测时刻接近（当前活跃会话持续写入）② 连续两次采样 tokens_used 单调上升。确认读错后用 `--session` 纠偏（接受纯文件名或绝对路径）。
- 1M 窗口模型加 `--window 1000000`。
- 限制：采样式检测，Stage 中间的 context 暴涨由 P1 系统警告兜底。

### 四选项语义（超阈值时 AskUserQuestion）

| 选项 | 动作 | 语义 |
|------|------|------|
| a) 保存并继续 | 更新 STATE.md / progress.md → 按压缩矩阵处理中间结果 → 继续本会话 | 还想在本会话跑完，只要存档保险 |
| b) 保存并交接 | 更新五件套（STATE/task_plan/findings/progress/spec，spec.md 存在时）→ 生成 HANDOFF.md → 提示用户开新会话 | 主动换窗口，避免 context rot |
| c) 跳过 | 仅记录本次跳过，不改文件 | 用户判断当前阶段收尾很快，不值得存档 |
| d) 交接并记住自动 | 执行选项 b 全部动作 → STATE.md 写入 `Auto Handoff: enabled` | 本次会话后续边界达到自动交接阈值时免弹窗直接交接；续接会话继承此偏好（见「自动交接协议」） |

**节流**：同一 Stage 边界最多弹一次；选 c) 后下个边界重新检测再问（阈值未降则再弹，但同一 Stage 不重复）。

**无交互降级**（子代理 / headless 场景 AskUserQuestion 不可用）：默认执行选项 a（保存并继续——可自主完成的最小破坏项），四选项文案与决策理由落盘到 progress.md 或执行日志，**不静默跳过、不杜撰用户选择**。HANDOFF.md 的交付同样以此为准：非交互场景以文件落盘为交付（终端展示仅交互场景执行）。例外：若 Auto Handoff 已 armed，动作链本就无弹窗环节，非交互场景直接执行完整自动交接（tmux 不在时按降级路径落盘打印命令）。

### 保存动作清单（选项 a/b 共同部分）

1. 更新 `<plan-dir>/STATE.md`：Current Position、Phase Progress、Session Continuity（Stopped At / **Next Action 必须具体可执行**，不依赖读其他文件）
2. 更新 `progress.md`：本阶段完成项 + 证据（文件路径/测试结果）
3. 更新 `task_plan.md`：Phase 状态标记（completed / in_progress / pending）
4. （仅选项 b）同步刷新 findings.md 关键决策区，保证新会话单读文件即可还原决策脉络
5. （仅选项 b）若 `spec.md` 存在（Goal Contract 所在，交接时最有价值），核对其中 Success Criteria 与实际进度是否同步

### 自动交接协议（Auto Handoff，2026-08-28 新增）

> **决议变更记录**: 宪法自检 #4 原为"只询问不自动交接"（2026-08-20）。2026-08-28 用户决议修订为"弹窗但可记忆"——自动交接必须经用户显式选择（选项 d）进入，不做全局默认。控制权语义保留：自动化的入口 = 用户做选择的时刻。

**进入自动状态的三种方式**:
1. 弹窗选 d)「交接并记住自动」（显式 opt-in，主入口）
2. 续接会话继承：新会话读 STATE.md 时 `Auto Handoff: enabled` 随恢复协议带入
3. 会话中用户口头开启（如"之后自动交接吧"）→ 等同选项 d，写入 STATE.md

**退出**: 用户口头关闭 / `--no-auto-handoff` 参数 → STATE.md 写回 `disabled`。

**触发与动作链**（armed 状态下，Stage/Phase 边界实测 ≥ 75%）:
1. 跳过弹窗，直接执行选项 b 全部保存动作（五件套 + HANDOFF.md）
2. `Handoff Count` +1；若达到上限（默认 3，`--handoff-max N` 调整）→ 不再 spawn，改为提示"接力已达上限，请人工接管"，防无限接力环
3. spawn 续接会话（见下）
4. 本会话输出移交报告（HANDOFF.md 路径 + 新窗口名 + 接力代数）后停止接收新任务。**会话不自杀**：Claude Code 无安全自终止机制，旧窗口由用户手动关闭

**spawn 续接会话**（tmux 优先；无 tmux 静默降级为打印命令，文件落盘即交付）:

IN_TMUX（`[ -n "$TMUX" ]` 显式判定）时:

```bash
tmux new-window -n "handoff-<run-id>-g<N>" -c "$PWD" \
  "CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=1 claude --permission-mode bypassPermissions \"\$(cat <plan-dir>/HANDOFF.md)\""
```

三个关键点（官方文档核实，2026-08-28）:
- `CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=1`（v2.1.172+）: 从会话内 Bash 启动的嵌套交互式 TUI 默认被排除在 `--resume`/历史/`claude agents` 之外，此变量保证续接会话可追溯
- `-c "$PWD"`: tmux 新窗口默认目录可能不是当前 pane 的 cwd，显式锚定项目目录
- HANDOFF.md 即新会话的初始 prompt，其"必读文件"清单触发恢复协议

**bypassPermissions 统一（2026-09-14 实测后用户决策）**: spawn 命令加 `--permission-mode bypassPermissions`，与下文「交接即续接（Handoff Relay）」一段同款——理由同源: 续接会话执行的是原会话已授权工作，逐项再弹等于让用户重复点头。实测依据（2026-09-14，v2.1.268 headless 对照）: 无 flag 时续接会话落 acceptEdits（继承 defaultMode），工作目录外写文件被权限层拦截；带 flag 后 transcript `permissionMode=bypassPermissions`、目录外放行。`--dangerously-skip-permissions` 与本 flag 实测等效（transcript 同落 bypassPermissions），选用本 flag 因语义精确且无「仅推荐无网沙箱」警告语。bypass 只免权限弹窗不免 workspace trust 弹窗，pretrust 预信任仍是必要前置（见 SKILL.md Handoff Relay 节）。选 tmux 而非 headless 的原因相应更新: 新会话是用户可见可交互的真会话，异常时可人工接管（权限确认不再是 tmux 的存在理由）。

无 tmux 降级: 打印单条命令 `claude --permission-mode bypassPermissions "$(cat <plan-dir>/HANDOFF.md)"` 由用户执行，其余动作（五件套 + 计数 + 报告）不变。

**阈值分工**: ≥70% 且未 armed → 弹窗（四选项）；≥75% 且 armed → 自动交接。75% 留出写文件与 spawn 的余量；auto-compact 在窗口边界才触发，本协议始终跑在它前面。

**多会话串扰**: spawn 后旧会话不再做 Guard 检测；check_context.py 的 mtime 竞争由 first_msg 核对 + `--session` 纠偏兜底（见「检测方法」节）。

**宪法自检（2026-08-28 增补）**:
1. 必要性 ✓ — spawn 续接与偏好记忆均为现有能力空白
2. 可拆性 ✓ — 全部挂在现有边界检查点，未新增 Stage；脚本层零新增（check_context.py 参数复用）
3. 可跳过性 ✓ — 不选 d 即永不自动；`--no-auto-handoff` 随时退出；`--handoff-max` 防失控
4. 控制权 ✓ — 自动化进入点 = 用户显式选择时刻；宪法 #4 为修订而非推翻（见顶部决议记录）

**交接即续接（Handoff Relay, 2026-09-14 加装）**: 「保存并交接」分支在 HANDOFF.md 落盘**之后**追加一问——「立即开新会话续接？」。用户选「是」才执行（控制权在用户：交接是点头过的，开新会话是新的动作，不能替用户决定；宪法第 3/4 问依据）。执行序: ①`bash <技能根目录>/multi-agent/scripts/pretrust-cwd.sh <仓根>`（防新会话 trust 弹窗）②在 tmux（`[ -n "$TMUX" ]` 判定）则 `tmux new-window -n <feature> 'cd <仓根> && claude --permission-mode bypassPermissions "继续上次任务: 先读 HANDOFF.md, 再 /flow-deep 恢复"'`——`claude "<初始指令>"` 位置参数启动 TUI 即自动发送，新会话是用户可见可交互的真会话; **bypassPermissions 的理由**: 续接会话执行的是原会话已授权过的工作（HANDOFF 里的动作都是既定项），逐项再弹权限等于让用户把刚点过的头再点一遍; 但 bypass 只免权限弹窗**不免 workspace trust 弹窗**（pretrust 仍是必要步骤，见 multi-agent 经验）; 保守用户可去掉该 flag 退回交互确认; 无 tmux 则**打印等价命令让用户自贴**（不开系统终端窗口——越权，环境自适应同 multi-agent 降级哲学）。初始指令双保险设计: 自然语言「先读 HANDOFF.md」保证诊断/纪律/队列必被加载（恢复协议的 STATE.md 只含位置不含这些），skill 触发词交由 description 兜底。禁用: `--no-relay`。全自动 Stop hook 版（会话结束检测 HANDOFF mtime 自动 spawn）为 L2 挂账，未过宪法四问前不实施。

### HANDOFF.md 模板（选项 b 生成，写入 `<plan-dir>/HANDOFF.md` 并在终端展示全文）

> 遵循 claude-handoff 经验：**不复制五件套内容，只引导新 agent 按序去读**——重复内容会随进度过期，路径引用不会。

```markdown
# HANDOFF — flow-deep 衔接 prompt（Run ID: <run_id>）

你是接续上一个会话的 agent。上一个会话在 context <N>% 处主动 checkpoint（接力第 <G>/<max> 代，Auto Handoff: <enabled|disabled>）。

## 任务
<任务一句话>（详见 .plan/spec.md Goal Contract）

## 当前进度
- 已完成: <Stage/Phase 列表 + 一句话结果>
- 进行中: <Phase + 停在哪一步>
- 未开始: <Phase 列表>

## 必读文件（按序）
1. .plan/STATE.md — 恢复锚点（Stage/Phase/Next Action）
2. .plan/task_plan.md — 后续 Phase 定义与完成标准
3. .plan/findings.md — 关键决策与 Plan/Panel Review 结论

## 建议
- 先读 STATE.md，按恢复协议从 Next Action 继续
- 建议技能: <按 agent_hint 匹配，如 TDD / code-review>
- 注意事项: <未解决的 blocker / 需要用户确认的事项>

（敏感信息勿写入——本文件会成为新会话的 prompt）
```

生成后提示用户：「已生成 `.plan/HANDOFF.md`。开新会话后粘贴该文件内容（或直接说『读 .plan/HANDOFF.md 按指引继续』）。」

### 与恢复协议的衔接

新会话从 HANDOFF.md 进入 → 被引导读 STATE.md → 走现有「恢复协议」（Stage 4 中断从 Phase Progress 继续）。HANDOFF.md 在恢复完成后可删除（一次性文件，STATE.md 才是持久锚点）。恢复时 STATE.md 的 `Auto Handoff: enabled` 随之带入续接会话（偏好跨代继承，防每代重复弹窗）；用户可随时口头关闭。

### 设计宪法自检记录（2026-08-20 新增本协议时）

1. 必要性 ✓ — 替换不可靠的"P1 人工判断"；HANDOFF 生成无现有能力覆盖（claude-handoff 是立即后台交接且禁模型调用，语义不同）
2. 可拆性 ✓ — 协议落在 references + 脚本，不新增 Stage，挂在现有边界检查点
3. 可跳过性 ✓ — `--no-context-guard`；弹窗本身即询问
4. 控制权 ✓ — 只询问不自动交接；检测失败静默降级不阻塞

## 压缩矩阵

### Stage 2 输出压缩

| 内容 | 原始形式 | 压缩形式 | 压缩率 |
|------|---------|---------|--------|
| Sequential Thinking | 完整思考过程 | 最终结论 + 3 个关键 insight | 70% |
| Mermaid 图 | 完整代码 | 描述性摘要 + 关键节点 | 80% |
| 三角色讨论 | 两轮对话 | 综合方案（1-2 段） | 75% |

**压缩模板**:
```markdown
## Stage 2 摘要

**结论**: [一句话核心结论]

**子任务**: [N 个，M 个可并行]
- Task 1: [描述] → 可并行
- Task 2: [描述] → 依赖 Task 1
- ...

**技能匹配**:
- 代码实现 → TDD
- 独立模块 → 并行分发
- 完成后 → 代码审查

**风险**: [Top 3 风险]
```

### Stage 3.7 输出压缩

| 内容 | 原始形式 | 压缩形式 | 压缩率 |
|------|---------|---------|--------|
| 完整代码示例 | 每个 Phase 的完整代码 | agent_hint 摘要 | 90% |
| TDD 步骤 | 5 步详细描述 | 依赖关系图 | 60% |

**压缩模板**:
```yaml
agent_hints:
  phase-1:
    type: code-implementation
    subagent: voltagent-core-dev:backend-developer
    files:
      create: [auth.py]
      modify: [config.py]
      test: [test_auth.py]
    tdd: true
    depends_on: []
  phase-2:
    type: code-implementation
    subagent: voltagent-core-dev:backend-developer
    files:
      create: [gateway.py]
    tdd: true
    depends_on: [phase-1]
```

### Stage 4 中间结果压缩

| 内容 | 原始形式 | 压缩形式 | 压缩率 |
|------|---------|---------|--------|
| Agent 执行日志 | 完整输出 | 结果摘要 | 85% |
| 测试输出 | 全部测试结果 | 通过/失败统计 | 90% |
| 代码 diff | 完整 diff | 变更文件列表 + 功能描述 | 70% |

**压缩模板**:
```markdown
## Agent [name] 完成摘要

**状态**: ✅ completed
**耗时**: [duration]
**产出**:
- 创建: [file1, file2]
- 修改: [file3]
- 测试: [N passed, M failed]
**关键变更**: [一句话描述]
```

## 符号系统（快速压缩）

使用 `context-optimization` skill 的符号系统减少 token：

| 场景 | 原始 | 压缩后 |
|------|------|--------|
| 状态 | completed / in_progress / failed | ✅ / 🔄 / ❌ |
| 依赖 | A depends on B | A → B |
| 结论 | therefore / because | ∴ / ∵ |
| 风险 | security risk / performance issue | 🛡️ / ⚡ |

## 恢复检查点

STATE.md 优先于 checkpoint YAML。当 STATE.md 存在时，以其 Session Continuity 为恢复依据。

压缩后 STATE.md 必须同步更新，保持作为唯一恢复入口。仅当 STATE.md 不存在时，才使用以下最小状态：

```yaml
checkpoint:
  current_stage: [0-5]
  current_phase: [phase-id or null]
  task_plan_path: [.plan/task_plan.md]
  completed_phases: [phase-1, phase-2, ...]
  pending_phases: [phase-3, phase-4, ...]
  critical_findings: [finding-1, finding-2, finding-3]
  next_action: [具体动作]
```

## 与 /compact 的协作

当用户手动执行 `/compact` 时，flow-deep 应：

1. **暂停当前阶段**: 记录 checkpoint
2. **等待压缩完成**: 不要在压缩过程中执行新任务
3. **恢复执行**: 从 checkpoint 继续

**PreCompact hook 兜底（可选，默认不配置）**: 极端场景（Stage 中间 context 暴涨直接触发 auto-compact，跳过边界检测）下，可给 PreCompact hook（matcher `auto`）配一段同步脚本，在压缩前落盘一个指向 STATE.md 的标记文件。注意官方语义（2026-08-28 核实）：PreCompact 的 stdout **不进入上下文**、模型**没有** turn 响应——脚本只能做文件操作，不能指挥模型写 handoff。本协议的 75% 前置检测已保证跑在 auto-compact 之前，故默认不配。

## 避免压缩的内容

以下内容**不可压缩**（必须保持完整）：

1. `task_plan.md` 的 Phase 定义和完成标准
2. `agent_hint` 的 files/test/depends_on 字段
3. 当前正在执行的 Agent 的 prompt
4. Stage 5 验证的完整检查清单

## 示例：Stage 2 完成后压缩

**Before** (完整 Sequential Thinking 输出，~3000 tokens):
```
思考 1: 首先分析任务... [500 字]
思考 2: 识别依赖关系... [400 字]
思考 3: 评估风险... [600 字]
...
思考 15: 最终方案... [300 字]
```

**After** (摘要形式，~800 tokens):
```
## Stage 2 摘要

**结论**: 重构认证系统需 5 个 Phase，3 个可并行

**子任务**:
- auth-core: 核心逻辑 → 可并行 ✅
- token-mgr: Token 管理 → 可并行 ✅
- gateway: 网关集成 → 依赖 auth-core
- security: 安全审计 → 依赖全部
- docs: 文档更新 → 依赖全部

**技能匹配**: TDD(代码) + 并行(auth-core, token-mgr) + 审查(security)

**风险**:
1. 🛡️ JWT 密钥管理
2. ⚡ Token 刷新性能
3. 🏗️ 向后兼容

**Mermaid**: 依赖图已保存到 findings.md
**讨论**: 架构师/安全专家/性能工程师 → 综合方案见 findings.md
```

**压缩率**: ~73%

## References 加载时序

> 本节 2026-12-08 补入：SKILL.md 一直指向本节，但本文件里原先没有。下表按 SKILL.md 各章节对 references 的引用整理；SKILL.md 的引用变了，这张表要同步改。

| 读取时机 | 要读的 references |
|---|---|
| 触发时 | 只读 SKILL.md 本体，references 按需读取，不要一次性加载 |
| 执行流程开头（无交互通道或依赖缺失时） | `degraded-environment.md`（环境降级协议） |
| 前置处理（同一任务的后续迭代轮） | `context-management.md`（迭代轮轻量档位） |
| Stage 0 | `capability-registry.md`（含关键能力检测命令）、`dependencies.md` |
| Stage -1 | `distillation.md`（与 auto-skill 的关系） |
| Stage 0.5 | `goal-contract.md`（目标契约必须包含的字段与模板） |
| Stage 1 | `spec-template.md`（存在时，用于生成结构化 spec） |
| Stage 1.5 | `clarify-checklist.md`（含 Stage 1.5 需求探索） |
| Stage 2 | `capability-registry.md`（第 6 维能力规划）、`clarify-checklist.md`（2d 结构化消歧） |
| Stage 3 | `plan-quality.md`（含规划要点）、`context-management.md`、`constitution-checklist.md`（存在时）；`--plan-mode` 路径加 `plan-approval.md`；多仓任务加 `multi-repo-toolchain.md` |
| Stage 3.5 | `plan-review.md`（含执行步骤） |
| Stage 3.6 | `panel-review.md`（含执行步骤） |
| Stage 3.7 | `code-planning.md` |
| Stage 4 | `skill-routing.md`、`fallback-protocol.md`、`stage4-dispatch.md` |
| 已绑定任务在 Stage 4 领取、提交或交付，或 Stage 5 发现待查写入；Stage 0 恢复检查用 `run_store.py pending` 查到未决写入，或外部写入有回执却没有登记 | `run-recovery.md`（运行存储与断线恢复） |
| Stage 4 执行全程与收尾 | `iron-laws.md`（执行器 fail-fast 纪律） |
| 各 Stage 边界 | `context-management.md`（Context Guard 阈值表与 STATE.md 更新规则） |
| Stage 0.5 确认契约、开工、收尾与宿主判定 | `stage5-acceptance.md`、`stage5-host.md`、`task-lifecycle.md` |
| Stage 5.7 | `ralph-integration.md` |
| Stage 5.8 | `distillation.md` |
| 修改本技能或评审新增提案时 | `design-decisions.md`（已否决清单、待裁定项、跨代模型消融审计惯例） |
| 按需 | `workflow-script-patterns.md`（SKILL.md 只在依赖清单末尾列出，未绑定阶段） |

SKILL.md 当前未引用的文件（沿用原状，未处理）: `gsd-intel.md`、`gsd-map-codebase.md`、`gsd-parallel-work.md`、`gsd-project-init.md`、`todo-gsd-vs-multiagent.md`。

## Context Guard 阈值表（原 SKILL.md「上下文管理」正文）

> 2026-12-08 瘦身时从 SKILL.md 原文移入，内容未改。

| 检查点 | 阈值 | 动作 |
|--------|------|---------|
| Stage / Phase 边界（脚本实测） | > 70% | AskUserQuestion: 保存并继续 / 保存并交接（生成 HANDOFF.md 给下一个 agent）/ 跳过 |
| Stage 2 后 | > 65% | 压缩 ST 输出为摘要 |
| Stage 3.7 后 | > 70% | 压缩代码级计划为 agent_hint 摘要 |
| Stage 4 每个 Agent 后 | > 75% | 压缩中间结果 |
| 任意时刻 | > 85% | 警告用户，建议 `/compact` |

**机械化护栏（2026-09-14 加装，起因：本会话 85% 全程未触发的事故复盘）**: UserPromptSubmit hook（`<本技能目录>/scripts/context_guard_hook.py`，settings.json 已注册）在每次用户输入时自动运行检测并超阈值注入警告——上表「Stage/Phase 边界运行」仍保留作第二道（hook 会静默失败，不阻塞输入，去抖 5pp）。**窗口校准纪律（必修）**: 脚本输出 `needs_calibration=true`（窗口来自模型名推断）时，百分比为猜测值——真实窗口经 API 速率头只对 CC 运行时可见（状态栏 Context 行即据此渲染）。实测案例：GLM 端点 `[1m]` 推断 1M，真实 ≈490K，同一会话脚本报 41.7% 而状态栏 85%。凡 needs_calibration=true：以状态栏为准；差异 >15pp 时立即 `export FLOWKIT_CONTEXT_WINDOW=<tokens_used÷状态栏%>` 校准。
