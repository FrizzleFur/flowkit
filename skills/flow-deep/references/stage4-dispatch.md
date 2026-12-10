# Stage 4 分发细则

> 原 SKILL.md Stage 4 的细则段落，2026-12-08 瘦身时从 SKILL.md 原文移入，内容未改。Stage 4 开始时与 `skill-routing.md`、`fallback-protocol.md` 一起读；各段标题沿用原文。2026-12-10 并线时，并发上限随 flowkit 主本改为 3（用户裁定）。

#### Agent 分发方式（补充规则）

> 完整规则（含 CRITICAL 检查清单、工具调用模板、Delegate 模式）见 `<技能根目录>/flow/references/agent-dispatch.md`

核心约束: Agent(name) 唯一命名 + 同消息并发 ≤ 3 + Delegate 协调不变 | IN_TMUX 且 pane 正常 → 自动分屏可视化 + 即时清理 pane；NO_TMUX 或 pane 故障 → 静默降级无分屏并发

开工时先按 [共享任务入口](task-lifecycle.md) 运行 `flow_task.py prepare`，完成契约检查、绑定和基线。施工与派发须看到 `ready=true`，串行、multi-agent 与 Workflow 均使用同一领取协议。为每个可独立执行的子任务分配稳定编号，进入执行前调用 `claim`，只有本次领取成功才开工。有外部写入时让 `submit` 持久化意图并发送，不要绕过它直接发送：没有登记的写入在复验时不算通过。交付时用同一结果事件号运行 `finish`。[领取、提交和重放的命令](run-recovery.md)

#### 分发前置自检：权限模式与写入作用域（执行型 agent 必做）

> 说明（2026-12-09 修订）: 此处原有指向 flow 技能 agent-dispatch.md 中「权限与作用域」一节的指针，但该节在仓库中不存在（`tests/test_surface.py` 检出），已移除悬空指针、未补写内容。现有机制说明以下方「分发前置自检」两项为准；派发方式与工具调用模板仍见 `agent-dispatch.md`。

派发会写文件的 agent 前完成两项自检，避免 subagent 启动后卡在权限确认上无人察觉（后台 subagent 的授权等待没有面板提示，比弹给主会话的问题更难发现）：

1. **写入作用域扫描**: 从 agent_hint / task_plan 提取目标路径清单，识别工作目录与 `permissions.additionalDirectories` 之外的路径（典型：新建项目同级文件夹、/tmp、~ 下其他目录）——存在则先按前置处理协议征询用户（`/add-dir` 扩域 / 绝对路径 allow 规则 / 修改规划），未处理不派发
2. **权限模式确认**: 会话处于手动批准模式（Plan 审批时选了 manually approve）时，向用户说明后果——subagent 每次写盘都会弹提示且批准不落盘；建议 Shift+Tab 切回 acceptEdits 再分发

#### 多阶段续接（Phase 间复用分屏）

Phase 间不应销毁 team，应复用空闲 Agent。检测 TaskList + tmux list-panes，然后: 空闲 Agent 够 → SendMessage 复用 | 不够 → 同 team 补充 | 过多 → 多余 shutdown | 孤儿面板 → kill-pane

#### Phase 间产出确认 (Spot-check)

每个 Phase 的 Agent 完成后，进入下一个 Phase 前做快速确认:
1. Agent 报告的创建/修改文件是否存在
2. `git log --oneline -3` 确认有新提交
3. 如有测试，确认测试通过

使用共享任务入口时，确认后运行 `flow_task.py checkpoint` 写回交接；旧流程按原规范更新 STATE.md。确认失败 → 标记为需修复，询问用户。

#### Agent 与 Pane 自动清理（Phase 间与全局清理）

- Phase 间孤儿清理: 检测残留 pane 并 kill
- 全局清理: 全部 Phase 完成 → TaskStop 全部（本体）→ 倒序 kill pane（TeamDelete 已废弃，无需调用）

#### Delegate 模式（主 Agent 协调协议）

主 Agent 是 Coordinator，不是 Implementor。专注于任务分配、进度追踪、异常处理、结果汇总。详见 `/multi-agent` SKILL.md。
