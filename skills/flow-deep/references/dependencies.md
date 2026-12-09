# 依赖清单

> 原 SKILL.md「必需依赖」章节的全部表格，2026-12-08 瘦身时从 SKILL.md 原文移入，内容未改。

| 依赖项 | 类型 | 用于阶段 |
|--------|------|---------|
| `using-superpowers` | Skill | Stage 0: 前置检查 |
| `auto-skill` | Skill | Stage -1: 跨会话经验召回 + Stage 5.8: 经验沉淀 |
| `/prompt` | Skill | Stage 1: Prompt 优化 |
| Sequential Thinking | **MCP** (不是 Skill) | Stage 2: 深度思考 |
| `/mermaid` | Skill | Stage 2: Mermaid 可视化 |
| `planning-with-files` | Skill | Stage 3: 任务规划 |
| `/multi-agent` | Skill | Stage 4: 并发执行 |

**superpowers 技能依赖**（按任务类型自动匹配）:

| 依赖项 | 触发条件 | 用于阶段 | 调用方式 |
|--------|---------|---------|---------|
| `superpowers:brainstorming` | Stage 1.5 需求不明确时 | Stage 1.5: 需求探索 | 参考（不强制加载） |
| `superpowers:writing-plans` | 任务含代码实现 | Stage 3.7: 代码级细化 | Skill tool 加载 |
| `superpowers:test-driven-development` | 任务含代码编写/修改 | Stage 4: TDD 注入 | Agent 内 Skill tool 加载 |
| `superpowers:dispatching-parallel-agents` | 2+ 独立子任务可并行 | Stage 4: 并行分发 | Agent 内 Skill tool 加载 |
| `superpowers:requesting-code-review` | 代码实现完成后 | Stage 4: 代码审查 | Agent 内 Skill tool 加载 |
| `superpowers:verification-before-completion` | 所有任务完成后 | Stage 5: 完成验证 | Skill tool 加载完整规范 |

> **调用原则**: 标注 "Skill tool 加载" 的依赖，必须在对应 Stage 开始时通过 Skill tool 加载完整技能内容。
> "Agent 内加载" 指在 Agent prompt 中要求 Agent 自行调用 Skill tool，确保 Agent 获取完整规范（如 TDD 的 Iron Law）。

**质量保障依赖**（强制启用）:

| 依赖项 | 类型 | 用于阶段 |
|--------|---------|---------|
| `references/plan-quality.md` | Reference | Stage 3: Plan 质量标准 |
| `references/plan-review.md` | Reference | Stage 3.5: Plan Review |
| `references/panel-review.md` | Reference | Stage 3.6: 多角色面板评审 |
| `references/fallback-protocol.md` | Reference | Stage 4: 退回 Plan 协议 |

**迭代增强依赖**（参数控制）:

| 依赖项 | 触发条件 | 用于阶段 |
|--------|---------|---------|
| `auto-iterate` | `--iterate N` 或 Stage 5 验证失败 | Stage 5.5: 自主迭代优化 |
| `superpowers:systematic-debugging` | 遇到 bug 或测试失败 | Stage 5.5: 系统化调试 |
| `ralph-loop` 插件 | Stage 5.5 迭代用完仍未达标 | Stage 5.7: Ralph Loop 强制持续 |

**可选依赖**（长时间运行时按需启用）:

| 依赖项 | 触发条件 | 用途 |
|--------|---------|------|
| `context-optimization` | 上下文 > 60% | 自动压缩中间结果 |

## 其他 references（原 SKILL.md Stage 3.6 末尾列出）

> 2026-12-08 瘦身时从 SKILL.md 原文移入，内容未改。

**新增参考**:
- `references/goal-contract.md` — Goal Contract 模板、模糊目标澄清问题、测试修复默认约束
- `references/workflow-script-patterns.md` — Review / Execution / Verification / Loop-until-dry Workflow 模式
