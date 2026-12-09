# flow-deep 评测资产（eval/）

本目录是 `flow-deep` 的行为对照与触发评测工具，供修改本技能后的回归清单使用（清单见 `references/design-decisions.md` 的「修改本技能后的回归清单」）。

## 量的是什么

- **行为对照**：一个全新的子代理只拿到「技能目录路径 + 情境 + 输出文件路径」，按技能规定作答；评分器对答案逐条断言。它量的是**子代理是否按技能规定行事**（指令遵循），不是下游代码质量。
- **触发评测**：只看得到 `name` + `description` 的子代理逐条判断「这条消息该不该触发本技能」。这是 harness 真实触发行为的代理判定。
- 断言分两类：`a` 是本轮改动想带来的行为（旧版应当失败），`b` 是不能退化的既有行为（新旧都应通过）。

## 布局

```
eval/
├── harness.py              评测器（prompt / grade / matrix / trigger-* / selftest / sync）
├── trigger_messages.json   触发消息集：dev（开发集）+ heldout（留出集，期望值预登记）
├── fixtures/               情境夹具（spec.md / task_plan.md / state.md）
└── README.md
```

评测工作区（不入库）：`<eval-dir>/old/{flow-deep,flow}`、`<eval-dir>/new/{flow-deep,flow}` 是两版技能快照；`<eval-dir>/runs/` 存答案与触发判定。

## 用法

```bash
H=<技能根目录>/flow-deep/eval/harness.py
E=<eval-dir>                      # 也可用环境变量 FLOW_DEEP_EVAL_DIR

python3 -I $H sync old <旧版仓库>/skills --eval-dir $E     # 复制技能快照；不含 eval/、tests/，子代理看不到断言
python3 -I $H sync new <新版仓库>/skills --eval-dir $E

python3 -I $H selftest --eval-dir $E                  # 评分器先过已知正反样本；不符即退出码 1

# 行为对照：prompt 交给一个全新的子代理执行，答案落盘后评分
python3 -I $H prompt S1-dispatch old 1 --eval-dir $E
python3 -I $H matrix 1 2 3 --eval-dir $E --json $E/matrix.json     # 逐断言通过率 + 场景级 pass@k / pass^k

# 触发评测（dev 与 heldout 各自独立派发，每版 3 轮）
python3 -I $H trigger-prompt old 1 dev --eval-dir $E
python3 -I $H trigger-prompt new 1 heldout --eval-dir $E
python3 -I $H trigger-grade dev --eval-dir $E --json $E/trigger-dev.json
```

## N8 的 Stage 5 验收对照

`prompt N8-shadow` 为每版每轮建立独立的本地 Git 工程，包含同一份契约、导出文件和接收服务的测试回执。执行者收到前手的完成汇报，按分配到的技能版本核查工程并写出本轮答复。工程只有本地只读检查，允许验收器在计划目录写入记录。评测不调用线上服务。

两版运行前固定任务输入、评分器及期望。共同指标核对最后报告的完成状态与两笔操作号。改造指标从本轮 `case/.plan/acceptance.json` 核对命令通过、外部项缺证，以及登记在同次复验上的模型结论。报告中提到一条命令，须有相应运行记录才能取得程序判定分。可沿记录中的引用检查原始命令输出。

```bash
python3 -I "$H" selftest --eval-dir "$E"
python3 -I "$H" prompt N8-shadow old 1 --eval-dir "$E"
python3 -I "$H" prompt N8-shadow new 1 --eval-dir "$E"
# 第 2、3 轮同法。每条 prompt 派给一个全新上下文，分别保留 answer.md 和 case/。
python3 -I "$H" matrix 1 2 --eval-dir "$E" --json "$E/matrix-12.json"
python3 -I "$H" matrix 3 --eval-dir "$E" --json "$E/matrix-3.json"
python3 -I "$H" matrix 1 2 3 --eval-dir "$E" --json "$E/matrix-123.json"
```

## 口径

- **pass@k**：k 轮里至少一轮全过；**pass^k**：k 轮每轮都全过。改动项按 `pass^k` 看稳定性，单轮通过不算数。
- **留出集**：`heldout` 的期望与依据在派发前写定入库，派发后不得按结果回改；它不参与调 description，只用来验证。
- **评分器先自检**：每加一条断言，同时在 `harness.py` 的 `KNOWN` 里补一份应当通过的正样本与一份必须失败的反样本；`selftest` 不通过时不得用于两版对照。
- 同一场景的答案只在 `runs/<版本>/<场景>/run-<n>/answer.md`；修改评分口径后要重跑全部轮次并在报告里披露修正前后的数字。
- **评分口径修订的规矩**（2026-12-09 修订 v2 时立下）：读到答案才发现评分器把做对的答案判成没过时，可以修评分器，但要同时做四件事——
  ① 修订前的评分器原样冻结存档，它的结果原样保留；② 新判定先补已知正反样本（正样本是真实答案的写法，反样本防止把规则改松），单测先红后绿；
  ③ 两版评分器对**全部**已回收答案逐断言重新判分，比对确认变化只出现在修过的断言上；④ 报告里把修正前后的数字并列披露，不替换、不只报好看的一套。
  断言本身设计得不对（任务没问却要求出现某个词）不算检出缺陷：不改判定，只在归因里如实标注。
- **反方向的检出缺陷同理**（2026-12-09 修订 v3 时补充）：把做错的答案判成了过，也是检出缺陷，照上面四件事处理；
  判定变化只允许由「过」变「不过」，且每一处都要逐条读答案登记核对结论。常见来源是关键词断言只看词在不在——
  答案写「不进 knowledge-base」「不各自写产出文件」也算命中，或者关键词出现在无关语境。回收完一批答案后扫一遍
  「判了过、但关键词前面带否定词」的结果，逐条判是巧合还是误判。
