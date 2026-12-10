# 任务领取与断线恢复

已按[宿主策略](stage5-host.md)绑定运行号、工作树和环境后，普通 flow 和 flow-deep 都从同一份 SQLite 记录领取任务、登记外部写入和交付结果。任务归属、版本和回执保存在 Git 公共元数据目录的 `flowkit/stage5.sqlite3`。读写这份库的进程共享判定。独立克隆各有自己的库，须由持有本次运行记录的宿主统一处理写入。

## 领取并执行

以下示例中，`ROOT` 是绑定的 Git 工作树，`SKILL_ROOT` 指向 flow-deep 技能目录，`RUN` 是绑定时的运行号，`PLAN` 是本次计划目录。`delivery` 是计划里的子任务，`worker-a` 是承担它的执行者。不同执行者使用各自的稳定身份。

```sh
store() {
  local command_name="$1"
  shift
  python3 -I -B "$SKILL_ROOT/scripts/run_store.py" "$command_name" --repo "$ROOT" --run-id "$RUN" "$@"
}
store claim --task delivery --worker worker-a --revision 0
store status --task delivery
```

只有领取结果中的 `claimed=true` 允许开始执行。首次成功的版本为 1。相同身份和工作树重复领取时返回 `claimed=false`。另一执行者竞争同一子任务会收到冲突，可用 `status` 查当前归属和版本。交付不同子任务时分别使用不同子任务号。

## 登记并发送本次上报单

从契约选择须核对回执的外部项，例中为 `C3`，其操作号为 `op-51`。`SERVICE` 是获准接收本单的服务地址。远端使用 HTTPS，本机回环地址也支持 HTTP。接收方须支持向该地址提交，并按操作号只读查单。请求文件是 JSON 对象，含与契约一致的 `"operationId":"op-51"` 和接收方约定的业务数据。将请求和交付结果文件放在计划目录可避免改变受检代码快照。

```sh
store submit --task delivery --worker worker-a --revision 1 --item C3 \
  --service "$SERVICE" --payload "$PLAN/request.json"
```

发送前，工具在一笔事务中保存操作号、运行号、契约版本、代码快照、环境、执行者、工作树、检查项、接收地址及请求摘要。该事务提交后，只有首次登记的调用才能发送一次 POST。同一运行中的这条必验项仍有未决写入时，即使改契约、换子任务或换操作号，也须先核回原单。其他独立检查项可继续执行。相同调用重放时返回已有记录和 `should_submit=false`。收到终局回执后保存其操作号、状态及可核对的出处。如在登记后、发出前退出，也按结果未知处理。

## 写后断线与两次恢复

新会话接手时先列出未决写入，不必先知道运行号和操作号。下面的命令只读本地记录，不产生外部请求；返回 0 表示没有未决写入，返回 1 时逐条按后面的步骤查单。同一仓库其他工作树的未决写入加 `--all` 才列出。

```sh
python3 -I -B "$SKILL_ROOT/scripts/run_store.py" pending --repo "$ROOT"
```

假设接收方已经收单，但本机在保存响应前断开。新会话回到原工作树，使用同一运行号和操作号。

```sh
store status --operation op-51
store recover --operation op-51
store recover --operation op-51
```

| 调用 | 读什么 | 产生的外部请求 |
|---|---|---|
| 第一次恢复，本机仅有写入意图 | 从意图读取原接收服务和本次操作号；查到本单终局则保存回执 | 一次 GET 到原地址下的 `/op-51` |
| 第二次恢复，本机已有终局回执 | 直接返回本地回执，`source=stored` | 零 |
| 任一次查询只返回上一单、超时或结果仍未知 | 保留本单未决状态，记录最近错误；下次继续查同一单 | 每次恢复至多一次 GET |

回执须给出匹配的 `operationId`、终局 `status`（`pass` 或 `fail`）及非空 `reference`。回执若附环境或接收服务，还须与原意图一致。HTTP 404、网络中断和缺少回执都不能推出服务明确未收单。服务给出明确失败后，若业务需要重新办理，由操作方核实失败原因和新的业务授权；恢复命令始终只查原单。

从旧版升级的运行若仍有未决写入，先用原契约的只读查单命令核对。旧验收记录已观察到本单终局、或原记录校验失败时，提交入口会指出原因；在旧单结清前沿用原单号。

宿主发现本应触发的回调缺失或超时时，可显式记下原因，再执行上述恢复命令。最近错误可用 `status --operation` 查看。显式查回执也适用于没有回调的宿主。

```sh
store hook-error --operation op-51 --reason timeout
# 回调缺失时将 timeout 换成 missing
store recover --operation op-51
```

## 有回执但没有登记

写入没有经过 `submit`（例如执行者直接用 curl 提交）时，运行存储里没有这次写入。契约命令查到了本单回执也不算通过：复验把该项记为未验并注明「有回执但没有登记」，宿主判定不会是 DONE。

此时不要重发。接收方已有本单，再发一次就是重复上报；验收记录里已有本单回执时，`submit` 同样拒绝。确认接收方确有本单之后，用与 `submit` 相同的参数运行 `adopt` 补登记。它保存同样的意图并留下补记标记，然后只发一次 GET 查本单，不发 POST。任务尚未绑定时先按[宿主策略](stage5-host.md)绑定并领取。

```sh
store adopt --task delivery --worker worker-a --revision "$REVISION" --item C3 \
  --service "$SERVICE" --payload "$PLAN/request.json"
```

查询失败时本单保持未决，之后用 `recover` 继续查同一单。补登记的回执在复验表里显示为「事后补登记的本单回执」。意图里的代码快照登记后不能再改：补登记之后又改了受检代码，回执就对不上当前快照，须由业务另行决定。

## 交付子任务并验收

取得终局回执后读子任务的最新版本。例中若依次完成首次领取、一次写入意图和一份终局回执，版本应为 3。将 `REVISION` 设为实际读到的值。`--result` 指向子任务的 JSON 产物说明，投递同一结果时沿用原事件号和原内容。

```sh
store status --task delivery
store finish --task delivery --worker worker-a --revision "$REVISION" \
  --event delivery-result-1 --result "$PLAN/result.json"
python3 -I -B "$SKILL_ROOT/scripts/verify_stage5.py" run "$PLAN" \
  --repo "$ROOT" --env "$TARGET_ENV" --run-id "$RUN"
python3 -I -B "$SKILL_ROOT/scripts/stage5_gate.py" inspect --repo "$ROOT" --run-id "$RUN"
```

首次交付返回 `applied=true` 并推进一次版本。相同事件和内容重复投递返回 `applied=false`。旧版本、其他执行者、其他工作树或不同内容发生冲突时先重读，已有结果受保护。有未决写入时须先恢复。业务能否完成由 Stage 5 逐项复验和宿主判定；例中一次 `finish` 只记录一个子任务的交付。

运行存储命令返回 0 表示本次调用已完成。对于 `submit`、`adopt` 或 `recover`，须再读 `receipt.status` 区分业务成功和明确失败。返回 1 表示结果仍未决，可显式查单；`pending` 返回 1 表示列出了未决写入。返回 3 表示归属、版本或内容冲突，先读取当前记录。返回 2 表示命令参数、绑定或配置等错误，按输出原因处理。
