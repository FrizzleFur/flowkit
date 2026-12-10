# 开工、收尾和交接

普通 flow 和 flow-deep 共用这些命令。选任务范围、分工、必验项和检查命令时仍依赖用户与执行助手。任务获得确认后，由程序检查契约、绑定运行、登记基线和输出交接状态。

## 在执行或派发前开工

受控任务应有必验项表。普通 flow 的外部写入任务也要先按 [Goal Contract](goal-contract.md) 准备最小契约，在确认点向用户展示检查及本次操作号。`PLAN` 指该计划目录，`SKILL_ROOT` 指本次加载的 flow-deep 技能目录，`TARGET_ENV` 是实际受检环境。

```sh
TASK="$SKILL_ROOT/scripts/flow_task.py"
python3 -I -B "$TASK" prepare "$PLAN" --repo . --env "$TARGET_ENV"
```

只有返回 `ready=true` 才开始领取、执行或分派。首次开工生成并返回稳定 `run_id`。再次开工沿用已有绑定和基线。任务的环境、续跑入口和预算从绑定读取。人工签认任务可在首次开工用 `--allowed-signers` 登记公钥。脚本生成 `STATE.md` 的标准字段；笔记、调查结论和人工说明可继续编辑。

已完成或等待的运行会返回原判定，`ready=false`。外部结果未知时按原操作号只读查单，再继续后续验收。[领取、提交和恢复](run-recovery.md)

领取、登记发送和交付仍走运行存储。执行者依照实际依赖选择串行或并行，使用开工返回的运行号。业务写入使用 `submit`，交付用同一结果事件号运行 `finish`。运行存储保存执行者、版本与交付进度。分派、交付或交接途中用 `flow_task.py checkpoint "$PLAN" --repo .` 把当前进度写回交接。它只读取现有证据，不执行检查、查单或准入。退出码 0 表示交接已更新，业务状态看输出。兼容旧、不要求程序验收的任务，沿用原流程。

## 使用同一入口收尾

```sh
python3 -I -B "$TASK" finalize "$PLAN" --repo .
```

返回结构化业务结论和 `should_dispatch`，写回标准交接字段。退出码 0 表示 DONE，1 表示已有结果但尚未业务完成，2 表示命令或配置错误。显式入口和 CI 只有在 `should_dispatch=true` 时才发起一轮修复。已绑定 Stop 时，收尾只核对结果，宿主回调负责发出修复许可。旧 Ralph 与绑定宿主是两条互斥路径。

收尾在当前快照、契约、环境和运行记录一致时沿用当前检查。同一检查重复收尾不会重复获得准入。完成实际修复或拿到新证据后，若工作区指纹未变，使用 `finalize --refresh` 重新取证。复验后再取得针对该检查的人工签认时，直接重新运行 `finalize` 复用该检查。明确等人工或本单回执时使用 `--waiting-for C编号`，按原业务登记。明确撤销等待时使用 `--clear-waiting`。

`STATE.md` 里的程序生成区由脚本更新，包括运行号、阶段、进度、等待对象和检查编号。手写的交接说明放在区块外。业务状态、动作和原因显示在独立行，供人核对。完整证据在 `acceptance.json` 和原始证据日志里。[宿主闸门和验收人签认](stage5-host.md)

## 需要 Stop 时从启动入口进入 Claude Code

在受检项目执行下列命令。启动器为本次会话生成 UUID、临时 Stop 设置并打开技能。契约确认后，`prepare` 只在这台宿主的同一工作树中自动选择 Stop。

```sh
python3 -I -B "$SKILL_ROOT/scripts/claude_flow.py" --repo . --skill flow-deep "处理本次任务"
```

普通 flow 用 `--skill flow`。已有的 Stop 会话用 `--resume UUID` 恢复并重建该会话的临时配置。新会话可选 `--no-stop`，正常从 Codex 打开时使用显式入口，托管 CI 可在开工时指定 `--owner ci`。已绑定运行保持原会话和入口。可用闸门的 `inspect` 查是否观察到真实回调。[Stop 的职责与底层命令](stage5-host.md)
