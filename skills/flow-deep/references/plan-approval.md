# 规划审批说明（Stage 3）

> 原 SKILL.md Stage 3 的两段说明，2026-12-08 瘦身时从 SKILL.md 原文移入，内容未改。默认路径不进 Plan Mode；仅 `--plan-mode` 路径需要读本文件。

## 为什么默认不进 Plan Mode

> **默认不进 Plan Mode（2026-09-09 反转默认，用户裁定）**: 规划纪律不变——本 Stage 仍只做探索与设计，不改任何代码；审批由「plan 落盘 + 质量自检 + 用户确认点 + Stage 3.5/3.6 审查」多道关承担。反转依据（2026-09-09 官方文档核实）：`ExitPlanMode` 审批弹窗属 permission prompt（"Permission required: Yes"，"never auto-resolve on idle"），无任何配置/环境变量/flags 可抑制；且 bypass 会话中 Plan Mode 只读封锁本就不强制（"doesn't enforce plan mode's blocks"）——保留 Plan Mode 只剩弹窗打断，无沙箱收益。符合设计宪法第 3/4 条（可跳过性/控制权）：审批点留在 skill 内，批准权始终在用户。

## --plan-mode 路径（显式进入 Plan Mode）

**行为（--plan-mode 路径，显式进入 Plan Mode）**:

**[Plan Mode 内部]** — 调用 `EnterPlanMode` 进入只读沙箱:
1. 探索代码库 + 设计实现方案（内容同默认路径第 1-2 步，但 plan 先写入系统指定的 plan 文件，批准后再落盘 `--plan-dir`；注意 Plan Mode 内无法调用 Skill tool）
2. 调用 `ExitPlanMode` 提交 plan 供用户审批

> **审批弹窗说明（harness 原生行为，仅 --plan-mode 路径出现）**: `ExitPlanMode` 官方定性为 permission prompt，无任何配置/环境变量/flags 可抑制；`permissions.defaultMode` 与 bypass 启动只改变弹窗选项文案，不消除弹窗。选 manually approve（default 模式）后，subagent 与主会话一样每次写文件都弹提示，且文件编辑类的批准**不落盘**（「don't ask again」仅会话内有效），编排任务会反复卡在授权上——推荐选 auto-accept edits。subagent 完整继承主会话权限模式与 allow/deny 规则，acceptEdits 下写工作目录及 additionalDirectories 内文件（含新建文件）免提示；例外是作用域外路径与 `.claude/`、`.git/` 等保护路径（任何模式都弹）。派发前的作用域判定与自检见 `references/stage4-dispatch.md` 的「分发前置自检」。

3. 用户批准后，将 plan 形式化落盘 `--plan-dir`（同默认路径第 2 步），再走质量自检 → Stage 3.5
