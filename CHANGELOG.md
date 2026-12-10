# 更新日志 (Changelog)

FlowKit 全量版本历史。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本号语义：主版本.次版本.修订号，次版本升级对应功能级演进。

## [Unreleased]

## [v1.9.0] - 2026-12-10

- 新增 **开工、进度写回与收尾**（**flow** / **flow-deep**）—— 校验已确认的契约并记基线，从运行存储和验收结论生成标准 `STATE.md`，保留人工笔记。
- 新增 **Claude Code 会话级 Stop 启动器**（**flow** / **flow-deep**）—— 启动或续接时为同一会话配置临时回调。相同验收证据只准入一轮修复，Codex 和 CI 可使用显式入口。
- 验证 **本机交付与恢复**—— 两条技能的全新任务和断线恢复各跑一次，四次均通过业务与交接校验。六组真实本机 Claude Code Stop 验收及 193 项单测通过。

### flow-deep
- **外部写入有回执但没有登记时不再判完成**（2026-12-10）—— 验收器只采信运行存储里登记过的本单回执，闸门对外部项核对登记记录；直接发送的写入在复验里记为未验并注明原因。运行存储新增 `adopt`（补登记，只查不发）和 `pending`（列出未决写入），两个主文件在恢复任务时先查未决写入。为什么：端到端验收里，不断线的新会话默认直接提交，「先登记再发送」只是文档约定，防重复上报的防线因此落空
- 新增 **任务领取和写后断线恢复**。同一子任务只有一个执行者能领取，重复投递同一结果只推进一次。外部写入先保存业务操作号与请求摘要。恢复时只查本单，取得终局回执后从本地读取，Stage 5 复核当前范围内的证据。
- 新增 **flow 与 flow-deep 的宿主验收闸门**。显式命令、CI 与 Claude Stop 读取同一判定，每次任务固定一个续跑入口；同一检查重复投递只批准一次。人工验收可用指定人员的签名核对。
- 新增 **flow-deep 的 Stage 5 影子验收**。施工前确认必验项并记录基线，复验时同时保留助手证据表与程序判定。原始命令输出、人工确认和本次业务回执分别可查，外部写入结果未知时只查单。
- **并线：12 月版并入主干**（2026-12-10）—— 两条线从 2026-09-09 起各自演进，这次以 12 月版为底，主干此后的加装（Context Guard 机械化、交接即续接、环境降级协议、迭代轮轻量档位、裁定写回、执行器 fail-fast、自审落盘）逐块移入；长段落原文进 references、SKILL.md 留指针。为什么：互相缺对方的改动，再不并只会越差越远。结果：SKILL.md 498 行 / 19,769 字符（红线 500 / 20,000）；两边独有的行除 11 行有意改写外逐字保留；单测 104 个全过
- 新增 **Mandate 与回报四态**（Stage 4 外派骨架）—— 外派 prompt 不手写约束，Mandate 块由 `scripts/mandate.py` 从 Goal Contract 生成，一票否决项随块下发；回报首行取 `DONE` / `DONE_WITH_CONCERNS` / `NEEDS_CONTEXT` / `BLOCKED` 之一，正文 300 字以内、长内容落盘附路径；高风险、UI、兼容交付另派全新上下文的独立 Evaluator 核验。为什么：手写约束会漏、会走样
- 新增 **面板评审分档启用**（Stage 3.6）—— 单专业域常规任务跳过多角色面板，跨两个以上专业域用 `basic` 3 席，不可逆高风险用 `advanced` 5 席；`--panel-depth` / `--panel-roles` / `--no-panel` 仍可显式指定。为什么：把独立审查的预算花在真正承重的边界上，不在常规单域任务上叠加两道停顿
- 新增 **三个机检脚本**（`scripts/`）—— `check_state.py` 校验 STATE.md 的 `Status` / `Waiting on` / `Latest return` 及其一致性；`check_test_diff.py` 检测测试断言被削弱的七类信号；`dream_audit.py` 对 auto-skill 经验库做只读体检。为什么：这三条原是提示词规则，靠模型自觉会漏
- 新增 **技能自带单测与评测器**（`tests/`、`eval/`）—— 10 个测试文件覆盖各脚本、`SKILL.md` 体量红线与模型可见表面不漂移（`test_surface.py`）；`eval/harness.py` 做行为对照、触发评测与评分器自检。为什么：改技能之后要能证明「新规则真的改变了行为、既有行为不退化」
- 新增 **修改本技能后的回归清单**（`references/design-decisions.md`）—— 七项：单测、体量红线、lint、评分器自检、行为对照、触发评测、期望值预登记；同文件列出已否决的新增项。为什么：谁改契约，谁带测试
- 重构 **SKILL.md 瘦身**（references）—— 细则段落只搬不改句地移入 `references/`（并线后新增的参考文件：`design-decisions.md`、`distillation.md`、`stage4-dispatch.md`、`plan-approval.md`、`dependencies.md`、`degraded-environment.md`），`SKILL.md` 从 754 行降到 498 行。为什么：体量逼近压缩线时，规则会在最需要的时候被截断
- 修复 **description 触发口径**（frontmatter）—— 去掉流程摘要、补触发词，支付 / 认证 / 安全类改动加上「复杂」限定。为什么：避免把简单任务也拉进全量管道
- 新增 **Context Guard 机械化**（2026-09-14 事故复盘）—— UserPromptSubmit hook（`scripts/context_guard_hook.py`，settings.json 已注册）每次用户输入自动检测容量并超阈值注入警告：静默失败不阻塞、去抖 5pp、阈值 `FLOWKIT_CONTEXT_GUARD_THRESHOLD` 可调；check_context.py 新增 `needs_calibration` 字段（窗口来自模型名推断时亮明猜测身份——实测 GLM `[1m]` 推断 1M 而真实 ≈490K，同一会话 41.7% vs 85%）；SKILL.md 补窗口校准纪律（以状态栏为准，差异 >15pp 即 `export FLOWKIT_CONTEXT_WINDOW` 校准）。验证：resume 后实测注入预警 79.8%；README/README_EN「Auto Handoff」节同步机制描述（hook 化 + 窗口校准入设计点，四条→六条）

### 仓库基础设施
- 文档 **README / README_EN 新增设计亮点「可恢复的外部写入」**（2026-12-10，docs）—— 汇总并线、三期与入口收口的机制和验证结果（单测 174 项、并线行为对照、端到端验收的结论与边界）；「Flow vs Flow-Deep」表补「外部写入与断线恢复」一行；日志区按纪律等发版再滚动。为什么：这轮改动的结果原先只在本机报告里，从 README 看不到
- **P-17 护栏选型判据成文**（审计复核项 #2，用户裁定采纳）—— evals/README 新节：D1 学费/盲区（必要）+ D2 可机械 / D3 模型感知之外（至少其一）+ D4 失败模式安全（验收）；反向条款 R1-R4（无学费不立项/品味留人类/执行型过宪法四问/路线取舍如实标注）；Context Guard 案例四条全中验证；lint docstring 留指针互链
- **model 档位建议条款**（审计复核项 #4，裁定选项乙）—— skill-routing.md 新节：默认不传 model（选型权留 harness/用户层）/ 用户显式优先 / 只写语义档位禁硬编码模型名
- **brain-integrity loop 首跑**（复核项 #1）—— 93 条目 46 断链基线落盘；launchd plist 草案就绪待用户 load

- 吸收 deer-flow 三借鉴落地（调研报告 E-1/E-2/E-3）：**Install.md agent 剧本**（环境检测→symlink 安装→冲突即停→sync-check/lint 双验证→固定格式报告，幂等；README 快速上手加「交给你的 Claude Code 装」入口）；**lint L1 waiver 机制**（`.github/lint-waivers.v1.json`——SHA-256 行绑定+过期日强制+仅 warning 级+变更须独立 commit，漂移/过期自动恢复 warning；四场景功能测试全绿：命中/过期/防漂移/还原）；**support_bundle.sh 一键诊断包**（聚合环境版本/双仓状态/安装形态/lint/evals 快照，脱敏原则只打设置不打值）

- 新增 **deer-flow 对照调研报告**（`res/deer-flow-research.html`）—— 单文件零依赖 HTML：四部分交付（仓库详梳/三轴校准+12 面对比+概念同构三问判定/演进三选一（3 借鉴 4 不动）/推广双路线含幸存者分母）；证据分级徽章 20 处、E1.x-nn 编号可回源 findings 底稿；star 82,329 API 实测锚定

### 教程站
- **封面 CTA 目标 md 预取**（hero.js `fs-cta-prefetch`）—— 封面在场时 idle 预取「开始阅读/30 秒导览」指向的 md 进浏览器 HTTP 缓存，首击零网络渲染，消除冷缓存点击时「先 404/空白再刷出」窗口（线上实测点击后 ch1 来源 disk-cache）
- **修复 GitHub Pages 下划线路径拒发** —— `_sidebar.md`→`sidebar.md`、`_coverpage.md`→`coverpage.md`，index.html `loadSidebar/coverpage` 用自定义文件名（文件在 Pages 仓 git 里但 HTTP 404，`.nojekyll` 未解除 legacy 流水线拒发；改名彻底绕开。线上症状：封面空白+侧栏目录消失）
- ch8 上下文工程章新增「机械化升级: 从自觉级到机械级」节（事故实录 + 双层根因 + 修复三件套 + 启动期快照注脚）+ 锚点表 3 条 + 批判小节 2 条更新（检测粒度已细到每次输入 / 窗口真值无自动通道）；章头与 anchors.md 行数同步（252→272 / 20→23 锚点）

## [v1.8.0] - 2026-09-10

### 仓库基础设施
- 新增 **Loops 层：graph loop 吸收第一步（cron trigger + signal 登记）** —— `evals/loops/` 两个 loop contract（repo-integrity: CI cron 每周一跑 lint，no-op 是有效 run；brain-integrity: 本机双库监守，挂载由用户定）+ CI workflow 加 schedule 触发 + signal 登记总表入 evals/README（谁写谁读——边从「事实长出来」升级为「事实+登记」）。纪律：任务与 loop 两种本体正交共存，单层起步不加 evolve

### flow-deep
- 新增 **环境降级协议**（SKILL.md 执行流程首节）—— 无交互通道（子代理/headless/Ralph）与依赖缺失场景的统一降级三步：推荐默认值 + findings.md 偏离留痕 + 确认点汇呈报。设计依据：T-301 三臂 evals 中三个执行者各自发明了三种降级方式，本协议收编为标准。iteration-2 回归验证：既有 24 断言不破，新协议 D1-D8 全程留痕可追溯
- **Constitution Gates 时点澄清** —— 明确为 task_plan.md 落盘前的准入检查（原「规划前」措辞被执行者在落盘后补做）
- **Stage 2 顺序说明** —— 2a-2d 编号是主题划分而非强制顺序，按数据依赖编排并如实记录
- **三大 reference 补 TOC** —— panel-review(17)/context-management(23)/capability-registry(34) 条目目录（9-01 遗留速赢）


## [v1.7.0] - 2026-09-09



### flow-deep
- Stage 3 **反转默认：默认不再进入 Plan Mode** —— 默认路径改为「plan 落盘 `.plan/` 三件套 + plan-quality 质量自检 + AskUserQuestion 用户确认点（批准/修改/重新规划）」，规划纪律与 Stage 3.5/3.6 审查关卡不变，仅审批载体从 harness 弹窗换为对话内确认；新增 `--plan-mode` 参数显式进入 Plan Mode（对应 flow 的 `--strict-plan`）。依据 2026-09-09 官方文档核实：ExitPlanMode 审批弹窗属 permission prompt，无任何配置/环境变量/flags 可抑制，且 bypass 会话中 Plan Mode 只读封锁本就不强制——保留 Plan Mode 只剩弹窗打断，无沙箱收益（取代本段原「Plan Mode 审批弹窗说明」条目）；附带修正 Stage 3 STATE.md `next_action` 漏 Stage 3.5 的顺序缺陷
- Stage 4 新增 **分发前置自检**（执行型 agent 必做）—— 派发前扫描写入路径清单识别作用域外路径（新建项目同级文件夹、/tmp 等）并征询用户（`/add-dir` / 绝对路径 allow 规则 / 修改规划），未处理不派发；防 subagent 启动后卡在权限确认上无人察觉（后台 agent 授权等待无面板提示，比主会话弹窗更难发现）
- agent-dispatch.md 新增 **权限与作用域章节**（flow/flow-deep 共用）—— subagent 权限继承机制速览（继承模式与 allow/deny 规则、acceptEdits 覆盖新建文件、保护路径任何模式都弹、文件编辑类批准不落盘）+ 作用域外写入前置处理协议 + 分发 prompt 约定（写盘用 Write/Edit 工具）+ 弹窗诊断对照表；依据 2026-09-09 官方 permissions/sub-agents/permission-modes 文档核实

### 仓库基础设施
- 新增 **CLAUDE.md / AGENTS.md** —— Agent 协作规范落库：版本演进纪律（CHANGELOG 全量收敛 + README 滚动保留最近 3 版）、条目写法、提交规范（含并发提交 409 重取 sha 规则）；README / README_EN 日志区同步收敛为最近三版
- 新增 **T-302 trigger eval 竞技场**（`evals/trigger/`）——20 条竞争口径 eval set（should/near-miss）+ runner（stream-json 早停检测 + effort 钉住 + 计时器锚点重置 + 项目级 skills 注入）。三轮测量后的最终归因（诚实降级记录）：①竞技场注入失效——项目级 `.claude/skills/` 未进 claude -p 的技能视野（显式 /flow 命令也不触发即为此症状），所测「漏触发」不能作为 description 缺陷证据；②行为事实——模型对任务型 query 倾向直接处理（文本证据：自行输出规划+架构图），编排类元技能天然吃亏；③立得住的结论：near-miss 两轮零误触发（负向边界稳健）。产品层裁定：触发以显式命令为主锚（真实使用模式即如此），description 自然语言增强降为低优先级。方法教训三条入库：触发测试必须钉 effort（max 档思考 75s+）、`--disallowedTools` 变长参会吞 prompt、竞技场注入需先验证技能确在视野
- 新增 **evals 三层体系** —— skill 本体的回归测试（管道验证一切，唯独不验证自己的补位）：L0 静态断言 / L1 触发（T-302 待建）/ L2 行为；五条防漂移规则 + 失效报警信号 + 环境三元组纪律（evals/README.md）
- **lint_flowkit.py 升级七项断言 + GitHub Actions CI 门禁** —— 新增 L5 引用完整性（技能内/跨技能两种形态）、L6 codex-compat 双向一致、L7 frontmatter 一致；L3 增 budget 线（flow-deep 800 行 = REC-11 下沉触发线，error 级）；CI 零 LLM 成本，push/PR 即跑；首跑抓出并修复 2 条跨技能裸相对引用真断链
- CLAUDE.md 增 **「谁改契约谁带测试」协作纪律** 与 **引用写法规范**（跨技能引用必须 `~/.claude/skills/<name>/` 全路径）
- **单一事实来源迁移** —— 本仓成为 5 核心 skill 主本，`~/.claude/skills`（私有仓 clone）对应目录换为反向 symlink；编辑任一侧即同一份文件、git status 即时跟踪，终结三住处拷贝漂移（历史三次事故的结构性根源）；per-skill README 导览层随迁开源，auto-skill 个人数据（experience/knowledge-base）gitignore 隔离

### flow-deep
- 新增 **行为 evals（T-301）** —— 三类型迷你任务（调研/文档/代码）× 单臂 × Stage 3 确认点截断的回归评测：3 case + 24 机检断言 + fixture + snapshot；首轮三臂全绿建立绿基线（`evals/flow-deep/benchmarks/iteration-1.json`），含 token/duration 与 8 条 analyst 观察
- **check_context.py 窗口口径修复**（evals 首批战果，两臂独立复现的误报）—— 窗口解析改为「显式传参 > FLOWKIT_CONTEXT_WINDOW > ANTHROPIC_MODEL 推断 > 200K 默认（来源标注）」，零配置随切模型自适应；session 定位加贴近度分组 + fallback 标志；first_msg 兼容 teammate 包装（原「session 疑似误选」系包装剥离缺失的误判，已翻案）；实测误报 96.1% → 19.2%

### v1.6.1 (2026-09-08)

**全家族多平台适配（Codex CLI）**
- flow / multi-agent / prompt / auto-skill 四技能新增「平台兼容」节 + `codex-compat.md` 适配层——OpenAI Codex CLI 以 `$flow` 前缀可用
- 机制映射四件套：AskUserQuestion→编号选项自然语言、Plan Mode 审批→plan 呈现+人工切换、Task 系统→planning-with-files 文件协议、Agent 编排→spawn_agent 工具族
- Claude Code 侧零影响：frontmatter/description 零变更，适配内容按渐进披露仅在非 CC 环境加载
- SKILL.md 格式同源 agentskills.io 开放标准，一份实体多平台 symlink 共用

### v1.6.0 (2026-09-07)

**flow-deep / flow / auto-iterate（humanlayer 机制吸收）**
- 深研 humanlayer/skills 四 skill（show-me / build-iterated-agentic-loop / design-control-loop / improve-claude-md），结论「1 装 3 借鉴」——机制吸收进现有文件获得全部收益、零触发面成本
- 新增 **Loop Memory 文件**（auto-iterate）—— TSV 记历史、memory 存未来规则；durable-vs-oneoff 判别 + standing-feedback 准入删除测试
- 新增 **on-the-loop 异步纠偏通道**（flow Stage 5.5）—— 迭代运行中插话纠正写 loop-memory，不打断循环、下轮 Pick 生效
- 新增 **Guard vs Dampener 对偶**（auto-iterate）—— Guard 防自己改坏，Dampener 防外部恶化，advisory→blocking 渐进
- 新增 **Controller 谱系 + fused 判据**（auto-iterate）—— 可数目标外置确定性 controller，模糊目标才用 agentic Pick；策略跨 campaign 可演化
- 新增 **单句任务定义门**（flow plan-quality）—— 目标压不成一句可验证的话，退回不写 plan
- 新增 **无人值守产出闸门**（flow-deep ralph-integration）—— 挂机跑 Ralph 前「产出速率 ≤ 评审速率」，与防"过早放弃"互补
- flow-deep Stage 2b/3 接入 **show-me capability 提示**（可选，非强制）

**show-me（新 skill）**
- 安装 humanlayer show-me v1.0.1 —— 视觉讲解形态词汇表（pseudocode / call tree / diff / HTML 方案页）
- description 增强：方案依赖不熟悉概念时主动出现做视觉讲解（实测：AST 迁移任务 Stage 2b 自动命中）

**multi-agent**
- 同步运行时仓演进：named-only 裁定、派发前 pretrust-cwd.sh 预信任（防 trust 弹窗卡 pane）、Fast Path 补充（118 行差异回补）

### v1.5.0 (2026-09-07)

**ppt-agent（移出）**
- **ppt-agent 移出 FlowKit** —— 定位分层：五个核心模块均为编排基础设施（服务于任意任务的管道/纪律/记忆），ppt-agent 则是自包含的领域内容生产工作流，与管道零耦合（不被 skill-routing 路由、不读规划文件）。移出后仓库回归纯「工作流编排工具集」定位，模块在作者个人 skills 环境继续维护
- 已通过 v1.4.0 安装 ppt-agent 的用户不受影响，删除对应 skill 目录即卸载

**multi-agent**
- 补录 **命名 agent 收尾三步协议**（08-31 漏记）—— teammate 型命名 agent 完成后进程常驻不退出，必须依次执行「进度汇总 → `TaskStop(name)` 收本体（pane 随之自动回收）→ `tmux list-panes` 验证」，防 pane 泄漏
- 演进说明：pane 管理重心已从 spawn-pane 观察窗体系（v1.3.0 所述，仅适用 unnamed 异步 agent）转向「named agent 完成即收」——named 场景由 harness 自动分配 pane，勿再手动开观察窗

### v1.4.0 (2026-09-04)

**ppt-agent（新模块）**
- 新增 **ppt-agent** —— 借鉴 linux.do 精华帖《应该是目前最强的PPT Agent》（sandun）的策划师工作流：需求调研 → 金字塔原理大纲（强制确认点）→ Bento Grid 卡片布局 → 逐页 SVG 设计稿（可直接拖入 Office 2016+ 编辑）
- 内置 **4 套风格色板预设**（商务深色/简约浅色/科技/活泼），开工定义一次全篇复用，解决 AI 生成 PPT 常见的"每页配色漂移"
- 内置 **文字防溢出约束**（估宽公式 + 字号层级表）与无外部依赖纪律，保证 SVG 拖入 PowerPoint 不丢资源
- 交付自带 **preview.html 翻页查看器**（键盘导航）与布局选型速查表（页面内容类型 → 推荐布局直接映射）

### v1.3.0 (2026-08-28)

**flow-deep**
- 新增 **Auto Handoff（75% 自动交接）** —— Context Guard 弹窗新增「交接并记住自动」（armed 状态写入 STATE.md，续接会话继承偏好）；armed 后边界实测 ≥75% 免弹窗自动交接：五件套 + HANDOFF.md → tmux 新窗口 spawn 续接会话（`CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=1` 保证嵌套会话可追溯）
- 新增 `--no-auto-handoff` / `--handoff-max N` 参数（接力上限默认 3 代，防无限接力环）
- 宪法 #4 决议修订：由"只询问不自动交接"改为"弹窗但可记忆"
- 链路实测闭环：真实 tmux spawn → 新会话读 HANDOFF.md → 从 Next Action 恢复

**multi-agent**
- 新增 **Fast Path 风险路由** —— 分发前按任务性质（只读 vs 写入）路由：一句话 fan-out（调研/审查/比对）走分片分解 + 告知式预告 + 直接分批分发 + 分片清单勾销核对，写入任务仍走 Step 0-5 完整流程；判定需显式锚点（`路由判定: 只读 → Fast Path`），并发 ≤2 硬约束不变
- 触发词对齐官方 Tip 与中文口语（"fan out subagents"、"派团队"、"扇出"等）
- agent 映射表重写为**动态发现优先**（旧 voltagent 插件映射已失效，不在可用列表一律降级 general-purpose），修复照抄旧表导致 Agent 调用直接失败的问题
- 新增 **pane 生命周期自动化** —— `scripts/spawn-pane.sh` 一条命令开观察窗（自动命名、登记表、静默降级），watcher 检测输出静默 120s 自杀回收 pane，`reap-panes.sh` 登记表制兜底（绝不触碰主 pane）；修正"harness 自动分配 pane"的失效声明
- 正文新增 **Agent 深度要求（digs deep）** 章节 + Prompt 模板深度块 —— 穷尽分片不抽样、结论带证据锚点（file:line / URL）、深挖优先于罗列，写进每个 fan-out Agent 的 prompt

### v1.2.1 (2026-08-21)

**multi-agent / flow / flow-deep**
- **弱化 tmux 硬依赖** —— 执行模式改为环境自适应双模式：有 tmux 走 tmux-split 团队分屏；无 tmux **静默降级**为同消息无分屏并发（不提示安装、不要求重试）
- 降级模式保留规模档位硬约束（同消息 ≤ 4 防 429）与 Delegate 协调协议；pane 清理步骤自动跳过
- why: tmux 只是可视化增强而非能力前提，多数环境本就没有 tmux，强制提示会打断任务流

### v1.2.0 (2026-08-21)

**flow**
- Grilling 新增 **防拷打三律** —— 增量披露（每问前说明上一答更新了什么判断）、改变结论判据（只问可能改变结论的问题）、显式停止（信息足够立刻收束不凑满）；吸收自苏格拉底提问法，解决"无限追问导致用户被问爆"
- 需求探索收束新增 **问诊六件套** —— 原问题/真问题/已确认事实/未验证假设/关键变量/可行动新问题，后续 Stage 直接拿到澄清后的新问题
- 三角色讨论升级 —— 每角色四项陈述（新增**可证伪声明**：什么证据会让我改变判断）；第二轮先挖**分歧三件套**（共同事实/真正分歧/分歧背后假设）再调和，未消解的分歧显式记录而非过早掩盖

**prompt**
- 新增 **交互节奏控制** 检查项（多轮对话型专项）—— 延迟结论 / 一次一问 / 反形式主义 / 信息密度判据，补齐 Johari+3S 之外的多轮交互质量维度

### v1.1.0 (2026-08-21)

**flow-deep**
- 新增 **Context Guard（上下文容量守卫）** —— Stage/Phase 边界用 `scripts/check_context.py` 从会话 transcript usage 真值检测 context 占用百分比（精确值，非模型自估），超 70% 时 AskUserQuestion 三选项：保存并继续 / 保存并交接（生成 HANDOFF.md 衔接 prompt 给下一个 agent）/ 跳过
- 新增 **主动 Checkpoint 与 Handoff 协议** —— 保存动作清单、HANDOFF.md 模板（路径引用不复制内容）、同 Stage 节流、AskUserQuestion 不可用时的无交互降级、检测失败静默降级（exit 0/1/2 契约）
- 新增 **prime-agent 集成（C34）** —— capability-registry 注册 + skill-routing 自动路由：`security-audit` / `code-verification` 任务在 C34 可用时自动走 prime-agent（IPython 实际运行代码验证），`--no-prime` 可禁用
- 触发条件表 P0 升级为脚本实测，替换不可靠的"人工判断"预估

### v1.0.0 (2026-07-16)

**flow-deep**
- 新增 **Goal Contract（目标契约）** —— 防止 agent 做大量"看起来正确但偏离用户真实目标"的工作；提供 Objective / Success Criteria / Non-goals / Verification Plan 模板
- 新增 **Workflow Script Patterns（工作流脚本模式）** —— Stage 4 选 Workflow 后端时的 Review Workflow / Execution Workflow 模式参考
- `SKILL.md` 大幅更新（532 → 694 行）；capability-registry / context-management / panel-review 同步增强

**flow**
- 新增 **选型指南（selection-guide）** —— flow-deep vs flow vs grill-me 的入口决策依据、升级/降级信号、组合用法与三种误用
- `SKILL.md` 更新；cleanup-procedure / needs-exploration / stage55-iteration 同步增强

**multi-agent**
- `SKILL.md` 更新（315 → 328 行）



## [