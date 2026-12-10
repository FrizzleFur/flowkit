# Stage 5: 完成验证

> 由 flow/flow-deep 共享。验证所有 Phase 的完成状态。

## 调用

`superpowers:verification-before-completion`（通过 Skill tool 加载完整技能）

## 有必验项表时的宿主策略

普通 flow 和 flow-deep 共用同一个验收器与宿主闸门。对已程序开工的任务，按 [共享任务入口](../../flow-deep/references/task-lifecycle.md) 调用 `flow_task.py finalize` 取证、判定并写入标准交接字段。可修复时，只有收到本轮准入的入口才能发起一次修复。人工检查按契约指定的身份签认。旧任务采用文末已有的阶段与 Ralph 规则；普通 flow 显式选择 Ralph 时只启用该入口。

已登记的外部写入仍在等回执时，从同级 flow-deep 的运行存储按本次操作号恢复。接手中断的任务时先用其中的 `run_store.py pending` 列出未决写入，有则只查单、不重发。保存终局回执后重新运行验收，再读取宿主判定。外部写入没有登记时，即使查到了本单回执，验收也不判完成，须先补登记。[本单查单与复验](../../flow-deep/references/run-recovery.md)

## 行为

1. 使用 Skill tool 加载 `superpowers:verification-before-completion`，严格遵循其完整规范
2. 检查所有 Phase 的完成状态（task_plan.md）—— 附运行输出作为证据
3. 运行测试套件确认全部通过（如有）—— 必须看到实际输出，不可使用 "should pass"
4. 检查是否有 lint 错误（如有）—— 必须看到实际输出
5. 确认代码审查问题已全部解决（如 `--review` 启用时）
6. 向用户展示验证报告（每个验证项必须附带实际命令输出）

## 铁律

> **IL-2: Verification Iron Law** — 完整定义和 Rationalization Table 见 `<技能根目录>/flow-deep/references/iron-laws.md`
>
> **IRON LAW**: No completion claims without fresh verification evidence.
> 禁止使用 "should work"、"probably"、"seems to" 等表述。
>
> **Rationalization Guard**: 如果内部推理出现 "代码看起来应该能工作"、"大概通过了"、"上一轮已经验证过" 等话术 → 立即停止，运行实际验证命令获取输出证据。
>
> **Never weaken assertions to go green（2026-08-30 补，AIBC e2e-setup 原则）**: 验证不通过时禁止通过放松成功标准、删除/跳过验证项、降低断言来"制造通过"。放松只在**契约本身确实变了**时才合法，且必须从证据确认（diff/输出），不能凭感觉。失败先分诊：真失败（修复实现）/ 过期标准（更新契约并记录）/ 环境问题（修环境）。
>
> **诚实交付（Honest delivery）**: DONE 只给「Success Criteria 逐条有新鲜证据」的状态；未完成、未验证或待人确认的项按 Needs Review / Not Done 如实列出，不计入完成。文件或 PR 存在不等于就绪；草稿必须标 unfinished；UI 变更没有真实的前后截图不算就绪。

## 测试 diff 防削弱机检（2026-12-09 补）

> 依据 Anthropic《Migrating our Messages API to Rust》(2026-11-25) 教训：测试全绿不能排除「测试被悄悄改松」。

本轮涉及测试文件改动时，宣布完成前运行：
```bash
python3 <技能根目录>/flow-deep/scripts/check_test_diff.py --repo . --base <基准ref>
```
- 退出码 `1` 表示检出删减断言、新增 `skip`/`xfail`/`.only`、删除测试用例、注释断言、宽泛化替换、改期望值或换成无关断言，**禁止直接声明 DONE**，必须逐条核实：属回归篡改则立即恢复；属契约合法变更则写明契约依据后再放行。
- 机检是信号探测器，不是语义分析：改名/品牌更新类任务会命中大量「改期望值」，用 `--json` 按 `kind` 分流后整体核实；fixture、conftest、关键字实参（如 `delta=`）不在覆盖范围，未命中不等于测试没被改松。

## 独立 Skeptical Evaluator（高风险交付可选）

> 依据 Anthropic《Harness design for long-running application development》(2026-03-24)：生成器自评天然偏向宽容，把「做活」与「当裁判」分在不同上下文里是最承重的质量防线。

适用场景：核心重构、UI 交互变更、对外接口兼容、或任务复杂度贴近模型能力边界。
- 派发一个**全新上下文的只读 Evaluator 子代理**：只传入 `spec.md`（Goal Contract）、产物路径与验证命令，**不传入实现过程的对话历史**。
- 指示 Evaluator 按「怀疑论者」视角实际运行命令/点击交互页面并检查边界条件，逐条输出 `Pass / Fail / Needs Review` 与具体失败定位；发现任一硬阈值未过即打回主 Agent 修复。

## 面向 Agent 的测试输出规范

> 依据 Anthropic《Building a C compiler with a team of parallel Claudes》(2026-02-05)：测试日志是给 Agent 读的，不要污染上下文，也不要让模型在时间盲区里空跑。

- **摘要入终端、详单落盘**：测试输出超过 ~50 行时重定向到 `.plan/logs/<name>.log`，终端只打印通过/失败计数与单行 `ERROR <文件>:<用例> <原因>` 便于 grep。
- **快慢分层**：大型套件调试期先跑快速抽样或目标用例（`--fast` / 单文件），收尾验证前再跑全量。

## 跳过条件

- flow: `--no-verify`
- flow-deep: 不可跳过

## STATE.md 写入（flow-deep 专属）

验证完成后:
- 设置 `current_stage: 5`，记录验证结果 (PASS/FAIL 各项)
- 记录未完成项到 `blockers`
- 若全部通过: 设置 `status: completed`，清空 `next_action`
- 若有失败: 设置 `next_action` 为 "Stage 5.5 迭代修复 [具体失败项]"
