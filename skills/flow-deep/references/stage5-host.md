# Stage 5 宿主策略

Flow 与 Flow Deep 对有已确认必验项表的任务使用同一程序。Stage 5 先运行验收器保存证据，再由宿主读取业务状态和下一步。每个任务只有一个入口能批准修复。兼容已有任务时，无必验项表或明确选择只作影子对照的任务沿用原规则。普通 flow 的 `--no-verify` 跳过验收，不能据此宣称业务已经完成。

普通任务使用 [开工、收尾和 Claude Code 启动入口](task-lifecycle.md)。以下是已有手工接入、签认和宿主故障排查用的底层命令。

## 选择宿主与绑定任务

取 STATE.md 中本次任务的稳定运行号。首次接入时若仅有旧影子记录，可沿用 acceptance.json 中本次任务的 run_id；新任务没有运行号时由宿主生成一次并写入 STATE.md。将此值统一传给基线、人工确认、复验和宿主闸门。标准 flow 使用同级 flow-deep 技能的脚本。以下命令在受检 Git 工作树执行，SKILL_ROOT 指向本次加载的 flow-deep 目录，PLAN、RUN 和 TARGET_ENV 分别是本计划目录、任务号与受检环境。

```sh
GATE="$SKILL_ROOT/scripts/stage5_gate.py"
VERIFY="$SKILL_ROOT/scripts/verify_stage5.py"
python3 -I -B "$GATE" probe --repo .
python3 -I -B "$GATE" bind "$PLAN" --run-id "$RUN" --env "$TARGET_ENV" --owner explicit --max-attempts 3
python3 -I -B "$VERIFY" check "$PLAN/spec.md"
python3 -I -B "$VERIFY" baseline "$PLAN" --repo . --env "$TARGET_ENV" --run-id "$RUN"
```

绑定由宿主操作方在确认契约时执行一次。有能力直接运行命令的宿主默认选 `explicit`。由 CI 控制作业时选 `ci`。只有本次会话能注册 Stop 时才选 `stop`，同时传该会话的 `--session-id`。`probe --session-id "$SESSION"` 显示命令实际在哪台主机运行、工作树、CI 环境标记，以及该会话是否已经收到 Stop。首次绑定前结合宿主启动配置选择入口。在 Mac 打开仓库或装有 Claude CLI 都不足以证明云端注册了回调。`inspect` 会显示真实工作树、受检环境、绑定入口，以及是否已收到匹配会话的 Stop。

已有绑定时使用原任务号、环境和入口；重复绑定相同配置会复用，另一入口尝试改绑会报错。显式要求旧 Ralph 的普通 flow 仍由 Ralph 续跑；旧 deep 仍按其插件和内层耗尽条件启用 Ralph。两者在进入宿主模式前选择其一。已绑定的任务不再启动 Ralph 或独立的 5.5 循环，活动的 Ralph 会话也会阻止闸门批准第二次续跑。

## 复验与准入

```sh
python3 -I -B "$VERIFY" run "$PLAN" --repo . --env "$TARGET_ENV" --run-id "$RUN"
python3 -I -B "$GATE" inspect --run-id "$RUN"
python3 -I -B "$GATE" apply --entry explicit --run-id "$RUN"
```

验收器返回 1 表示已产出部分完成或受阻的检查记录，仍要读取宿主判定。CI 消费者用 `--entry ci`。自动作业应分别处理验收器返回 0、1 和命令错误；宿主命令成功时从 stdout 的 JSON 取 `status`、`action`、`reason`。只有 `should_dispatch=true` 才执行一次修复，每次修复后生成新的复验记录。重复请求可看到之前的 `continue`，此时顶层 `should_dispatch=false`。inspect 中的 last_owner_result 是历史回执。单独检查结果不会消耗预算。

每次任务的绑定、取消标记、签认和已准入的检查编号保存在 Git 公共元数据目录的 `flowkit/stage5.sqlite3`。同一 Git 控制目录下的宿主进程通过 SQLite 事务领取一次准入。工作树和任务运行号也参与核对。相互独立的云端克隆没有共享该文件，部署时把一次任务交给一个控制宿主，其他宿主只传回证据。宿主取得准入后意外退出时，本期不会重发该准入。

明确取消时调用 `cancel --run-id "$RUN"`，随后同任务的复验也不能启动续跑。任务交接结束并需要释放会话时调用 `close --run-id "$RUN"`；历史准入和预算记录保留。新任务使用新运行号。

## 已登记的外部写入

闸门发现本次运行有未决操作时，要求核对外部状态，暂停准入修复。宿主在原工作树运行 `recover`；回执保存后重新运行 Stage 5，再由既有入口读取判定。回调缺失或超时也可显式查单。此命令只恢复业务证据，修复轮仍由绑定时选定的入口批准。契约命令查到了本单回执、运行存储里却没有这次写入时，复验不采信该回执，判定不会是 DONE；补登记后重新运行 Stage 5。[恢复命令与退出码](run-recovery.md)

## Claude Code 的 Stop 回调

先选定要启动的 Claude 会话 UUID，把它既传给 bind，也传给 Claude。以下命令用于一个新任务；设置文件放在计划目录以免影响受检快照。已有项目设置可合并此 Stop 条目，保留其他事件。

```sh
python3 -I -B "$GATE" bind "$PLAN" --run-id "$RUN" --env "$TARGET_ENV" --owner stop --session-id "$SESSION"
python3 -I -B "$GATE" settings --repo . > "$PLAN/flow-stop-settings.json"
claude --settings "$PLAN/flow-stop-settings.json" --session-id "$SESSION"
```

Stop 从 stdin 读取事件，匹配真实工作树和会话，读取已保存的最新复验。仅在准入时向 Claude 输出 `decision=block` 及失败项和证据位置。完成、等待、预算耗尽、重复通知、无绑定及其他会话都不会再发起修复。查看 `inspect` 可区分“允许会话结束”和“业务完成”。没有 Stop 的宿主直接使用显式入口，同一业务判定照常可查。每轮在尝试停止前先完成取证，回调只读验收资料，不执行契约命令。

## 人工验收的授权

助手可以代记原话。宿主只承认契约指定验收人对本次检查的批准。含人工必验项时，操作方在 bind 时通过 `--allowed-signers FILE` 提供受信 OpenSSH 公钥清单（每行是验收人标识与公钥）；宿主在绑定时固定该清单。私钥由验收人独立持有，任务模型只接触公钥、待签内容及返回的签名。此功能调用系统的 `ssh-keygen -Y`。纯命令和回执任务只需 Python 标准库及已有 Git。

```sh
python3 -I -B "$GATE" challenge --run-id "$RUN" --item C2 > "$PLAN/approval.json"
# 指定验收人在自己的环境核对内容后签署，将 approval.json.sig 返回给宿主
ssh-keygen -Y sign -f "$REVIEWER_KEY" -n flowkit-stage5 "$PLAN/approval.json"
python3 -I -B "$GATE" approve --run-id "$RUN" --item C2 --signature "$PLAN/approval.json.sig"
```

核对内容包含任务、契约版本、快照、环境、检查编号、条件和验收人。错人签名、旧检查签名均不能过关。缺公钥、签名或可用验证工具时，证据不足以判定完成；明确等人时用验收器的 `--waiting-for C2`。一旦另起复验产生新的检查编号，需要重新签认。本模式信任设置绑定的宿主操作方及其本地 Git 元数据写权限。
