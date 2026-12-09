# Goal Contract

Use this reference before prompt optimization, planning, execution, or verification.

## Purpose

Goal Contract prevents the agent from doing a lot of correct-looking work that misses the user's actual outcome.

## Minimal Template

```markdown
# Goal Contract

## Objective
[One sentence: what final outcome should be true?]

## Success Criteria
- SC1 [可复现的命令检查]
- SC2 [需指定人员确认的结果]
- SC3 [需核对的外部业务状态]

## Constraints
- [Files, behavior, compatibility, safety, or process limits]

## Non-goals
- [Adjacent work that should not be done]

## Verification Plan
| 编号 | 成功标准 | 类型 | 必验 | 检查内容 | 验收人 |
|---|---|---|---|---|---|
| C1 | SC1 | command | 是 | `python3 -m unittest discover -s tests` | - |
| C2 | SC2 | human | 是 | [写明要确认的内容] | [验收人] |
| C3 | SC3 | external | 是 | `[本项目已有的只读查单命令]` 操作号：[本单操作号] | - |

## Critical Errors（高风险任务建议写）
- [绝不可犯、一票否决的错误；scripts/mandate.py 会把本段随每次外派下发]

## Execution Strategy
Serial / multi-agent / Workflow, with one sentence explaining why.
```

## 验收口径锁定（2026-12-09 补）

> 依据 Anthropic《How Anthropic's engineers turn ideas into AI agents》(2026-12-07)：验收标准在开工前书面约定；探索期可以修正，但进入交付验证前要锁定——"a bar that keeps moving is a common reason a go-live is delayed"。

- 确认点把必验项表展示给用户，核实哪种结果代表业务完成。按实际任务删去不适用的示例行和成功标准，替换命令、验收人及操作号。每条成功标准至少保留一个必验项。修订契约后重新确认，并按 references/stage5-acceptance.md 取证。
- 确认后、首次执行任务前运行 `check` 和 `baseline`。串行执行与外派使用同一基线。用本就通过的命令守住已有行为时，注明还要用哪项证据证明本次交付。
- **Critical Errors（一票否决项）**：高风险任务在 Goal Contract 里单列「绝不可犯 / 必须拦住」的短清单；`scripts/mandate.py` 会把该段作为「一票否决项」写进 Mandate 块，外派 agent 违反任一条直接回报 `BLOCKED`，不得以「任务已完成」抵消。
- **口径变更留痕**：进入 Stage 4 之后若修改 Success Criteria、评分口径或验证命令，必须在 STATE.md 记录「改了什么、为什么、依据的证据」，并在 Goal Verification 表附修改前后对比；禁止为了让结果变绿而静默挪动验收标准。

## Clarifying Ambiguous Goals

When the objective contains words like "better", "optimize", "clean up", "improve", "全面", "更好用", ask before planning.

Useful questions:
1. Which dimension matters most: user experience, performance, maintainability, reliability, security, SEO, deployment, or content quality?
2. What would convince you this is done: passing tests, faster build time, fewer errors, visual change, checklist report, or deployed result?
3. What should not change: public behavior, file structure, theme, deployment pipeline, tests, or article content?
4. Is this exploration only, implementation included, or implementation plus verification?

Prefer 2-4 concrete options with a recommended default. Avoid asking broad questions like "any other requirements?".

## Default Constraints for Test-Fix Tasks

For tasks like "fix tests", "make npm test pass", or "repair failing CI", include these constraints unless the user explicitly says otherwise:

- Do not skip, delete, or weaken failing tests to manufacture a pass.
- Do not hide failures by suppressing errors or lowering assertions.
- Identify the root cause before changing implementation.
- Keep the smallest change that makes the existing expected behavior pass.
- Verification must include the failing command and relevant targeted checks.

Suggested Success Criteria:
- The originally failing command passes.
- No tests were skipped, deleted, or weakened.
- The root cause is summarized.
- Relevant regression coverage exists or the original failing test is preserved.

## Execution Strategy Hints

| Situation | Strategy |
|---|---|
| Single file, low risk, reversible | Serial |
| Multiple independent implementation tasks | multi-agent |
| Multi-dimensional review or deterministic fan-out | Workflow |
| Shared-file parallel edits | Serial or Workflow with worktree isolation |

## Completion Contract

Stage 5 must convert Success Criteria into a Goal Verification table. If any criterion lacks evidence, the status is not DONE.

## 目标契约必须包含（原 SKILL.md Stage 0.5 正文）

> 2026-12-08 瘦身时从 SKILL.md 原文移入，内容未改。

**目标契约必须包含**:
- Objective：最终要达成什么
- Success Criteria：可观察、可验证的成功标准
- Constraints：约束、风险、不可触碰范围、需要保留的行为
- Non-goals：明确不做的相邻任务，避免范围蔓延
- Verification Plan：完成后如何证明达标（命令、检查点、人工确认项）
- Execution Strategy：串行 / multi-agent / Workflow 的初步判断（**多仓任务在此标注目标仓库清单**——触发 C36 双图路由）

## 裁定写回（原 flowkit 主本 SKILL.md 的一段，2026-12-10 并线时移入，内容未改）

**裁定写回机械化（2026-09-26 审计加装）**: 任何 AskUserQuestion 用户裁定的结果，必须在**下一动作之前**写回 spec.md（无 Clarifications 节先建节），并把「grep 复核已写入」并入该 Task 的完成判定。实测失守模式（2026-09-26 process-reviewer 独立审计发现）：B1 形态裁定当日 Edit 写回失败被后续动作岔开，progress.md 误报「已记录」——决策执行了、记录没落、进度却虚报，且复盘页引用失实。写回失败（如目标节不存在）时**当场建节重写，禁止留待稍后**。
