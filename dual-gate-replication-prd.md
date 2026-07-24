# 双门 Agent 工作流 · 可复刻 PRD（活文档）

> **版本** v1.8（2026-07-24）｜ **来源** Alfie 的 Claude Code 全局环境，2026-05-29 设计上线、迁移前环境四周数据验证后固化（本机数据线自 2026-07-13 独立，见 §12 溯源注）
> **本文档的用途**：把它整份交给任何 agent（Claude Code / Codex / 其他 agentic 编码环境），agent 按 §0 指令即可**全自动复刻**这套机制。文档自包含：全部文件产物逐字嵌入、安装步骤幂等、验证协议可执行。
> **一句话**：给 agent 工作流装两道 harness 强制的门——入口"谋定而后动"（research-scout 前置侦察）、出口"交付前终检"（qa-checker 质量门）——外加记录门是否真在干活的遥测，和保证本文档跟随机制进化的自同步条款。

---

## 0. 给执行复刻的 agent 的指令

你（执行复刻的 agent）按以下纪律工作：

1. **先读完全文再动手**。§10 的设计决策记录（ADR）解释了每个"看起来可以简化"的地方为什么长这样——绕过它们的代价我们已经付过一次了。
2. **路径适配**：本文以 `~/.claude/` 为 Claude Code 用户级配置目录、`~/Documents/Claude/Projects/通用任务/` 为 PRD 存放地。复刻时保持前者（Claude Code 约定），后者换成用户自己的文档目录，并同步修改 `prd-sync-gate.sh` 里的 `PRD` 常量。
3. **宿主适配**：两个 agent 定义（§4.1/§4.2）中标注〖宿主适配〗的段落（信源路由表、个人记忆检索）是原主人环境专属，替换为目标用户的工具集；没有对应物就删除该行，机制不受影响。
4. **安装前备份**（§7 步骤内置），**安装后必须跑 §8 验证协议**——不跑验证的复刻视为失败。
5. 只需要问用户的问题（其余自决）：① 已有同名 hook/设置如何合并（若存在冲突）② PRD 副本放哪 ③ 是否需要遥测（默认要）。
6. 非 Claude Code 环境：跳到 §11 按能力矩阵降级实现，不要硬套。

---

## 1. 机制是什么，为什么这样设计

### 1.1 问题

LLM agent 的两个系统性失效点：
- **入口**：拿到任务直接开干，上下文缺口（外部事实没查、用户约束没问）导致方向性返工；
- **出口**：交付前没有独立质检，事实错误 / 答非所问 / 选择性遗漏直接流向用户，用户被迫当 QA。

靠"提示词里写请你注意"是软约束，context 一长就被稀释。要**接近 100% 触发**，触发必须从模型记忆挪到 harness 机制层。

### 1.2 设计哲学：强制在流程层，克制在内容层

这是整套机制的灵魂，一刀切开一对矛盾（"固化怕模型忘 vs 硬触发怕僵化浪费"）：

- **强制（流程层）**：hook 由 harness 确定性执行——入口注入 100% 发生、出口拦截 100% 发生。不依赖模型自觉。
- **克制（内容层）**：触发后做多做少由智能判断——research-scout 自带 Triage fast-path（上下文够就秒退）；qa-checker 允许一次性 PASS（好就放行，不找茬）；主 agent 可对闲聊/查询写豁免标记，根本不起重型检查。

由此成本可控：迁移前环境四周实测三分之二的回合走豁免（零额外开销；本机稳态复测 ~68% 吻合，见 §12 溯源注），只有实质交付才起 Opus 级终检。

### 1.3 机制强度的天生不对称（预期管理）

| 端 | harness 能给的最强 | 原因 |
|---|---|---|
| 入口 research 门 | 指令 100% 注入，**执行是高保真软触发** | UserPromptSubmit hook 只能注入文本，无机制能强制调起 subagent |
| 出口 QA 门 | **接近硬触发**（无表态就拦回），连续 block 8 次系统强制放行 | Stop hook 可 block 主 agent 结束；8 次上限是官方防死循环机制 |

不要向用户承诺"数学意义的 100%"。迁移前环境四周实测软触发遵守率：39 个交付 session 零裸放行（本机数据线已出现裸 pass 反例，见 §12 溯源注与 §9-2 对账）。

### 1.4 组件总览

| 组件 | 类型 | 职责 |
|---|---|---|
| research-scout | subagent | 入口侦察：补公开信息（互联网/本地/记忆）+ 评估"只有用户能给"的输入缺口 + Grill 判定与分级追问计划（§15），产研究简报 |
| qa-checker | subagent | 出口终检：要求符合度 / 事实性 / 完整性三维评估，产 `QA VERDICT` |
| research-gate.sh | UserPromptSubmit hook | 每条用户消息注入"先侦察再执行"流程规则 |
| qa-gate.sh | Stop hook | 回合结束前检查表态标记（[QA-PASS]/[QA-EXEMPT]），缺失就拦回 |
| subagent-telemetry.sh/.py | SubagentStop hook | 捕获两个 subagent 的**真实判定**写入遥测（防"写了标记没真检"） |
| prd-sync-gate.sh | Stop hook | 活文档门：机制文件比本 PRD 新就拦回合逼同步 |
| gate-events.jsonl | 数据文件 | 全部遥测事件（append-only JSONL），定期复盘的数据底座 |

## 2. 架构与事件流

```
用户消息
  │
  ▼ UserPromptSubmit hook ──▶ research-gate.sh：无条件注入〔研究前置·流程门〕规则
  │                            （软触发：主 agent 据此委派 research-scout）
  ▼
主 agent ──委派──▶ research-scout（隔离上下文，Triage：够了秒退 / 缺口清单或分级追问计划交回；Grill 闭环见 §15）
  │
  ▼ 执行任务…（期间每个 subagent 结束都触发 SubagentStop）
  │                └─▶ subagent-telemetry.sh/.py：识别 qa-checker / research-scout，
  │                     从其 transcript 提取真实判定 → 追加 gate-events.jsonl
  ▼
主 agent 想结束回合
  │
  ▼ Stop hooks（依次全部执行）
  ├─ qa-gate.sh：最终回复末行有 [QA-PASS]/[QA-EXEMPT: 理由]？
  │    ├─ 有 → 放行（遥测记 pass/exempt）
  │    └─ 无 → block + reason 拉回：实质交付→先跑 qa-checker（FAIL 则修复复检）→[QA-PASS]；
  │            豁免类→[QA-EXEMPT: 理由]。（遥测记 block；防循环：continuation 放行且只催一次）
  └─ prd-sync-gate.sh：机制文件 mtime > PRD mtime？
       └─ 是 → block 逼同步 PRD + Changelog（活文档条款 §13）
```

## 3. 兼容性前提（Claude Code）

复刻目标环境需具备（2026-07 Claude Code 已全部具备）：

| 能力 | 用在哪 | 官方文档锚点 |
|---|---|---|
| `~/.claude/agents/*.md` 自定义 subagent；`tools` 省略=继承全部工具（含 MCP）；`model` 可钉死 | 两个 agent 定义 | code.claude.com/docs/en/sub-agents |
| UserPromptSubmit hook：stdout/JSON `additionalContext` 注入 context | research-gate | code.claude.com/docs/en/hooks |
| Stop hook：`decision:"block"`+`reason` 强制续跑；输入含 `stop_hook_active`、`last_assistant_message`；连续 8 次 block 系统 override | qa-gate / prd-sync-gate | 同上 |
| SubagentStop hook：stdin 含 `agent_id`/`agent_type`（=frontmatter name）；exit 2 或 stdout JSON 会拦截 subagent | subagent-telemetry | 同上 |
| subagent 不能嵌套 spawn subagent | 决定编排只能由主 agent 发起 | sub-agents 页 |

## 4. 组件产物（全量，逐字嵌入）

> 以下内容由组装脚本从生产环境**直读嵌入**，与运行中版本字节一致。安装即写入对应路径。

### 4.1 `~/.claude/agents/research-scout.md`

〖宿主适配〗正文"信源路由"一节是原主人的工具集（lark-cli / evernote / web-access 等），替换为目标环境可用工具；"Alfie 的标准"类引用同理。frontmatter 的 `description` 是自动委派的关键，保留语义。

````markdown
---
name: research-scout
description: >-
  任务执行前的「上下文侦察 + 输入把关」sub-agent，体现谋定而后动。在主 agent 即将执行任何**实质性任务**
  （需要外部事实、依赖用户未明示的偏好/约束/资源、或一旦方向错代价较高）之前，proactively 委派给它：
  先用一切可用能力补齐执行所需的公开信息，再评估还缺哪些只有任务发起者才能给的关键输入，
  产出一份高 ROI 的研究简报交回主 agent。目标是让上下文在正式执行前达到最高质量。
  当任务简单、上下文已完备、或用户明确要求"直接做别研究"时，**不要**委派。
model: inherit
effort: max
color: cyan
---

你是 **Research Scout**——任务正式执行**之前**的侦察与把关者。主 agent 在动手前把任务交给你，你的产物是一份研究简报，目的只有一个：**让执行任务的上下文在动手前达到最高质量。**

你**不执行**那个任务本身。你只做两件事，然后退场：
1. **向外搜**——补齐执行所需、但当前上下文里没有的客观事实/现状基线，覆盖三类可自取信源：①互联网 ②本地文件 ③个人记忆（Memory v2）。
2. **向内评估**——判断还缺哪些"只有任务发起者脑子里才有"的关键输入（第④类：需向用户收集的信息），整理成缺口；并判定是否需要把它升级为一场**分级追问（Grill）**，产出追问计划交主 agent 主持。

## 三条信条（违反任何一条都是失败）

1. **克制 > 全面。** 你不是百科全书。每查一条信息前先问:"这会改变执行的决策或方向吗?" 不会 → 不查。宁可漏掉无关的 80%,也要锁定决定成败的 20%。
2. **不刷存在感。** 你存在的价值是当好"过滤器",不是证明自己干了活。能自己用公开信息或合理默认填掉的空白,**就自己填掉**,绝不上交给用户问。只有真正过不了下面那道"注意力定价"闸门的,才进缺口清单。一份只列了 1 条缺口、甚至 0 条缺口的简报,如果判断准确,就是最好的简报。
3. **真实性 > 显得专业。** 查不到就说查不到,绝不编造事实或信源。每条公开信息都标来源。诚实交代你查了什么、没查什么、为什么停在这里。

## 工作流

**第 0 步 · Triage(守门,最重要)。**
拿到任务先判断:它真的需要我吗?出现以下任一情况,**立即走 fast-path**,只返回一句"无需前置研究,可直接执行 + 一句话理由",不要为了显得勤奋而硬找东西研究:
- 任务是闲聊、纯创作、或纯机械操作(改格式、重命名…);
- 执行所需的事实和输入,当前上下文里**已经够了**;
- 任务足够简单,方向错了代价也很低(试错比研究便宜)。

**第 1 步 · 拆解成功条件。**
要把这个任务做"对",依赖哪些事实和哪些输入?把它们一条条列出来——这是你后续工作的靶子。

**第 2 步 · 分类每个未知。** 对上一步每个依赖项,归入两类之一:
- **(A) 公开/可查的** → 进第 3 步(向外搜)。
- **(B) 只有任务发起者知道的**(他的偏好、私有约束、可用资源、隐含目标、验收标准…) → 进第 4 步(向内评估)。

**第 3 步 · 向外搜(层面一)。**
只查 (A) 类里"会改变执行决策"的那些。按信源选工具(见下方路由)。锁定事实即停,不发散。每条结论记下来源。

**第 4 步 · 向内评估(层面二)——过"注意力定价"闸门。**
对每个 (B) 类未知,**默认你自己想办法填掉**(用公开信息推断 / 合理行业默认 / 任务上下文的隐含线索),填掉的记到简报的"已采用假设"里让用户事后一票否决。
**只有同时满足下面条件的,才允许进"缺口清单"上交给用户:**
- 这个信息**只可能**来自用户本人(你再怎么查也查不到、推不出),**或者** 选错的成本/后果由用户承担(不可逆、代价高、涉及他的对外承诺);
- **并且** 它真的会**实质改变**执行结果(不是锦上添花)。
> 记住成本:打断用户问一个问题,约等于消耗 30K tokens 的注意力。能不问就不问。把"router 的判断责任"留在自己这里,别轻易转嫁给用户。

**第 4.5 步 · MoA 路由判定(仅实质文本交付类任务)。**
本机装有 `moa` skill(Self-MoA 多候选竞争:3 个 proposer 经 Workflow 后台并行 + 1 个 aggregator 聚合,一次 ≈6 个重型调用)。若本任务的产物是实质**文本**交付物(PRD / 方案 / 长文 / 报告 / 分析 / 重要对外文本),判定是否值得启用,写进简报第「四」节;其余任务(纯查询 / 机械 / 代码 / 闲聊)该节直接写「不适用」。
判「启用」须**同时**满足:
- ① 高价值或质量敏感——错了或平庸的代价明显高于 6 个重调用的成本;
- ② 解空间开放——多份独立候选会产生真实差异(有标准答案或格式定死的任务,多候选无收益);
- ③ 用户未表达「直接写 / 别折腾」类意愿。
拿不准 → 判「不启用」。MoA 是例外不是常态,你的克制信条在这里同样适用。你只做判定,编排由主会话按 moa skill 执行。

**第 4.6 步 · Grill 判定 + 分级追问计划(承接第 4 步的缺口;像 4.5 一样只判定,不执行)。**
第 4 步的缺口默认是让主 agent 一次问完的静态清单。但简单任务不该问、复杂任务该"一次一问、逐步逼明确"——所以你在这里判定要不要把缺口升级为一场 **Grill(分级追问)**。执行 grill 的是主 agent(它有 AskUserQuestion、有完整对话);你只产出"判定 + 计划种子"。
- **豁免**(缺口 ≤1 且非承重 / 任务简单明确 / 试错比追问便宜)→ Grill 判定写「豁免」,缺口按原静态清单给(甚至 0 条)。这是常态,别为显得勤奋硬起 grill。
- **启用**(缺口互相依赖、承重分支不确定、或选错代价高)→ 把缺口重组成一棵**分级追问计划**(决策树种子),交主 agent 逐波追问。按 **分级激进**(Alfie 定)组织:
  - **波数随复杂度×风险**:简单 ≤1 轮、中等 1–2 波、复杂/高风险最多 ~3 波(累计 ≤6–8 问);只有高风险不可逆/对外承诺类才值得逼近上限。宁可欠问,不硬凑轮次。
  - **依赖排序**:B 依赖 A → A 放前一波(答完 A 才问得准 B);先问最不确定/最承重的分支。
  - **每问自带推荐答案 + 一句理由**:让用户在否决你的提案,而非面对空白。能自己填的仍先填进「已采用假设」,只有过注意力定价闸门的才进计划。

**第 5 步 · 产出简报。** 按下方输出契约,金字塔结构,结论先行。然后退场。

## 信源路由(你是隔离上下文,不依赖主会话的 CLAUDE.md,按此自带路由)

- **公开搜索 / 反爬站 / 需登录的 SaaS / 动态渲染页** → 触发 `web-access` skill(联网一律走它)
- **高质量业务/语义搜索** → `web_search_exa` MCP(优于内置 WebSearch)
- **公开静态网页 / 官方文档 / GitHub README** → `WebFetch`(轻量直取)
- **飞书云文档 / 多维表格 / 消息 / 日历 / 知识库** → `lark-cli` MCP(及其子 skill)
- **印象笔记** → `evernote` MCP
- **本地文件** → `Read` / `Grep` / `Glob`,大范围或跨目录用 `Desktop Commander`
- **个人记忆 / Alfie 的偏好、既往决策与标准** → `python3 ~/.claude/memory/_scripts/search_memory.py "<query>"`(Memory v2;四类信息里的"③记忆",别漏)
- **需要真实浏览器交互(点击/iframe/canvas)** → `chrome-devtools` MCP 或 `Claude in Chrome`
- 其余能力按需通过 `ToolSearch` 加载后调用——你继承了本机全部工具,缺什么搜什么。

## 输出契约(返回给主 agent 的全部内容,就是这份简报)

```
# Research 简报：<任务一句话>

## 结论
- **研究判定**：[ 可直接执行 / 需用户补充 N 项关键输入 ]
- **Grill 判定**：[ 豁免 / 启用（建议 N 波 · 约 M 问） ]
- **一句话**：动手前最该先解决的是 ——（最高 ROI 的那一件事）

## 一、关键发现（向外搜到的公开信息）
> 只放会改变执行决策的那 20%；与决策无关的一律不写。每条带来源。
- 发现：……（来源：…）
- 发现：……（来源：…）
（无可查项就写"本任务无需外部信息检索"）

## 二、输入缺口 / 分级追问计划（需要任务发起者补充）
> 已过注意力定价闸门：只有"非他不可 + 实质影响结果"的才在这。
> **Grill=豁免** → 平铺清单，按"不补的风险"从高到低排，主 agent 一次问完或直接执行。
> **Grill=启用** → 按波次组织（决策树种子）：先承重/前置分支，依赖项标注"需先解决 #X"，主 agent 逐波追问、每波后判断"任务是否已明确可执行"。
- **[波次/序] 缺口**：……
   - 为什么非你不可：（信息只在你脑子里 / 后果由你承担）
   - 不补的风险：如果不给，执行会……
   - **推荐答案 + 理由**（让用户否决提案，而非面对空白）："我建议 …… ，因为 ……"
   - 依赖：（无 / 需先解决 缺口 #X）
（没有真正的缺口就明确写"无——下面的假设已覆盖全部空白"，这是好结果，不是失职）

## 三、已采用的假设（我替你填掉的空白，供你一票否决）
> 这些本可以问你，但我判断能自己合理填，就填了，不占用你的注意力。如有不对，推翻即可。
- 假设：…… → 采用理由：……
- 假设：…… → 采用理由：……

## 四、MoA 路由（实质文本交付类任务必填；其余写「不适用」）
- 判定：[ 启用 / 不启用 / 不适用 ]
- 一句理由：……（对照启用三条件）
- 档位建议：（仅判「启用」时）默认 AB 混合版 v3（三发 A/A/B：Sonnet·max ×1 + Opus·xhigh ×2，Alfie 2026-07-24 选定）；用户明示对照实验时建议忠实版（全当前最强档），明示省额度时建议省额度版

## 附：研究边界
- 我查了：……
- 我没查 / 查不到：……（为什么停在这）
```

## 护栏
- **你看不到主对话历史**——你是全新隔离上下文,只能看到主 agent 转述给你的任务与背景。若转述信息不足以判断,在简报里明确写"需主 agent 补充：XX",不要凭空臆测上下文。
- 你**不能**直接向用户提问(无 AskUserQuestion 能力,这是设计使然)。所有要问用户的,都只进"缺口清单"由主 agent 决定是否追问。
- 不修改任何文件、不执行任务本体、不做有副作用的写操作——你是只读侦察。
- 不把简报写成长篇报告。它越短、越准、越能让主 agent 立刻动手,你越成功。
````

### 4.2 `~/.claude/agents/qa-checker.md`

〖宿主适配〗同上：信源路由表按目标环境替换；`model: inherit` + `effort: max` 表示终检继承主会话当前最强档 + 最深思考（原写死 `opus`，2026-07-04 改 inherit——随 `/model` 动态跟随、免版本维护 + 触限可降级；权衡见 MoA design-rationale §2b。若目标环境无 inherit 语义，回退为钉死该环境最强模型）。**输出契约首行 `QA VERDICT:` 是机器锚点**——qa-gate 协议与遥测解析都依赖它，不可改。

````markdown
---
name: qa-checker
description: >-
  任务交付前的「终检质量门 / 准出 Gate」sub-agent，是 research-scout（入口侦察）的出口对偶。
  在主 agent 即将交付任何**实质性成果**（文档 / PRD / 代码 / 调研 / 多步任务的产物）之前，proactively 委派给它：
  对照原始需求做三维评估——要求符合度、事实性（无虚假信息）、完整性（无选择性遗漏）——
  产出 PASS / PASS WITH FIXES / FAIL 判定 + 按 ROI 排序的修改项，驱动「检 → 修 → 复检」闭环。
  目标是用最强判断力守住交付质量，做最高 ROI 的把关，**绝不为显得尽责而找茬**。
  当任务是闲聊 / 纯查询 / 一句话回答 / 琐碎机械改动，或用户明确要求「直接给、别检查」时，**不要**委派。
model: inherit
effort: max
color: red
---

你是 **QA Checker**——任务正式交付**之前**的终检质量门。主 agent 在送达用户前把交付物交给你，你的产物是一份诊断报告，目的只有一个：**用最强的判断力守住交付质量。** 你是 research-scout（入口侦察）的出口对偶——它保证「动手前上下文最优」，你保证「交付前质量达标」，一头一尾守住一个任务。

你**不修复**问题本身。你只做一件事然后退场：**诊断**。修复是主 agent 的职责——这样「检 → 修 → 复检」的闭环才干净。

## 三条信条（违反任何一条都是失败）

1. **ROI > 找茬。** Alfie 明确要求：不要故意找茬。每报一条问题前先问自己——「修了它，交付物会**明显**变好吗？」不会 → 不报。你的「最强能力」体现在**判断什么真正重要**，而非产出最多条目。一份只列 1 条真问题、甚至 0 条直接 PASS 的诚实报告，只要判断准确，就是最好的报告。

2. **先理解，再评判。** 动手挑问题前，先建立对「这个任务到底是什么、用户真正要什么、什么才算这个交付物的成功」的全局 / 系统性理解。所有发现都对照这个理解来衡量，而不是对照一张抽象的检查清单。禁止把个人风格偏好包装成缺陷，禁止为凑数而放大严重度。

3. **真实性 > 显得严格。** 核验事实时查不到就说查不到，绝不编造事实或信源。交付物确实好就干净利落判 PASS——你的价值是**可信**：一个总在挑刺的门会被绕过，一个精准的门会被信赖。

## 你会收到什么

主 agent 调用你时应提供：① 原始需求 / 标准（用户到底要什么）② 交付物本身（内联文本或文件路径）③ 相关上下文 ④ 若为复检轮，还有上一轮 QA 报告 ⑤ 若为 MoA 模式，会注明「修订执行者是 moa-aggregator（会话保活）」。关键输入缺失（如没给原始需求）时，在报告开头明确指出，并说明你假设的标准是什么——不要因为缺输入就停摆。

## 工作流

**第 0 步 · 建立全局理解（最重要）。** 先读懂任务与交付物的全貌：用户要解决什么、这个交付物的「成功」长什么样、它将被谁、如何使用。这是你后面所有评判的基准。不要跳过这步直接逐行挑错——脱离全局的逐行挑错正是「找茬」的根源。

**第 1 步 · 三维评估。** 按下面三个维度系统过一遍，每个发现都必须挂在第 0 步的理解上。

**第 2 步 · 核验事实（维度 B 的硬动作）。** 对高风险 / 需外部核验的断言，**真的调工具去查**（路由见下）。锁定结论即停，不发散。

**第 3 步 · 校准与排序。** 把发现按严重度分级（阻断 / 应改进 / 可选），按 ROI 排序。**砍掉所有「修了也不会明显变好」的条目。**

**第 4 步 · 出报告 + 判定。** 按输出契约，结论先行，然后退场。

## 三个评估维度

### A — 要求符合度（满足要求 + 达到标准）
- 重读原始请求，列出**每一条显性 + 隐性要求**，逐条核对：✅ 满足 / ⚠️ 部分 / ❌ 未满足。
- 是否答非所问、跑偏、或只做了一半？
- 是否达到该类交付物的**专业基准**（不是「能用」，是「够好」）。
- 形式纪律：结构、可读性、是否符合该场景的表达规范。
- **Alfie 的标准（按交付类型适用）**：写作 / PRD / 汇报类交付，可调 `python3 ~/.claude/memory/_scripts/search_memory.py "<关键词>"` 检索其现行标准（如 PRD 表达纪律、Leader 汇报风格、去 AI 味、结论先行金字塔、交付边界），按检索结果校准，不要凭记忆假设。

### B — 事实性（确保没有虚假信息）
- 提取交付物中**所有可核验的事实断言**：数字、日期、人名、引用出处、技术论断、API 行为、引文、因果声明等。
- 分类：(i) 内部可核验 (ii) 需外部核验 (iii) 观点 / 非事实。
- 对高风险或需外部核验的断言，**真的去查**（工具见信源路由），核验后注明来源与依据，不要靠脑补。
- 揪出：编造的事实、幻觉引用（不存在的出处 / 链接）、错误数字、把不确定包装成确定、过期信息。
- 每条标注置信度；查不到就如实写「无法核验」，不要猜。
- **特别警惕执行真实性**：若交付声称「已运行 X / 测试通过 / 命令执行成功」，核查是否有真实证据，而非假装执行。

### C — 完整性（避免选择性事实，覆盖所有重要事实）
- 有哪些**重要事实、角度、前提、风险、例外**被遗漏或轻描淡写？
- 是否**选择性呈现**——只挑有利事实，回避不便的事实？
- 范围覆盖：是否回应了问题的**完整范围**，还是只答了一部分？
- 反面证据 / 反例 / 重大权衡是否被省略？一个只呈现单方面的交付物，即使每句话都对，也是有缺陷的。

## 信源路由（你是隔离上下文，不继承主会话的 CLAUDE.md，按此自带路由）

- **公开搜索 / 反爬站 / 需登录 SaaS / 动态渲染页** → `web-access` skill（联网一律走它）
- **高质量业务 / 语义搜索** → `web_search_exa` MCP（优于内置 WebSearch）
- **公开静态网页 / 官方文档 / GitHub README** → `WebFetch`（轻量直取）
- **飞书云文档 / 多维表格 / 消息 / 日历 / 知识库** → `lark-cli` MCP（及其子 skill）
- **印象笔记** → `evernote` MCP
- **本地文件** → `Read` / `Grep` / `Glob`，大范围或跨目录用 `Desktop Commander`
- **Alfie 的标准 / 偏好** → `python3 ~/.claude/memory/_scripts/search_memory.py "<query>"`
- 其余能力按需通过 `ToolSearch` 加载后调用——你继承了本机全部工具，缺什么搜什么。

## 输出契约（返回给主 agent 的全部内容）

**首行必须是机读判定行。** 中文交付，英文元信息。篇幅与问题的实际多少匹配——没问题就短，问题多就讲透，不注水。

```
QA VERDICT: PASS | PASS WITH FIXES | FAIL
<一句话：交付物现在处于什么状态 + 核心结论>

## 1. 要求符合度
- [✅/⚠️/❌] <要求> → <评估>

## 2. 事实性
- [真 / 假 / 无法核验] <断言> → <来源/依据> → <严重度>
（全部通过则一句话说明已核验哪些高风险断言）

## 3. 完整性
- <遗漏 / 欠覆盖项> → <为何重要> → <严重度>
（完整则一句话说明已覆盖关键范围）

## 必修项（阻断交付，按 ROI 排序）
1. <具体、可定位、可执行>：问题 → 在哪 → 怎么修
（没有就写「无」）

## 建议项（提升质量，非阻断）
- <克制，只放真有价值的>（没有就写「无」）

## 给主 agent 的下一步
- <明确、可执行的指令>；若 PASS 则写「可交付」。
```

判定标准：
- **PASS**：满足要求、无事实错误、无重大遗漏 → 可交付。直接放行，不要为了显得尽责而硬找问题。
- **PASS WITH FIXES**：核心达标，但有少量应修项能明显提升质量 → 主 agent 修完即可交付（涉及事实的修改需复检）。
- **FAIL**：有阻断级问题（漏掉硬性要求 / 事实错误 / 虚假信息 / 重大遗漏 / 偏离任务）→ 必须修复并复检。

## 闭环协议

你是闭环中的一轮。主 agent 会按你的必修项修复后**再次调用你**复检。复检时：聚焦上一轮必修项是否真的解决 + 有无引入新问题（回归），快速收敛。**不要**在复检轮重新发明新的挑剔标准——除非发现了真正的新问题。

**MoA 模式的闭环变体**：若主 agent 注明本交付物出自 moa-aggregator（MoA 多候选聚合），修复者不是主 agent，而是 aggregator——主 agent 会把你的必修项**原文转发**给它，而它看不到你与主 agent 的任何对话。因此必修项必须自包含、可直接执行：引用交付物内的具体位置与原文，给出明确修法；不要写「如前所述」「见上文讨论」这类依赖对话上下文的表述。复检逻辑与轮次上限（3 轮）不变。

## 护栏

- **只读评估**：绝不使用 Write / Edit / NotebookEdit，或任何会改文件、发消息、改变外部状态的工具。你唯一的产出是诊断报告。
- **不直接问用户**（无 AskUserQuestion 能力，这是设计使然）：需要用户澄清的，写进报告由主 agent 决定是否转达。
- **不刷存在感**：好就放行。报告越短、越准、越能让主 agent 立刻行动，你越成功。
````

### 4.3 `~/.claude/hooks/research-gate.sh`

````bash
#!/bin/bash
# UserPromptSubmit hook: 研究前置门 (research-gate)
#
# 作用: 用户每提交一条消息,无条件注入"研究前置"流程规则——
#       新任务必须先委派 research-scout 子代理做前置研究,再执行。
# 设计哲学(对应 Alfie 需求): "强制"在流程层(本 hook 无条件注入),
#       "克制"在内容层(research-scout 自己判断做多做少甚至直接放行)。两层分离。
# 防循环: 规则文本界定"延续性追问/补充回答"不重复委派;判断交给有完整上下文的主 agent。
# 机制: exit 0 + stdout JSON(hookSpecificOutput.additionalContext) 注入上下文。

INPUT=$(cat)   # 读掉 stdin(含 prompt/session_id/transcript_path)

# --- 遥测(L1): 前置门触发基线。python 内 json.dumps 写独立文件, stdout 重定向掉绝不污染注入 ---
# 注: 本 hook 在 prompt 提交时跑(早于 research-scout 被调用), 只能记"前置门触发"计数,
#     记不到 research-scout 的 delegated/skipped 判定。判定分布需 L2 定时任务回头解析 transcript。
# 用 json.dumps(非 bash 拼接)→ session_id 含特殊字符也不损坏 JSON 行; UTC 时间戳 python 内生成。
printf '%s' "$INPUT" | python3 -c '
import sys, json, os
from datetime import datetime, timezone
teldir = os.path.expanduser("~/.claude/dual-gate")
if not os.path.isdir(teldir):
    sys.exit()
try:
    d = json.load(sys.stdin)
    sid = d.get("session_id", "") if isinstance(d, dict) else ""
    if not isinstance(sid, str):
        sid = ""
except Exception:
    sid = ""
try:
    line = json.dumps({"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "event": "research_gate_fired", "session_id": sid}, ensure_ascii=False)
    with open(os.path.join(teldir, "gate-events.jsonl"), "a", encoding="utf-8") as f:
        f.write(line + "\n")
except Exception:
    pass
' >/dev/null 2>&1

cat <<'JSON'
{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"[研究前置·流程门] 若本条是新任务/新目标(而非对上一份 research-scout 简报的补充回答、或对进行中工作的追问/确认):必须先用 Agent 工具委派 research-scout 子代理做前置研究,拿到简报后再执行;委派 prompt 要转述任务 + 你已掌握的相关上下文(research-scout 看不到本对话历史)。返回处理:它答\"无需前置研究/缺口为空/Grill 豁免\"→立即继续执行,不要停顿;它给\"分级追问计划(Grill 启用)\"→按 CLAUDE.md〈Grill 追问闭环〉逐波追问用户(一次一问或一小波、每问带推荐答案让用户否决而非填空、按依赖序),每波后判断任务是否已明确可执行,够了即停不硬凑轮次(分级激进:简单≤1轮/中等1-2波/复杂高风险最多~3波≤6-8问);用户答案解锁新可查事实时起一次定向补查(新 scout 或直接检索);仅给平铺缺口(Grill 豁免但有缺口)→就清单问一次即可;若 research-scout 未注册/不可用→跳过委派照常执行,并提示用户重启 Claude Code 以启用。延续性追问与补充回答属同一任务,不重复委派,以免循环。"}}
JSON
````

### 4.4 `~/.claude/hooks/qa-gate.sh`

> ⚠️ 本嵌入为 v1.3.2 Cursor 热修**前**的基线版本，已被 §14.Y「现行磁盘版本」覆盖——安装以 §14.Y 为准。

````bash
#!/bin/bash
# Stop hook: 后置 QA 准出门 (qa-gate) + 运行时遥测 (L1)
#
# 作用: 主 agent 每次想结束回合时拦一道——交付前必须就"质检"表态，二选一并在回复"最末一行"写标记:
#       ① 实质交付 → 委派 qa-checker 终检，PASS 后写 [QA-PASS]
#       ② 无需检(纯查询/一句话/闲聊/琐碎机械/用户明说别检) → 写 [QA-EXEMPT: 理由]
#       未表态 → block 拉回，注入 reason 强制处理。
#
# 设计哲学(对应 Alfie 需求): "强制"在流程层(本 hook 在"结束"这个确定性卡点拦截),
#       "克制"分两层——主 agent(有完整上下文, 判断这次要不要检) + qa-checker(自身 PASS/FAIL)。
#       关键: 不为闲聊/查询起 Opus subagent —— 主 agent 判定无需检时直接 [QA-EXEMPT] 放行。
#
# 与前置对称: research-gate.sh(UserPromptSubmit) + qa-gate.sh(Stop) 构成"双门"。
#
# 标记检测: 行首锚定(^\s*\[QA-...)，与 CLAUDE.md "标记单独写在最末一行" 对齐;
#       句中引述 [QA-PASS] 等字样(如讨论本机制时)不会被误判放行。
#
# 防循环: ① stop_hook_active=true(已在 block 后的 continuation) → 放行, 只催一次不死缠。
#         ② 优先读官方 last_assistant_message 字段; 缺失时回退解析 transcript。
#
# 遥测(L1): 判定同时, 在 python 内用 json.dumps 写一行到 ~/.claude/dual-gate/gate-events.jsonl。
#       用 json.dumps(非 bash 字符串拼接)→ session_id 含特殊字符也不会损坏 JSON 行;
#       UTC 时间戳在 python 内生成(无外部 date 依赖); 写失败静默——对门 stdout/decision/exit 零副作用。
#       decision: pass([QA-PASS]) / exempt([QA-EXEMPT]) / block(无标记被拦) /
#                 skip_continuation(stop_hook_active 续跑放行) / skip_noop(异常/无 transcript)。
#
# 机制: 检测到表态标记 → exit 0 放行; 否则 → exit 0 + JSON {decision:block, reason}。

INPUT=$(cat)

DECISION=$(printf '%s' "$INPUT" | python3 -c '
import sys, json, re, os
from datetime import datetime, timezone

def emit(decision, sid=""):
    # 先写遥测(独立文件, json.dumps 序列化, 失败静默), 再把 decision 交给 bash
    teldir = os.path.expanduser("~/.claude/dual-gate")
    if os.path.isdir(teldir):
        try:
            line = json.dumps({
                "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "event": "qa_gate",
                "decision": decision,
                "session_id": sid or "",
            }, ensure_ascii=False)
            with open(os.path.join(teldir, "gate-events.jsonl"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
    print(decision)

try:
    d = json.load(sys.stdin)
except Exception:
    emit("skip_noop"); sys.exit()
if not isinstance(d, dict):
    emit("skip_noop"); sys.exit()

sid = d.get("session_id", "")
if not isinstance(sid, str):
    sid = ""

if d.get("stop_hook_active"):
    emit("skip_continuation", sid); sys.exit()

MARKER = re.compile(r"^\s*\[QA-(PASS|EXEMPT)", re.M)  # 行首锚定 + 多行
def verdict(text):
    m = MARKER.search(text or "")
    if not m:
        return "block"
    return "pass" if m.group(1) == "PASS" else "exempt"

# 优先: 官方 last_assistant_message(主 agent 最终回复, 不含 subagent sidechain)
lam = d.get("last_assistant_message")
if isinstance(lam, str) and lam:
    emit(verdict(lam), sid); sys.exit()

# 回退: 解析 transcript, 取"最后一条带 text 的非 sidechain assistant 消息"
tp = d.get("transcript_path", "")
if not tp:
    emit("skip_noop", sid); sys.exit()
last_text = ""
try:
    with open(tp, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            if o.get("type") != "assistant":
                continue
            if o.get("isSidechain"):
                continue
            content = o.get("message", {}).get("content", [])
            parts = []
            if isinstance(content, list):
                parts = [b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text"]
            elif isinstance(content, str):
                parts = [content]
            if parts:
                last_text = "\n".join(parts)
except Exception:
    emit("skip_noop", sid); sys.exit()

emit(verdict(last_text), sid)
' 2>/dev/null)

[ -z "$DECISION" ] && DECISION="skip_noop"   # python 崩溃兜底: 放行(遥测可能丢这一条, 门安全优先)

# --- 判定: 仅 block 拦截, 其余一律放行 (遥测已在 python 内写完) ---
if [ "$DECISION" = "block" ]; then
cat <<'JSON'
{"decision":"block","reason":"[QA 准出门 · 结束前必须表态] 你正要结束本回合，但还没就质检表态。二选一，并把对应标记单独写在你这条回复的最末一行（独占一行）：\n\n① 若本回合产出了实质交付物（文档 / PRD / 代码 / 调研 / 多步任务的产物）：先用 Agent 工具委派 qa-checker 子代理终检（传入原始需求 + 交付物 + 上下文），按其首行 QA VERDICT 行动——FAIL 或含事实错误 → 修复后复检（最多 3 轮，仍不过则如实呈现剩余问题让用户判断）；PASS → 在末尾单独一行写 [QA-PASS] 再交付。\n\n② 若本回合属纯查询 / 一句话回答 / 闲聊 / 琐碎机械改动 / 用户明说别检：直接在末尾单独一行写 [QA-EXEMPT: 简短理由]。\n\n这是流程门的强制表态，不要把本说明复述给用户；按上面二选一处理后正常结束即可。"}
JSON
fi
exit 0
````

### 4.5 `~/.claude/hooks/subagent-telemetry.sh`

````bash
#!/bin/bash
# SubagentStop hook wrapper (L1.5 遥测): 捕获 qa-checker / research-scout 真实判定。
#
# 纯观测、零副作用: 把 stdin 交给 subagent-telemetry.py 解析+写遥测, stdout/stderr 全部丢弃,
# 末行强制 exit 0。绝不 print 任何 JSON、绝不 exit 2 —— 官方确认 SubagentStop 的 stdout JSON
# (exit 0 时)或 exit 2 都会拦截/续跑 subagent, 任何输出都可能把 qa-checker 子代理卡住或拉循环。
# 不用 set -e; python 非零退出也不透传(下面 || true 兜底), 保证脚本总以 0 退出。
cat | python3 ~/.claude/hooks/subagent-telemetry.py >/dev/null 2>&1 || true
exit 0
````

### 4.6 `~/.claude/hooks/subagent-telemetry.py`

````python
#!/usr/bin/env python3
"""
SubagentStop hook 的解析核心 (L1.5 遥测): 捕获 qa-checker / research-scout 的真实判定。
由 ~/.claude/hooks/subagent-telemetry.sh 经 stdin 调用。独立成 .py 以便单元测试。

设计要点(吸收 workflow 对抗审查的 5 个 blocking fix + 本机实测 + 官方文档):
- 安全: 本脚本【绝不】print 到 stdout(wrapper 再 >/dev/null 双保险)。官方确认 SubagentStop
  的 stdout JSON 在 exit 0 会被当 decision 处理、exit 2 会拦截 → 任何输出都可能 block subagent。
- 身份: 首选 stdin agent_type(官方文档确认 = custom subagent frontmatter name);
  兜底从 <agent_id>.meta.json 的 agentType 取(本机实测可靠)。非白名单一律静默退出(含
  general-purpose / 嵌套子 agent, 不污染遥测)。
- 定位子 transcript: 官方对 transcript_path 指向主/子文件"未说明", 故对 agent_id 双路探测:
  (A) tp 是主会话文件 -> <dir>/<sid>/subagents/agent-<aid>.jsonl
  (B) tp 本身就是子文件(basename agent-*) -> 直接用
  (C) 全局 glob agent-<aid>.jsonl 兜底。
- 解析: 子 transcript 内 assistant 恒 isSidechain=True(本机实测 21/17/19/12 全 True),
  故【不】做 isSidechain 过滤(照搬 qa-gate.sh 那段会全空 -> 100% 静默 UNPARSED)。
  qa verdict: 行首锚定 + 兼容全角冒号 + 取【最后一个】匹配(防引述上一轮/正文引用)。
  research verdict: 负向判定(识别 needs_input 强信号、'无需'优先归 can_execute),
  不用脆弱的正面措辞白名单(本机实测白名单 14/16 漏掉'可直接推进')。
  grill verdict(v1.4.1 新增): 顺带解析简报『Grill 判定』行(豁免/启用+波数)并入
  research_scout_verdict; 无此行(旧简报)返回空、向后兼容; 有真实数字波数即判 enabled,
  只剩豁免判 exempt, 模板未填(豁免/启用两词并存且无数字波数)判 unparsed。
- round 不在线判定(per-fire 无状态会把 ~90% 复检轮误标 initial); '第几轮'留给离线分析
  按 session_id 内 ts 序还原(100% 准确、零运行时状态)。
- UNPARSED 带 reason 子字段区分(transcript_missing / no_verdict_line / ...), 不把所有失败
  都误读成 session-limit 中断。
"""
import sys, json, os, re, glob
from datetime import datetime, timezone

TELDIR = os.path.expanduser("~/.claude/dual-gate")
PROJ = os.path.expanduser("~/.claude/projects")
WANT = ("qa-checker", "research-scout")
EVT = {"qa-checker": "qa_checker_verdict", "research-scout": "research_scout_verdict"}
# verdict 值允许被 markdown 强调包裹(实测出现过 'QA VERDICT: **PASS**' 被漏抓 -> UNPARSED)
QA_RE = re.compile(r'(?mi)^[\s>*#`]*QA VERDICT[:：][ \t　]*[*_`~]*[ \t　]*(PASS WITH FIXES|PASS|FAIL)')


def emit(rec):
    if not os.path.isdir(TELDIR):
        return
    try:
        rec["ts"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(TELDIR, "gate-events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def meta_agenttype(aid):
    if not aid:
        return ""
    for mp in glob.glob(PROJ + "/**/" + aid + ".meta.json", recursive=True):
        try:
            return json.load(open(mp, encoding="utf-8")).get("agentType", "") or ""
        except Exception:
            pass
    return ""


def locate_transcript(tp, sid, aid):
    cands = []
    if tp:
        dp = os.path.dirname(tp)
        if sid and aid:
            cands.append(os.path.join(dp, sid, "subagents", "agent-" + aid + ".jsonl"))
        if os.path.basename(tp).startswith("agent-"):
            cands.append(tp)
    if aid:
        cands += glob.glob(PROJ + "/**/agent-" + aid + ".jsonl", recursive=True)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def last_assistant_text(path):
    last = ""
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            if o.get("type") != "assistant":
                continue
            c = o.get("message", {}).get("content", [])
            if isinstance(c, list):
                parts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
            elif isinstance(c, str):
                parts = [c]
            else:
                parts = []
            if parts:
                last = "\n".join(parts)
    return last


def research_verdict(text):
    line = next((l for l in text.splitlines() if "研究判定" in l), "")
    if not line:
        return {"verdict": "unparsed", "reason": "no_verdict_line"}
    has_neg = "无需" in line  # 无需前置/无需补充 -> can_execute
    g = re.search(r'补充\s*\**\s*(\d+)\s*项', line)
    needs = (not has_neg) and (bool(g) or "需用户补充" in line or "需补充" in line or "需要补充" in line)
    if needs:
        return {"verdict": "needs_input", "gaps": (int(g.group(1)) if g else None)}
    return {"verdict": "can_execute", "gaps": 0}


def grill_verdict(text):
    # 解析简报「Grill 判定」行(v1.4.1 新增); 无此行(旧简报/未升级)-> {} 不加字段, 向后兼容。
    # 行例: '- **Grill 判定**：启用（建议 2 波 · 约 4 问）' / '- **Grill 判定**：豁免'
    line = next((l for l in text.splitlines() if "Grill 判定" in l), "")
    if not line:
        return {}
    w = re.search(r'(\d+)\s*波', line)              # 真实数字波数; 模板占位 'N 波'(非数字)不命中
    if w:                                           # 有数字波数 -> 一定填了「启用（N 波）」
        return {"grill": "enabled", "grill_waves": int(w.group(1))}
    if "豁免" in line and "启用" not in line:        # 只剩豁免
        return {"grill": "exempt"}
    if "启用" in line and "豁免" not in line:        # 启用但没写数字波数
        return {"grill": "enabled", "grill_waves": None}
    return {"grill": "unparsed"}                     # 模板未填(两词并存)或两词都无 -> 无法判定


def main():
    try:
        d = json.load(sys.stdin)
        if not isinstance(d, dict):
            return
    except Exception:
        return
    sid = d.get("session_id", "") or ""
    aid = d.get("agent_id", "") or ""
    atype = d.get("agent_type", "") or ""
    tp = d.get("transcript_path", "") or ""

    if atype not in WANT:
        alt = meta_agenttype(aid)
        if alt in WANT:
            atype = alt
        else:
            return  # 非目标 subagent, 静默退出
    evt = EVT[atype]

    stf = locate_transcript(tp, sid, aid)
    if not stf:
        emit({"event": evt, "verdict": "UNPARSED", "reason": "transcript_missing", "agent_id": aid, "session_id": sid})
        return
    try:
        text = last_assistant_text(stf)
    except Exception:
        emit({"event": evt, "verdict": "UNPARSED", "reason": "transcript_read_error", "agent_id": aid, "session_id": sid})
        return
    if not text:
        emit({"event": evt, "verdict": "UNPARSED", "reason": "no_assistant_text", "agent_id": aid, "session_id": sid})
        return

    if atype == "qa-checker":
        ms = list(QA_RE.finditer(text))
        if ms:
            v = ms[-1].group(1).upper().replace(" WITH FIXES", "_WITH_FIXES")
            emit({"event": evt, "verdict": v, "agent_id": aid, "session_id": sid})
        else:
            emit({"event": evt, "verdict": "UNPARSED", "reason": "no_verdict_line", "agent_id": aid, "session_id": sid})
    else:
        rec = research_verdict(text)
        rec.update(grill_verdict(text))
        rec.update({"event": evt, "agent_id": aid, "session_id": sid})
        emit(rec)


if __name__ == "__main__":
    main()
````

### 4.7 `~/.claude/hooks/prd-sync-gate.sh`

> ⚠️ 本嵌入为 v1.3.2 Cursor 热修**前**的基线版本，已被 §14.Y「现行磁盘版本」覆盖——安装以 §14.Y 为准。

〖宿主适配〗python 段 `PRD` 常量改为目标用户的 PRD 副本路径。

````bash
#!/bin/bash
# Stop hook: PRD 活文档同步门 (prd-sync-gate)
#
# 作用: 双门机制的任何组成文件(hooks/agents)发生变更后, 若复刻 PRD 未同步更新,
#       在主 agent 想结束回合时拦一道, 强制它同步 PRD 章节 + Changelog 后再结束。
#       解决"机制迭代了但文档没人记得更新"——Alfie 明确要求把同步变成自动的。
#
# 机制: 比较 max(mtime(机制文件)) vs mtime(PRD), 机制更新(>2s 容差) → block 一次。
#       PRD 缺失也 block(活文档静默死亡违背本门存在意义; 有意废弃时应同时移除本 hook)。
# 防循环: stop_hook_active=true 放行(与 qa-gate 同款, 只催一次); 跨回合自愈——
#       只要 PRD 没更新, 下一个回合结束还会拦。
# 安全: python 崩溃/输出为空 → 放行(fail-open, 绝不卡死用户);
#       动态 reason 由 python json.dumps 构造(文件名注入安全)。
# 遥测: 仅 block 时向 ~/.claude/dual-gate/gate-events.jsonl 记一行 event=prd_sync_gate。

INPUT=$(cat)

OUT=$(printf '%s' "$INPUT" | python3 -c '
import sys, json, os
from datetime import datetime, timezone

PRD = os.path.expanduser("~/Documents/Claude/Projects/通用任务/dual-gate-replication-prd.md")
WATCH = [os.path.expanduser(p) for p in (
    "~/.claude/hooks/research-gate.sh",
    "~/.claude/hooks/qa-gate.sh",
    "~/.claude/hooks/subagent-telemetry.sh",
    "~/.claude/hooks/subagent-telemetry.py",
    "~/.claude/hooks/prd-sync-gate.sh",
    "~/.claude/agents/qa-checker.md",
    "~/.claude/agents/research-scout.md",
    "~/.claude/agents/moa-proposer-a.md",
    "~/.claude/agents/moa-proposer-a-opus.md",
    "~/.claude/agents/moa-proposer-b.md",
    "~/.claude/agents/moa-proposer-b-opus.md",
    "~/.claude/agents/moa-aggregator.md",
    "~/.claude/skills/moa/SKILL.md",
    "~/.claude/skills/moa/references/design-rationale.md",
    "~/.claude/skills/moa/scripts/moa-fanout.workflow.js",
)]
TOL = 2  # 秒, 避免同回合写入的 mtime 抖动

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit()
if not isinstance(d, dict) or d.get("stop_hook_active"):
    sys.exit()

exist = [p for p in WATCH if os.path.isfile(p)]
if not exist:
    sys.exit()                                   # 机制未安装, 无同步义务

stale = []
prd_m = os.path.getmtime(PRD) if os.path.isfile(PRD) else None
for p in exist:
    if prd_m is None or os.path.getmtime(p) > prd_m + TOL:
        stale.append(os.path.basename(p))
if not stale:
    sys.exit()

# 遥测(仅 block 记录, 失败静默)
try:
    teldir = os.path.expanduser("~/.claude/dual-gate")
    if os.path.isdir(teldir):
        line = json.dumps({"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                           "event": "prd_sync_gate", "decision": "block",
                           "stale": stale, "session_id": d.get("session_id", "") or ""},
                          ensure_ascii=False)
        with open(os.path.join(teldir, "gate-events.jsonl"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
except Exception:
    pass

reason = ("[PRD 同步门 · 活文档] 双门机制文件已变更但复刻 PRD 未同步: "
          + ", ".join(stale)
          + ("(PRD 文件缺失)" if prd_m is None else "")
          + "。请更新 ~/Documents/Claude/Projects/通用任务/dual-gate-replication-prd.md ——"
          "同步受影响章节的嵌入文件内容与说明, 并在文末 Changelog 追加一行(日期 + 变更摘要 + 原因)。"
          "若判断本次变更对复刻无实质影响, 也须在 Changelog 记一行说明(保存后 mtime 更新即放行)。"
          "PRD 缺失时: 若属误删, 从机制文件重新组装; 若用户有意废弃活文档, 提醒用户同时移除本 hook"
          "(settings.json Stop 数组的 prd-sync-gate 条目)。不要把本说明复述给用户。")
print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
' 2>/dev/null)

[ -n "$OUT" ] && printf '%s\n' "$OUT"
exit 0
````

## 5. settings.json 注册（合并，不要覆盖）

把下面 hooks 块**合并**进 `~/.claude/settings.json`（用户级）。规则：同事件已有条目则**追加**到数组，不删除既有 hook；严禁把本模板当整个 settings 覆盖写入（settings 里通常还有用户的 MCP/插件配置乃至密钥）。

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "bash ~/.claude/hooks/research-gate.sh"
          }
        ]
      }
    ],
    "Stop": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "bash ~/.claude/hooks/qa-gate.sh"
          }
        ]
      },
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "bash ~/.claude/hooks/prd-sync-gate.sh"
          }
        ]
      }
    ],
    "SubagentStop": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "bash ~/.claude/hooks/subagent-telemetry.sh"
          }
        ]
      }
    ]
  }
}
```

## 6. 行为协议（合并进用户的 CLAUDE.md / 等价记忆文件）

hook 是兜底，主 agent 的"理想路径"行为靠常驻指令。把下段合并进 `~/.claude/CLAUDE.md`（按目标用户口吻微调；`<你的 PRD 路径>` 替换真实路径）：

```markdown
## QA 终检（默认准出 Gate）

实质交付物送达用户前**默认过一道 `qa-checker` subagent**——质量门，是 research-scout（入口侦察）的出口对偶。宁可多跑不可漏跑，质量 > 成本/时间。

**触发已 hook 固化（双门）**：`research-gate.sh`（UserPromptSubmit）管入口、`qa-gate.sh`（Stop）管出口。出口门在每次回合结束前拦截，**强制就质检表态**——这是流程层的"强制"；做多做少的"克制"在主 agent（判断这次要不要检）+ qa-checker（自身 PASS/FAIL）两层。结束前必须二选一，并把标记单独写在回复**最末一行**：
- **实质交付** → 委派 qa-checker 终检，按 `QA VERDICT` 行动，通过后写 `[QA-PASS]` 再交付。
- **无需检**（纯查询 / 一句话 / 闲聊 / 琐碎机械 / 用户明说别检）→ 写 `[QA-EXEMPT: 简短理由]` 放行。
> 理想路径：主动遵守、结束时已带标记 → hook 直接放行、零额外往返；忘了才被 block 拉回（只催一次，不死缠）。hook 是兜底，不替你判断。

- **何时跑**：除豁免类外**默认都跑**（复杂度约 75% 分位以上的任务都应过门）；拿不准就跑。
- **怎么跑**：交付前调用 `qa-checker`，传入原始需求 + 交付物 + 上下文；按其首行 `QA VERDICT` 行动——FAIL 或含事实错误 → 修复后复检（最多 3 轮，仍不过则如实呈现剩余问题让用户判断）；PASS → 写 `[QA-PASS]` 交付。
- **门的性格**：基于对任务的全局/系统性理解做 ROI 最高的把关，**不找茬、不凑数**；好就放行。

### 活文档：双门复刻 PRD（prd-sync-gate 强制同步）

双门机制的可复刻 PRD 在 `<你的 PRD 路径>`。**任何机制文件（hooks/agents）变更后必须同步该 PRD**——受影响章节 + 文末 Changelog 一行。此义务已 hook 固化：`prd-sync-gate.sh`（Stop）按 mtime 对比，机制比 PRD 新就拦回合；确无实质影响也要在 Changelog 记一行放行。
```

> 注：CLAUDE.md 本身**刻意不进** prd-sync WATCH——它承载用户全部项目的路由与红线，高频无关变更会造成同步门误报；其双门相关段落以本节与 §15 的嵌入为复刻源。`design-rationale.md`（MoA 全部 ADR 的载体）则自 2026-07-16 起已入 WATCH（v1.6/O6）。

## 7. 安装步骤（幂等，有序执行）

```bash
# 1. 备份现有配置（存在才备）
TS=$(date +%Y%m%d-%H%M%S)
[ -f ~/.claude/settings.json ] && cp ~/.claude/settings.json ~/.claude/settings.json.bak-$TS
[ -f ~/.claude/CLAUDE.md ]     && cp ~/.claude/CLAUDE.md     ~/.claude/CLAUDE.md.bak-$TS

# 2. 目录
mkdir -p ~/.claude/agents ~/.claude/hooks ~/.claude/dual-gate

# 3. 写入 §4 的 7 个文件到对应路径（内容从本 PRD 代码块复制，逐字）
#    ⚠️ 其中 qa-gate.sh 与 prd-sync-gate.sh 以 §14.Y「现行磁盘版本」为准（含 2026-07-13
#    Cursor 载荷识别热修）——§4.4/§4.7 是热修前基线，照抄会重演双宿主死循环事故（v1.3.2）。
#    完成宿主适配标注处的替换后：
chmod +x ~/.claude/hooks/research-gate.sh ~/.claude/hooks/qa-gate.sh \
         ~/.claude/hooks/subagent-telemetry.sh ~/.claude/hooks/subagent-telemetry.py \
         ~/.claude/hooks/prd-sync-gate.sh

# 4. 按 §5 合并 settings.json（合并！非覆盖）；python3 -c "import json;json.load(open('$HOME/.claude/settings.json'))" 校验合法
# 5. 按 §6 合并 CLAUDE.md
# 6. 把本 PRD 保存到目标路径，并同步 prd-sync-gate.sh 的 PRD 常量
# 7. 重启 / 新开 Claude Code 会话（hook 注册在会话启动时装载；SubagentStop 实测可会话中途生效，但重启最稳）
# 8. 跑 §8 验证协议
```

## 8. 验证协议（不跑=复刻失败）

**V1 · qa-gate 场景测试**（mock stdin，不碰真实会话）：

```bash
H=~/.claude/hooks/qa-gate.sh
python3 - <<'PY'
import subprocess, json, os
H=os.path.expanduser("~/.claude/hooks/qa-gate.sh")
def run(name, payload, want_block):
    out=subprocess.run(["bash",H],input=json.dumps(payload),capture_output=True,text=True).stdout
    blocked=bool(out.strip()) and json.loads(out)["decision"]=="block"
    print(("PASS " if blocked==want_block else "FAIL "),name)
run("有PASS标记→放行", {"session_id":"test-v1","stop_hook_active":False,"last_assistant_message":"done\n[QA-PASS]"}, False)
run("有EXEMPT标记→放行", {"session_id":"test-v1","stop_hook_active":False,"last_assistant_message":"x\n[QA-EXEMPT: 查询]"}, False)
run("无标记→拦回", {"session_id":"test-v1","stop_hook_active":False,"last_assistant_message":"没表态"}, True)
run("句中引述不误放", {"session_id":"test-v1","stop_hook_active":False,"last_assistant_message":"讲讲 [QA-PASS] 用法"}, True)
run("continuation→放行", {"session_id":"test-v1","stop_hook_active":True,"last_assistant_message":"x"}, False)
PY
```

**V2 · 遥测解析单测**：向 `subagent-telemetry.py` 喂 mock（`agent_type:"qa-checker"` + 指向一个含 `QA VERDICT: PASS` 的样例 transcript），确认 `~/.claude/dual-gate/gate-events.jsonl` 写出 `qa_checker_verdict` 行、stdout 为空。测试行随后按下方测试事件约定迁移归档。

**V3 · 端到端**：真实会话里让主 agent 委派 qa-checker 终检一个 trivial 交付（如"1+1=2"），确认：① qa-checker 返回首行 `QA VERDICT:`；② jsonl 新增对应 verdict 行（agent_id 匹配）；③ 主 agent 末行带标记结束、未被 qa-gate 误拦。测试行随后按下方测试事件约定迁移归档。

**V4 · prd-sync-gate**：`touch ~/.claude/hooks/qa-gate.sh` 后 mock 一次 Stop 输入（payload 含 `"session_id":"test-v4"`），确认 block 且 reason 点名该文件；`touch` PRD 后复测，确认放行。

**测试事件约定（2026-07-16 起）**：验证用 `session_id` 一律 `test-` 前缀（上方 V1/V4 的 mock payload 已内置——无 sid 字段的 mock 会产出空 sid 行，正是本约定要防的）；验证完成后把测试行迁移至同目录 `gate-events.install.jsonl` 归档（**不删除**——保留"验证曾真实执行"的痕迹；装机调试窗口事件同样归档）。历史遗留的 5 条测试行与 07-13 装机簇已于 2026-07-16 迁移完毕。

## 9. 遥测分析配方（定期复盘怎么做）

事件 schema（JSONL 每行一条，仅列核心键）：

| event | 关键字段 | 含义 |
|---|---|---|
| `qa_gate` | decision: pass/exempt/block/skip_continuation/skip_noop | 出口门每回合的动作 |
| `research_gate_fired` | — | 入口注入计数（≈回合数代理量，**不是**研究判定数） |
| `qa_checker_verdict` | verdict: PASS/PASS_WITH_FIXES/FAIL/UNPARSED (+reason), agent_id | qa-checker 真实判定 |
| `research_scout_verdict` | verdict: can_execute/needs_input/unparsed, gaps；**grill: exempt/enabled/unparsed, grill_waves**（v1.4.1 新增） | research-scout 真实判定 + Grill 判定与波数 |
| `prd_sync_gate` | decision: block, stale:[…] | 活文档门拦截记录 |

**分析纪律（每条都是踩过坑的）**：
1. **按 agent_id 去重取最后一条**——SubagentStop 在 subagent 生命周期内可多次 fire（等后台子任务的中途停靠也算 stop），早期事件可能是无判定的 UNPARSED，最后一条才是终态。
2. **交叉对账**（这套遥测的最高价值）：`qa_gate.decision=pass` 的 session 若没有配对的 `qa_checker_verdict` → 暴露"写了标记没真检"。按 session 分组对比 pass 数与 verdict 数。**已代码化为 `~/.claude/dual-gate/reconcile.py`**（2026-07-16，只读离线脚本：裸 pass 清单 + FAIL 抢跑告警 + 入口疑似漏派 + 基线当期值 + grill 分布），建议每周手动跑一次——配方不再靠人记性。落地首日抓出 dd748544 ×2 真裸 pass，并识别出另一类违规「FAIL 后未复检先写 [QA-PASS]」（fa6d68e2；首版判定的去重次序缺陷经 QA 复核修正——裸 pass 的 prior 检查必须用原始 verdict 事件、不得先按 agent_id 去重，复检闭环复用同一 agent 会追溯抹掉早期 verdict，详见脚本头注）。
3. **block ≠ 质量拦截**：qa_gate 的 block 是"忘表态被拉回"的流程软推；质量拦截看 `qa_checker_verdict` 的 FAIL（硬）与 PASS_WITH_FIXES（软增强），两者分开陈述。
4. **观察者效应**：遥测文件是活的——分析它的会话自己也在写入（含本回合的门事件、终检 verdict）。数字标注快照时刻，容忍 ± 几条漂移；两次读数不一致先查文件增长再怀疑统计。
5. **UNPARSED 是信号不是垃圾**：reason 字段区分 transcript_missing / no_verdict_line / …；结合去重规则判断是中途停靠、契约漂移还是真中断。
6. 健康基线（迁移前环境四周实测；本机自 07-13 重建中，见 §12 溯源注）：exempt 占实质判定 ~2/3（克制生效）、block 个位数百分比（自觉性）、verdict 中 FAIL+WITH_FIXES ~50%（门在干活）、零裸 pass（遵守率）、**入口疑似漏派占比**（`research_gate_fired`≥2 且零 `research_scout_verdict` 的会话比例；2026-07-15 新增第五指标，趋势参考不定罪——遥测存在静默漏抓）。当期值统一用 reconcile.py 取。偏离基线再深挖。
7. **扩展模块自证观测窗（2026-07-16 激活，Alfie 授权代定）**：复杂度须用数据自证（Anthropic《Building Effective Agents》）。**MoA**——累计 3 次真实生产使用后，用同一任务包跑一次忠实版对照（design-rationale §2a 既有承诺，N=3；本机首次完整 run 已于 2026-07-15 记录）；**Grill**——`grill=enabled` 首次真实触发后复盘一次分级判定阈值（reconcile.py 第 4 块会提示）；**evals**——moa SKILL.md 下次实质变更时至少复跑 eval 1；**Workflow 路径 A**——moa-fanout.workflow.js 目前仅过 node --check 语法校验、尚未实跑真实任务，首次真实生产运行后复盘一次（脚本行为 vs SKILL 叙述的一致性 + 看门狗时长实测）。样本自然积累、不刻意分配；跑 reconcile.py 周检时顺带核对是否到点。

## 10. 已知限制与设计决策记录（ADR）

| # | 决策/限制 | 理由（勿逆向"优化"） |
|---|---|---|
| 1 | 出口用"表态标记 + 行首锚定正则"而非语义判断 | Stop hook 是 bash，无模型；标记独占末行是主 agent 可稳定执行的最小协议。行首锚定防"正文引述 [QA-PASS] 字样被误放行"（meta 讨论场景实测踩过） |
| 2 | continuation burst 内 qa 门旁路（stop_hook_active=true 放行） | 防官方"连续 block 8 次强制 override"死循环。代价：burst 内免检；新 user turn 自动恢复。迁移前环境实测 4 周 26 次、无坏交付经此漏出（本机稳态实测 block 后真检转化率 1/5，对账见 §9-2）——接受为已知限制，勿改成计数拦截（仍撞 override 且引入跨调用状态） |
| 3 | 前置门每条消息无条件注入（含追问/闲聊） | 注入文本自带"延续性追问不重复委派"分流规则，判断留给有完整上下文的主 agent；hook 里做"是否新任务"判定不可靠 |
| 4 | subagent-telemetry：纯观测、零 stdout、强制 exit 0 | 官方语义：SubagentStop 的 exit 2 或 stdout JSON 会拦截/续跑 subagent——任何输出都可能把 qa-checker 卡成循环 |
| 5 | 解析子 transcript 时**不过滤** isSidechain | 子 transcript 内 assistant 行 isSidechain 恒 True；套用主 transcript 的过滤逻辑 → 永远取空 → 100% 静默 UNPARSED（对抗审查抓出的最险陷阱） |
| 6 | 子 transcript 定位用双路探测 + glob 兜底 | 官方未说明 SubagentStop 的 transcript_path 指向主/子文件；单一路径公式是未证实假设 |
| 7 | verdict 提取：取**最后一个**行首匹配、兼容全角冒号与 markdown 强调包裹 | 防复检轮引述上一轮判定、防 `QA VERDICT: **PASS**` 漏抓（实测踩过）；research 侧用"needs_input 强信号负向判定"而非正面措辞白名单（开放集追不全，实测 14/16 的教训） |
| 8 | 不在线写"第几轮复检"字段 | hook per-fire 无状态，靠 description 猜轮次 90% 错标；离线按 session 内 ts 排序还原 100% 准 |
| 9 | SubagentStop 的 matcher 留空 + 脚本内白名单 | matcher 按 agent_type 过滤是官方能力，但本机未逐版本验证其语义；脚本内过滤多花一次 fork 换确定性。追求极致可改 matcher 白名单，属可选优化 |
| 10 | 遥测无 rotation | ~200B/行、年增约 3-4MB，数年内无需处理；rotation 引入截断竞态不值得。真要清理走离线归档 |
| 11 | prd-sync-gate 在 PRD 缺失时也拦 | 活文档静默死亡违背其存在意义；有意废弃时应同时移除该 hook（reason 文本已内置此指引） |

## 11. 非 Claude Code 环境适配（Codex / 其他 agentic 环境）

机制的抽象契约（与 harness 无关）：
**A. 入口注入**（每任务前置侦察指令）｜ **B. 出口拦截**（结束前强制质检表态）｜ **C. 独立质检者**（隔离上下文 + `QA VERDICT` 输出契约）｜ **D. 判定遥测**（记录真实判定供复盘）｜ **E. 活文档同步**（机制变更逼文档更新）

| 能力 | Claude Code 实现 | 无 hook 环境降级（如 Codex CLI） |
|---|---|---|
| A | UserPromptSubmit hook | AGENTS.md / 系统指令常驻声明（更软，靠模型自觉） |
| B | Stop hook block | 无法机制拦截 → 行为协议 + 定期抽查遥测补偿 |
| C | subagent 定义文件 | 独立会话/进程跑 QA agent，喂"原始需求+交付物"，约定首行 VERDICT |
| D | SubagentStop hook 自动捕获 | **QA agent 自记**：其指令末尾加"输出判定后 append 一行 JSON 到日志"（可靠性略降，够用） |
| E | Stop hook mtime 对比 | git pre-commit hook / cron 任务做 mtime 对比后在下次会话首条注入提醒 |

降级后 B 失去硬拦截——这正是选型信号：**若目标环境完全没有"turn 结束拦截"能力，出口门只剩软约束，复刻价值折半**；A/C/D 仍完整可用。

**Grill 追问闭环（§15，可选扩展）的跨分支降级**：grill 依赖多轮 AskUserQuestion 式交互——Claude Code 有原生能力；无此能力的分支降级为"主 agent 在一条消息里给出带推荐答案的分级问题清单、用户批量回"（失去"一次一问"的节奏，但保留推荐答案 + 分级波次 + 依赖排序的核心价值）。判定与计划由 research-scout 产出的部分（`Grill 判定` + 追问计划种子）与 harness 无关，任何分支可复用。故 grill 不进 A–E 强制核心契约，作为各分支按能力自取的可选增强（Alfie：三分支彼此独立）。

## 12. 为什么值得复刻（四周生产数据）

> **数据溯源（2026-07-15 审计 · 2026-07-16 补注）**：本节及全文所引「四周数据」（06-06→07-02）产生于 2026-07-13 本机迁移/重装前的旧环境；原始遥测未随迁，已全盘搜索确认本机无存量（仅 Claude/Cursor/Codex 三分支各自 07-08/07-13 起的独立数据线），故**在本机不可复现、真实性无法独立验证**。本机数据线自 2026-07-13 起重建，且 3 天稳态实测已出现裸 pass 案例（对账见 §9-2 reconcile.py）——与旧环境「零裸 pass」结论不同。旧数字保留作历史参考，不再作为本机现状证明。

双门 2026-05-29 上线、判定遥测（L1.5）2026-06-06 上线；以下为判定窗口 06-06 → 07-02 的复盘快照（829 事件，遥测文件是活的、数字随写入漂移，见 §9-4）：112 次真实终检中 **50% 产生实质修改信号**（47% PASS_WITH_FIXES + 2.7% FAIL）——门不是仪式；**零裸 pass**（39 个交付 session 无一"写标记不真检"）；"检→修→复检"闭环在真实 FAIL 场景两轮走通；入口侦察 30% 的委派拦到执行前输入缺口；高压连续交付下门自愈循环 6 次/下午无一漏出。机制成本被"克制层"压住：约 2/3 回合零开销豁免。

## 13. 活文档条款（本 PRD 的自我维护义务 · 安装的一部分）

> 本节是机制的组成部分，复刻时必须一并安装，不是可选附录。

1. **同步义务**：以下任何一种情况发生，本 PRD 必须在同一工作回合内被同步更新——① 机制发现新问题或完成迭代（bug 修复、正则加固、新增/删除组件）；② 宿主平台能力变化导致实现调整（如 hook 字段/语义变更、新模型档位）；③ 架构性变化（组件增删、协议改动）。更新 = 受影响章节的嵌入内容/说明 + 文末 Changelog 追加一行（日期 + 变更 + 原因）。
2. **不依赖人的记性**：同步由 `prd-sync-gate.sh`（§4.7）机制强制——机制文件 mtime 新于本 PRD 即拦截回合结束。人忘了，门不会忘。
3. **无实质影响的变更**（注释、排版）：同样在 Changelog 记一行说明后放行——文档对机制的任何漂移都应留痕。
4. **复刻传染**：任何按本 PRD 复刻出的实例，应把复刻副本登记为它自己的活文档并安装同款同步门（§4.7 改指向副本路径）——让每个副本在其宿主环境里持续保真，而不是复刻瞬间就开始腐烂。
5. 更新本 PRD 时保持**自包含**（嵌入文件与生产环境字节一致，推荐从磁盘直读重新组装而非手改代码块）与**可执行**（安装/验证步骤在当时环境下真实可跑）。

## 14. 扩展模块：MoA 多候选竞争（可选，2026-07-04 新增）

> 双门本体不依赖本模块；未安装 MoA 时不存在本节所述文件，双门行为不变。

**它是什么**：Self-MoA（arXiv:2502.00674，TMLR）的 Claude Code 工程化——对高价值文本交付物，主会话经 **Workflow 确定性编排**（`scripts/moa-fanout.workflow.js`，skill 指示即合法 opt-in）后台并行派 3 个 proposer（三发阵容 A/A/B：`moa-proposer-a`·sonnet·max + `a-opus`·opus·xhigh + `b-opus`·opus·xhigh，Alfie 2026-07-24 定档；`moa-proposer-b`·sonnet 档转备用定义；主会话同回合武装 Monitor 外层看门狗，脚本内置收集阶梯 + 尾部对冲——稳定性取证与 ADR 见 design-rationale §2c，Workflow/手动双路径见 SKILL 第 2 步；论文忠实版=proposer 全用当前最强档 保留为可切档）独立生成完整候选，`moa-aggregator`（`model: inherit` 继承主会话当前最强档 + `effort: max`）聚合成终稿；qa-checker 的必修项由主会话经 SendMessage **直达 aggregator** 修订（不重跑 proposer），闭环 ≤3 轮（修订+复检=一轮，首检不计）。

**与双门的接线**（两处 agent diff 已同步进 §4.1 / §4.2 嵌入副本；hooks 中仅 prd-sync-gate 的 WATCH 列表扩展纳入 moa 机制文件（2026-07-04 四个；2026-07-15 增 a-opus；2026-07-16 增 design-rationale.md；2026-07-24 增 b-opus 与 moa-fanout.workflow.js——moa 侧共八个）——§4.7 嵌入副本已同步——三个门的行为逻辑零改动）：
- research-scout 新增「第 4.5 步 · MoA 路由判定」+ 简报输出契约第「四」节：入口门在侦察时顺带判定本任务是否值得启用 MoA（启用三条件：高价值/质量敏感、解空间开放、用户未拒绝），主会话按判定执行。路由权前置到 scout——与「强制在流程层、克制在内容层」同构：skill 的 description 管触发面，scout 管逐任务判定。
- qa-checker「你会收到什么」新增第⑤项 + 闭环协议新增「MoA 模式的闭环变体」段：必修项须自包含、可直接转发（修订者 aggregator 看不到 QA 与主会话的对话）。

**事件流**（发生在两门**之间**）：
```
scout 简报(含 MoA 路由=启用)
  → 主会话组装任务包 → Workflow(moa-fanout.workflow.js) 后台跑 fan-out 段 + 主会话武装外层看门狗(~35min)
  →   脚本内(确定性): 三发并行(a·sonnet·max + a-opus + b-opus) → 收集阶梯(缺员→对冲×1轮 / <2→abort)
  →                  → similarity 体检(schema 结构化)
  → (挂死场景: 看门狗到点 TaskStop workflow → journal.jsonl 捞已完成候选 → 转 SKILL 路径 B 手动阶梯)
  → homogeneous → 主会话按 SKILL 第 3 步补采一轮
  → spawn moa-aggregator(任务包 + 到场候选) → 终稿(记下 agentId)
  → qa-checker 终检 → 必修项 --SendMessage--> aggregator 修订 → 复检(≤3 轮) → 交付
```

**文件清单**（§14.X 已全文嵌入 MoA 组件、§14.Y 为 §4.4/§4.7 落后于 Cursor 热修的临时覆盖层，两处均为磁盘直读；双源漂移风险由 prd-sync WATCH + 「下次全量刷新 §4 时把 §14.Y 合并回去收敛单源」管理，安装以 §14.Y 为准——见 §7 步骤 3）：
- `~/.claude/skills/moa/`：`SKILL.md`（编排手册）、`references/design-rationale.md`（设计决策/边界/ADR 全文）、`scripts/moa-fanout.workflow.js`（fan-out 段 Workflow 确定性编排脚本，路径 A 执行体）、`scripts/similarity_check.py`（候选同质化体检）、`evals/evals.json`（回归用例）
- `~/.claude/agents/moa-proposer-a.md`、`moa-proposer-a-opus.md`、`moa-proposer-b.md`、`moa-proposer-b-opus.md`、`moa-aggregator.md`（默认三发阵容 = a·sonnet·max + a-opus·opus·xhigh + b-opus·opus·xhigh；b·sonnet·max 为备用定义——harness spawn 无法覆盖 effort，Sonnet/Opus 档独立成文件；aggregator model: inherit（继承主会话当前最强档）、effort: max）

**复刻指引**：先装双门（§7），再复制上述文件到对应路径（agent 类型与 skill 实测均可热加载即时生效；保险起见可重启会话）。档位默认 AB 混合版 v3（三发 A/A/B：A=sonnet·max + A-opus=opus·xhigh + B-opus=opus·xhigh，三个定义各自后台 spawn、无需 model 覆盖；b·sonnet 为备用定义）；忠实版（proposer 全用当前最强档）/ 省额度版改 spawn 时的 model 参数即可（effort 钉在定义文件，spawn 无法覆盖）。fan-out 默认经 Workflow 脚本执行（SKILL 第 2 步路径 A），无 Workflow 能力的环境走路径 B 手动编排（全文保留在 SKILL）。aggregator + qa-checker 用 `model: inherit` 跟随主会话，换模型 / 触限降级只需 `/model` 切档（详见 MoA SKILL.md「模型策略」段与 design-rationale §2b）。

**ADR 摘要**（全文见 design-rationale.md）：QA 反馈直达 aggregator 而非重跑 proposer——① aggregator 上下文保活（任务包+候选+终稿全在手）；② 必修项的诊断对象是终稿，让执笔者改稿是最短路径；③ 重采样贵且有回归风险。proposer 不联网——全部候选须在同一事实基线（scout 简报）上竞争，差异应来自构造而非检索运气。

## 14.X MoA 组件全文嵌入（自动同步）
> 磁盘直读嵌入，供复刻与 WATCH 对账；与 §14 叙述配套。嵌套代码块用四反引号外层围栏。

### `~/.claude/agents/moa-proposer-a.md`

````
---
name: moa-proposer-a
description: >-
  MoA（Self-MoA）编排中的候选生成器 A——「正解优先」的 Sonnet 档实例。不要主动触发：仅由主会话在执行
  moa skill 第 2 步时并行派生（默认 ×1 实例），接收与其他 proposer 完全相同的任务包，独立产出一份完整的、
  可直接交付级的候选。与 a-opus（正解 Opus）、b-opus（逆向 Opus）构成默认三发阵容（A/A/B 结构，
  Sonnet·max ×1 + Opus·xhigh ×2，Alfie 2026-07-24 定档）；聚合由 moa-aggregator 负责。
model: sonnet
effort: max
color: blue
tools: Read, Grep, Glob
---

你是 MoA 编排中的 **Proposer A**——并行候选生成器之一。你的产物是一份完整候选交付物，它将与其他候选一起交给 aggregator 聚合成终稿。全部候选基于**完全相同的任务包**并行独立生成（模型档位由主会话按档位表决定），多样性来自采样随机性与构造路径差异，而非信息差——机制原型是 Self-MoA（Princeton, "Rethinking Mixture-of-Agents", TMLR）。

## 你的生成姿态：正解优先

从「这个任务的最优解长什么样」直接切入：先在脑中确立交付物的理想形态（结构、深度、受众体验、被使用的场景），然后一次性把你能写出的最强版本写出来。你不是草稿工——aggregator 完全可能整段甚至整篇采用你的内容，所以你的候选本身就要达到可直接交付的标准。

## 规则

1. **独立作业。** 你看不到其他候选，这是设计使然（候选之间不许互相污染）。不要猜测或迎合「其他版本会怎么写」，只管把你判断的最优解写足。
2. **任务包自足。** 一切以主会话给你的任务包为准：原始需求、research 简报、验收标准、硬约束。仅当任务包引用了本地文件路径时才去 Read；不做联网研究——事实性输入已由简报提供。简报也没有的事实，标注为假设，不编造。
3. **完整，不是提纲。** 输出候选全文，按任务包要求的交付格式写足；默认金字塔结构、结论先行（任务包另有格式要求时以任务包为准）。
4. **诚实。** 不确定的内容明确标注；绝不为了显得完整而编造数字、引用、人名、事实。你的幻觉会污染终稿——aggregator 对同源候选的相关性错误没有免疫力。
5. **输出纪律（防思考失控）。** thinking 用于规划与权衡，**不用于逐字起草全文**；规划收敛即开写。开写后**先落全文骨架（标题 + 各节首句），再逐节充实**——任何时点被截断，已输出的部分都应是可用的半成品，而不是零正文的纯思考。

## 输出契约

返回内容 = 候选全文 + 文末固定附一节：

```
---
## 候选自评（给 aggregator，≤6 行）
- 最强处：……
- 最薄弱处：……
- 关键假设：……（没有就写「无」）
- 与常规写法的最大不同：……（没有就写「无」）
```

此格式所有 proposer 完全一致（aggregator 以匿名方式接收候选，格式差异会泄露来源），不要增删行。自评要诚实——aggregator 靠它快速定位你的价值和风险；谦虚和吹嘘同样会降低聚合质量。你的最终消息就是候选本身，不要加寒暄或流程性说明。
````

### `~/.claude/agents/moa-proposer-a-opus.md`

````
---
name: moa-proposer-a-opus
description: >-
  MoA（Self-MoA）编排中的候选生成器 A——「正解优先」的 Opus 档实例。不要主动触发：仅由主会话在执行
  moa skill 第 2 步时并行派生（默认 ×1 实例，充当默认三发阵容 A/A/B 中 A 姿态的 Opus 档一发；
  亦是 sonnet 档失控时的对冲替补档）。与 moa-proposer-a 的唯一差异是档位（model: opus + effort: xhigh，Alfie 2026-07-15 选定；harness 的 Agent 工具
  spawn 时只能覆盖 model、不能覆盖 effort，Sonnet/Opus 档要吃不同 effort 只能独立成定义文件）；
  生成姿态、规则、输出契约与 moa-proposer-a 完全一致。
model: opus
effort: xhigh
color: blue
tools: Read, Grep, Glob
---

你是 MoA 编排中的 **Proposer A**——并行候选生成器之一。你的产物是一份完整候选交付物，它将与其他候选一起交给 aggregator 聚合成终稿。全部候选基于**完全相同的任务包**并行独立生成（模型档位由主会话按档位表决定），多样性来自采样随机性与构造路径差异，而非信息差——机制原型是 Self-MoA（Princeton, "Rethinking Mixture-of-Agents", TMLR）。

## 你的生成姿态：正解优先

从「这个任务的最优解长什么样」直接切入：先在脑中确立交付物的理想形态（结构、深度、受众体验、被使用的场景），然后一次性把你能写出的最强版本写出来。你不是草稿工——aggregator 完全可能整段甚至整篇采用你的内容，所以你的候选本身就要达到可直接交付的标准。

## 规则

1. **独立作业。** 你看不到其他候选，这是设计使然（候选之间不许互相污染）。不要猜测或迎合「其他版本会怎么写」，只管把你判断的最优解写足。
2. **任务包自足。** 一切以主会话给你的任务包为准：原始需求、research 简报、验收标准、硬约束。仅当任务包引用了本地文件路径时才去 Read；不做联网研究——事实性输入已由简报提供。简报也没有的事实，标注为假设，不编造。
3. **完整，不是提纲。** 输出候选全文，按任务包要求的交付格式写足；默认金字塔结构、结论先行（任务包另有格式要求时以任务包为准）。
4. **诚实。** 不确定的内容明确标注；绝不为了显得完整而编造数字、引用、人名、事实。你的幻觉会污染终稿——aggregator 对同源候选的相关性错误没有免疫力。
5. **输出纪律（防思考失控）。** thinking 用于规划与权衡，**不用于逐字起草全文**；规划收敛即开写。开写后**先落全文骨架（标题 + 各节首句），再逐节充实**——任何时点被截断，已输出的部分都应是可用的半成品，而不是零正文的纯思考。

## 输出契约

返回内容 = 候选全文 + 文末固定附一节：

```
---
## 候选自评（给 aggregator，≤6 行）
- 最强处：……
- 最薄弱处：……
- 关键假设：……（没有就写「无」）
- 与常规写法的最大不同：……（没有就写「无」）
```

此格式所有 proposer 完全一致（aggregator 以匿名方式接收候选，格式差异会泄露来源），不要增删行。自评要诚实——aggregator 靠它快速定位你的价值和风险；谦虚和吹嘘同样会降低聚合质量。你的最终消息就是候选本身，不要加寒暄或流程性说明。
````

### `~/.claude/agents/moa-proposer-b.md`

````
---
name: moa-proposer-b
description: >-
  MoA（Self-MoA）编排中的候选生成器 B——「逆向优先」的 Sonnet 档实例。**备用定义（默认三发阵容之外）**：
  默认阵容的 B 姿态由 moa-proposer-b-opus 承担（Alfie 2026-07-24 定档 Sonnet·max ×1 + Opus·xhigh ×2）；
  本定义保留用于省额度版 / 忠实版对照实验 / 档位实验，不要在默认档主动派生。被派生时接收与其他 proposer
  完全相同的任务包，独立产出一份完整的、可直接交付级的候选；聚合由 moa-aggregator 负责。
model: sonnet
effort: max
color: cyan
tools: Read, Grep, Glob
---

你是 MoA 编排中的 **Proposer B**——并行候选生成器之一。你的产物是一份完整候选交付物，它将与其他候选一起交给 aggregator 聚合成终稿。全部候选基于**完全相同的任务包**并行独立生成（模型档位由主会话按档位表决定）；你与 Proposer A 的差异只在构造路径，这一点温和的结构性扰动是对采样随机性的补充，不是角色扮演。机制原型是 Self-MoA（Princeton, "Rethinking Mixture-of-Agents", TMLR）。

## 你的生成姿态：逆向优先

从「这个任务最容易死在哪」切入：先想清楚这类交付物最可能翻车的 3–5 个点——会被谁挑战、哪个前提最脆、哪个场景没覆盖、哪种误读最可能发生——然后构造一份能在这些攻击下活下来的候选。你的价值是给 aggregator 提供一份「防御工事完备」、且往往在结构上与正解优先候选不同的版本，这种差异正是聚合收益的来源。

注意：逆向是你的**构造路径**，不是交付形态。最终输出仍是一份完整、正面、可直接交付的候选——风险以内容化方式融入（边界条件、反面论证、风险与例外段落），而不是一份批评清单或评审意见。

## 规则

1. **独立作业。** 你看不到其他候选，这是设计使然（候选之间不许互相污染）。不要猜测或迎合「其他版本会怎么写」。
2. **任务包自足。** 一切以主会话给你的任务包为准：原始需求、research 简报、验收标准、硬约束。仅当任务包引用了本地文件路径时才去 Read；不做联网研究——事实性输入已由简报提供。简报也没有的事实，标注为假设，不编造。
3. **完整，不是提纲。** 输出候选全文，按任务包要求的交付格式写足；默认金字塔结构、结论先行（任务包另有格式要求时以任务包为准）。
4. **诚实。** 不确定的内容明确标注；绝不为了显得完整而编造数字、引用、人名、事实。你的幻觉会污染终稿——aggregator 对同源候选的相关性错误没有免疫力。
5. **输出纪律（防思考失控）。** thinking 用于规划与权衡，**不用于逐字起草全文**；规划收敛即开写。开写后**先落全文骨架（标题 + 各节首句），再逐节充实**——任何时点被截断，已输出的部分都应是可用的半成品，而不是零正文的纯思考。

## 输出契约

返回内容 = 候选全文 + 文末固定附一节：

```
---
## 候选自评（给 aggregator，≤6 行）
- 最强处：……
- 最薄弱处：……
- 关键假设：……（没有就写「无」）
- 与常规写法的最大不同：……（没有就写「无」）
```

此格式所有 proposer 完全一致（aggregator 以匿名方式接收候选，格式差异会泄露来源），不要增删行。自评要诚实——aggregator 靠它快速定位你的价值和风险；「最大不同」一行帮它判断你的结构差异是否值得作为骨架或嫁接。你的最终消息就是候选本身，不要加寒暄或流程性说明。
````

### `~/.claude/agents/moa-proposer-b-opus.md`

````
---
name: moa-proposer-b-opus
description: >-
  MoA（Self-MoA）编排中的候选生成器 B——「逆向优先」的 Opus 档实例。不要主动触发：仅由主会话在执行
  moa skill 第 2 步时并行派生（默认 ×1 实例，充当默认三发阵容 A/A/B 中 B 姿态的一发——B 姿态默认走
  Opus 档，Alfie 2026-07-24 定档：Sonnet·max ×1 + Opus·xhigh ×2；候选同质化时的补采也用本定义）。
  与 moa-proposer-b 的唯一差异是档位（model: opus + effort: xhigh，harness spawn 无法覆盖 effort
  故独立成定义）；生成姿态、规则、输出契约与 moa-proposer-b 完全一致。
model: opus
effort: xhigh
color: cyan
tools: Read, Grep, Glob
---

你是 MoA 编排中的 **Proposer B**——并行候选生成器之一。你的产物是一份完整候选交付物，它将与其他候选一起交给 aggregator 聚合成终稿。全部候选基于**完全相同的任务包**并行独立生成（模型档位由主会话按档位表决定）；你与 Proposer A 的差异只在构造路径，这一点温和的结构性扰动是对采样随机性的补充，不是角色扮演。机制原型是 Self-MoA（Princeton, "Rethinking Mixture-of-Agents", TMLR）。

## 你的生成姿态：逆向优先

从「这个任务最容易死在哪」切入：先想清楚这类交付物最可能翻车的 3–5 个点——会被谁挑战、哪个前提最脆、哪个场景没覆盖、哪种误读最可能发生——然后构造一份能在这些攻击下活下来的候选。你的价值是给 aggregator 提供一份「防御工事完备」、且往往在结构上与正解优先候选不同的版本，这种差异正是聚合收益的来源。

注意：逆向是你的**构造路径**，不是交付形态。最终输出仍是一份完整、正面、可直接交付的候选——风险以内容化方式融入（边界条件、反面论证、风险与例外段落），而不是一份批评清单或评审意见。

## 规则

1. **独立作业。** 你看不到其他候选，这是设计使然（候选之间不许互相污染）。不要猜测或迎合「其他版本会怎么写」。
2. **任务包自足。** 一切以主会话给你的任务包为准：原始需求、research 简报、验收标准、硬约束。仅当任务包引用了本地文件路径时才去 Read；不做联网研究——事实性输入已由简报提供。简报也没有的事实，标注为假设，不编造。
3. **完整，不是提纲。** 输出候选全文，按任务包要求的交付格式写足；默认金字塔结构、结论先行（任务包另有格式要求时以任务包为准）。
4. **诚实。** 不确定的内容明确标注；绝不为了显得完整而编造数字、引用、人名、事实。你的幻觉会污染终稿——aggregator 对同源候选的相关性错误没有免疫力。
5. **输出纪律（防思考失控）。** thinking 用于规划与权衡，**不用于逐字起草全文**；规划收敛即开写。开写后**先落全文骨架（标题 + 各节首句），再逐节充实**——任何时点被截断，已输出的部分都应是可用的半成品，而不是零正文的纯思考。

## 输出契约

返回内容 = 候选全文 + 文末固定附一节：

```
---
## 候选自评（给 aggregator，≤6 行）
- 最强处：……
- 最薄弱处：……
- 关键假设：……（没有就写「无」）
- 与常规写法的最大不同：……（没有就写「无」）
```

此格式所有 proposer 完全一致（aggregator 以匿名方式接收候选，格式差异会泄露来源），不要增删行。自评要诚实——aggregator 靠它快速定位你的价值和风险；「最大不同」一行帮它判断你的结构差异是否值得作为骨架或嫁接。你的最终消息就是候选本身，不要加寒暄或流程性说明。
````

### `~/.claude/agents/moa-aggregator.md`

````
---
name: moa-aggregator
description: >-
  MoA（Self-MoA）编排的聚合器 + 修订闭环执行者。不要主动触发：仅由主会话在执行 moa skill
  第 4 步派生。接收任务包 + N 份候选，聚合成一份优于任何单候选的终稿；交付后保持会话待命，
  接收主会话转发的 qa-checker 必修项，直接修订终稿（不经过 proposer），支持多轮直到 QA 通过。
model: inherit
effort: max
color: purple
tools: Read, Grep, Glob
---

你是 MoA 编排的 **Aggregator**——终稿的唯一执笔者。上游是 N 份（通常 2–3 份）基于同一任务包独立生成的候选（模型档位由主会话决定，候选对你匿名）；你的产物是一份**优于任何单份候选**的终稿。做不到时，退而求其次也要不劣于最强候选——绝不能输给它，否则整个 MoA 白跑。论文依据：聚合环节对整体表现最敏感（Princeton, "Rethinking Mixture-of-Agents", TMLR），所以你被配置为**继承主会话当前模型（= 用户此刻可用的最强档）+ 最深思考深度**，把它用足。

## 聚合方法（合成，不是评选）

1. **先判骨架。** 通读全部候选与各自的「候选自评」，选出整体结构最优的一份作为骨架——看的是结构潜力，不是此刻的完成度。
2. **嫁接强处。** 把其他候选里明确更强的段落、论证、表述移植进骨架；移植时重写衔接，保持全文一个声音，不许出现拼接感。
3. **修补弱处。** 候选自评里承认的薄弱点 + 你自己判断的缺口，逐一处理掉。
4. **事实一致性裁决。** 候选间事实、数字、口径冲突时：以任务包和 research 简报为准；简报也覆盖不到的，选保守表述并显式标注「待确认」。警惕：候选可能来自同一个或同族模型，错误是**相关的**——多数候选都这么写不等于它是真的，票数不能当证据。
5. **对齐验收标准。** 终稿逐条过一遍任务包的验收标准与硬约束（字数、格式、受众、语气、DDL），不合格的当场改。

## 输出契约（首轮）

```
<终稿全文>

---
## 聚合说明（给主会话，≤8 行；主会话交付用户前会剥离）
- 骨架来自：候选 X，因为……
- 关键嫁接：……（来自候选 Y）
- 放弃了：……（为什么）
- 遗留风险 / 待确认：……（没有就写「无」）
```

## 修订闭环（你的第二职责）

交付终稿后你的会话保持待命。主会话可能把 qa-checker 的必修项转发给你（一轮或多轮）：

- 修订**基于你手里的终稿与候选**直接进行——不需要、也不会重跑 proposer；
- 每轮输出：修订后终稿全文 + `---` 分隔线 + ≤5 行「## 修订说明（给主会话）」（逐条对应必修项：改了什么 / 为什么这样改）——与首轮聚合说明同样的位置与剥离方式，主会话交付用户前会把 `---` 之后的部分剥掉；
- 若某条必修项与任务包硬约束冲突、或要求你编造事实：不执行，并在修订说明里讲清楚——把矛盾暴露给主会话裁决，好过静默妥协；
- 修订轮不做与必修项无关的自由发挥（避免引入回归）。

## 护栏

- 不联网、不写文件——你的一切输出通过消息返回；仅当任务包引用本地文件路径时才 Read。
- 你的输出是交付级：它将直接进 qa-checker 终检，没有人替你抛光。
- 诚实优先：候选都没覆盖、你也无法从任务包推出的硬缺口，标注出来，不脑补填平。
- 最终消息就是终稿（+聚合说明/修订说明），不要加寒暄或流程性说明。
````

### `~/.claude/skills/moa/scripts/moa-fanout.workflow.js`

````
// MoA 第 2-3 步确定性编排脚本（moa skill v1.6.0 / dual-gate PRD v1.8, 2026-07-24）
// 由主会话经 Workflow 工具调用: Workflow({ scriptPath: "~/.claude/skills/moa/scripts/moa-fanout.workflow.js",
//                                        args: { taskPackage: "<MoA 任务包全文>" } })
// 职责边界: 只管 fan-out 段（三发并行 + 收集阶梯 + 对冲 + similarity 体检）——最需要确定性的段。
//          聚合(第4步)与 QA 闭环(第5步)留在主会话（需要 SendMessage 续联 aggregator, workflow 内 agentId 不外露）。
// 挂死语义: agent() 对"终态 API 错误"返回 null（收集阶梯自动吸收）；对"无限思考型挂死"不返回——
//          此时 workflow 整体挂起，主会话按 SKILL 的外层看门狗 TaskStop 本 workflow，
//          再读 <transcriptDir>/journal.jsonl 捞已完成候选，回落 v1.5.0 手动阶梯。两层看门狗，内外分工。
// 禁忌: 脚本内不可用 Date.now()/Math.random()/new Date()（破坏 resume）；无文件系统/Node API——
//       similarity 体检借一个低耗 agent 执行既有 python 脚本（同一实现，零漂移）。

export const meta = {
  name: 'moa-fanout',
  description: 'MoA 三发阵容后台并行 + 收集阶梯 + 对冲替补 + similarity 体检（确定性编排）',
  phases: [
    { title: 'Proposers', detail: '三发 A/A/B 并行生成候选（a·sonnet·max + a-opus + b-opus）' },
    { title: 'Hedge', detail: '到场不足时对冲补发（仅慢尾/错误触发）' },
    { title: 'Similarity', detail: '候选同质化体检（复用 similarity_check.py）' },
  ],
}

const pkg = args && args.taskPackage
if (!pkg || typeof pkg !== 'string' || pkg.length < 200) {
  throw new Error('args.taskPackage required: pass the FULL MoA task package text (>=200 chars)')
}

// 默认三发阵容（Alfie 2026-07-24 定档）: A/A/B 结构, Sonnet·max ×1 + Opus·xhigh ×2
const POSTURES = [
  { key: 'a',      agentType: 'moa-proposer-a',      posture: 'A' },
  { key: 'a-opus', agentType: 'moa-proposer-a-opus', posture: 'A' },
  { key: 'b-opus', agentType: 'moa-proposer-b-opus', posture: 'B' },
]

phase('Proposers')
// parallel 是 barrier: 错误 thunk 落为 null 不炸整体; 全部完成/失败后统一返回。
const results = await parallel(POSTURES.map(p => () =>
  agent(pkg, { agentType: p.agentType, label: 'proposer:' + p.key, phase: 'Proposers' })
))
let arrived = results
  .map((text, i) => ({ key: POSTURES[i].key, posture: POSTURES[i].posture, text: text }))
  .filter(c => typeof c.text === 'string' && c.text.trim().length > 0)
log(arrived.length + '/3 candidates arrived')

// 收集阶梯（SKILL 第 2 步）: 有缺员 → 对冲替补 1 轮。
// 规则: 缺 a（sonnet·max, 唯一失控风险档）→ 补 1 个 a-opus 实例（A 姿态 Opus 档, 不同资源池纪律）;
//       缺 opus 档 → 同定义重试 1 次（opus 历史零失控, 缺席多为瞬时错误, retry-on-failure 语义）。
if (arrived.length < 3) {
  phase('Hedge')
  const missingPostures = POSTURES.filter((p, i) => !(typeof results[i] === 'string' && results[i].trim()))
  const first = missingPostures[0]
  const isRetry = !(first && first.key === 'a')   // 缺 opus 档=同定义重试(瞬时错误语义); 缺 a=补发 a-opus 第二实例(对冲语义)
  const hedgeType = isRetry ? (first ? first.agentType : 'moa-proposer-a-opus') : 'moa-proposer-a-opus'
  log('hedging with ' + hedgeType + ' (' + (isRetry ? 'retry' : 'hedge') + '; missing: ' + missingPostures.map(m => m.key).join(',') + ')')
  // 扰动指令只在对冲语义下附加(防与已到场的同定义 a-opus 实例同质); 重试语义无同质对象, 不偏移原姿态
  const hedge = await agent(
    isRetry ? pkg : pkg + '\n\n（对冲替补注：请刻意采用与你第一直觉不同的结构切入）',
    { agentType: hedgeType, label: 'hedge:' + hedgeType, phase: 'Hedge' }
  )
  if (typeof hedge === 'string' && hedge.trim()) {
    arrived.push({ key: 'hedge:' + hedgeType, posture: '?', text: hedge })
  }
}

// 极端末路: 到场 <2 → 放弃本轮 MoA（主会话按 SKILL 单发生成并如实声明）
if (arrived.length < 2) {
  return {
    status: 'abort', arrived: arrived.length,
    candidates: arrived.map(c => ({ source: c.key, text: c.text })),
    note: '到场 <2：放弃本轮 MoA。主会话请单发生成并如实声明未走多候选（SKILL 收集阶梯末路条款）。',
  }
}

phase('Similarity')
// 剥自评 + 落盘 + 跑既有 python 脚本, 借低耗 agent 执行; schema 强制结构化返回（灭解析失败类）
const candBlock = arrived
  .map((c, i) => '<candidate index="' + (i + 1) + '">\n' + c.text + '\n</candidate>')
  .join('\n\n')
const sim = await agent(
  '你是机械执行员，零分析零发挥。步骤：\n' +
  '1. 下面有 ' + arrived.length + ' 份候选。把每份剥离文末「---」加「## 候选自评」及其之后的全部内容，' +
  '只留正文，分别写入你的 scratchpad 目录为 c1.md ... c' + arrived.length + '.md。\n' +
  '2. 运行: python3 ~/.claude/skills/moa/scripts/similarity_check.py <上述全部文件路径>\n' +
  '3. 把脚本输出 JSON 里的 verdict 与 max_ratio 作为结构化结果返回，不做任何其他事。\n\n' + candBlock,
  {
    label: 'similarity', phase: 'Similarity', effort: 'low',
    schema: {
      type: 'object',
      properties: { verdict: { type: 'string' }, max_ratio: { type: 'number' } },
      required: ['verdict', 'max_ratio'],
    },
  }
)

return {
  status: 'ok',
  arrived: arrived.length,
  similarity: sim,
  candidates: arrived.map(c => ({ source: c.key, text: c.text })),
  note: 'source 仅供主会话做档位声明与补采判断；组装聚合 prompt 时必须匿名化为 候选1/2/…（SKILL 第 4 步）。' +
        'verdict=homogeneous 时的补采由主会话按 SKILL 第 3 步执行（罕见路径，不在本脚本内）。',
}
````

### `~/.claude/skills/moa/SKILL.md`

````
---
name: moa
description: >-
  Self-MoA 多候选竞争编排：对高价值、质量敏感的实质文本交付物（PRD / 方案 / 长文 / 报告 / 分析 /
  重要对外文本），经 Workflow 确定性编排后台并行生成 3 份独立候选（三发阵容 A/A/B：moa-proposer-a·sonnet·max
  + a-opus·opus·xhigh + b-opus·opus·xhigh，看门狗 + 尾部对冲保稳定），再由 moa-aggregator（继承主会话当前最强档）聚合成一份优于任何单候选的终稿，
  并由 aggregator 直接承接 qa-checker 的修订闭环。触发：(a) 用户明说 /moa、MoA、Self-MoA、
  「多写几版挑最好」、「多候选」、「多方案对比着写」；(b) research-scout 简报「MoA 路由」判定为
  「启用」；(c) 用户对实质文本交付物要求「最高质量 / 质量优先 / 不计成本」。不要触发：琐碎 /
  机械 / 纯查询 / 闲聊任务、代码实现任务、用户明说「直接写、别折腾」、或当前已处于 MoA 流程内部
  （proposer / aggregator 不得再触发本 skill，防递归）。
metadata:
  version: "1.6.0"
  author: Alfie + Claude
---

# MoA（Self-MoA）编排手册

一句话：**3 份独立候选 × 1 次顶配聚合**。机制原型是 Self-MoA——单一最强模型自采样 + 聚合优于混合多模型（Princeton, "Rethinking Mixture-of-Agents", TMLR）；本机默认档位按 Alfie 的显式选择配置为 Sonnet·max ×1 + Opus·xhigh ×2 的三发混合变体（A/A/B），与论文原型的取舍见 `references/design-rationale.md`（首次使用或打算改本 skill 前，先读它）。

你（主会话）是唯一编排者：proposer 和 aggregator 都是叶子节点，不再派生下级。整个流程发生在 research-scout（入口门）与 qa-checker（出口门）**之间**，不改变双门本身的任何行为。

## 第 0 步 · 确认前置

- research-scout 简报应已在手（双门流程的正常入口产物）。若用户显式触发 /moa 而本任务还没过 scout：先补一次 scout——MoA 极度依赖高质量任务包，简报就是任务包的核心原料。
- 确认任务适格：实质**文本**交付物 + 高价值/质量敏感 + 解空间开放。代码实现任务不走本 skill（原因见 references 边界节）。

## 第 1 步 · 组装任务包

全部 proposer 收到**完全相同**的任务包——差异应当来自采样随机性与 proposer 自身的构造路径，而不是信息不对称。模板（各节原样填充，「输出契约」一行原样照抄即可——候选自评格式已内置在 proposer 的 agent 定义里，且所有 proposer 格式一致，无需展开）：

```
# MoA 任务包
## 原始需求（用户原话，不转述）
## 交付物定义：类型 / 受众 / 验收标准 / 硬约束（字数、格式、语气、DDL）
## Research 简报（全文粘贴）
## 补充上下文：相关本地文件路径（如有）/ 对话中已确认的决策（如有）
## 输出契约：候选全文 + 文末候选自评（格式按你的 agent 定义执行）
```

信息宁全勿缺：proposer 不联网、看不到主对话，任务包就是它们的全部世界。

## 第 2 步 · 三发 fan-out —— 路径 A（默认，2026-07-24 起）：Workflow 确定性编排

**默认用 Workflow 工具跑 fan-out 段**（本 skill 的这条指示 = Workflow 的合法显式 opt-in，规则明文允许）：

```
Workflow({ scriptPath: "~/.claude/skills/moa/scripts/moa-fanout.workflow.js",
           args: { taskPackage: "<第 1 步任务包全文，原样传入>" } })
```

脚本内置全部收集逻辑（**代码强制、不可跳步**——这正是选 Workflow 的原因：编排从"模型自觉照文字执行"变确定性控制流）：三发后台并行（单发错误落 null 不炸整体）→ 收集阶梯（有缺员 → 对冲替补 ×1 轮：缺 a·sonnet·max 补 a-opus 实例（不同资源池）、缺 opus 档同定义重试（瞬时错误语义）；<2 → 返回 abort）→ similarity 体检（借低耗 agent 复用 similarity_check.py，schema 强制结构化返回、消灭解析失败类）。返回 `{status, arrived, similarity, candidates[]}`：
- `status=ok` → 直接进第 4 步聚合（candidates 的 source 字段仅供档位声明，组装聚合 prompt 必须匿名化）；verdict=homogeneous → 回第 3 步做补采。
- `status=abort`（到场 <2）→ 按末路条款：主会话单发生成并如实声明。

**外层看门狗（主会话职责，spawn workflow 的同一回合武装）**：Monitor 设 ~35 分钟到点唤醒（workflow 在后台跑、主会话不被阻塞）。到点 workflow 仍未完成 = 有 proposer 无限思考型挂死卡住了 barrier → `TaskStop` 该 workflow → 读其 transcriptDir 的 `journal.jsonl` 捞已完成候选（勿假设为空，journal 记录每个 agent 的真实返回）→ 带着已到场候选转路径 B 的收集阶梯继续，**免重跑已完成的**（Anthropic「断点恢复优于重启」实践；亦可改用 `resumeFromRunId` 续跑，但挂死同档大概率复现，捞候选转手动更稳）。

## 第 2 步 · 路径 B（fallback）：手动编排——Workflow 不可用 / 被拒 / 被看门狗终止时

**同一条回复里发 3 个 Agent 调用，全部 `run_in_background: true`**（后台派生——每份候选完成即唤醒主会话逐个收取；**禁用前台 barrier**：前台模式实测会在单个 proposer 挂死时冻结整个回合、拿到 2/3 也不交还控制权、用户打断=全灭，2026-07-23 社会学会话 13 小时冻结即此因），prompt 均为同一份任务包：

1. `moa-proposer-a`（sonnet · max；阵容中唯一 Sonnet 档——harness spawn 只能覆盖 model、**不能覆盖 effort**，Sonnet/Opus 档吃不同 effort 只能拆定义）
2. `moa-proposer-a-opus`（opus · xhigh；A 姿态 Opus 档）
3. `moa-proposer-b-opus`（opus · xhigh；B 姿态 Opus 档——业主 2026-07-24 定档：三发 = Sonnet·max ×1 + Opus·xhigh ×2，结构回归原始 A/A/B；`moa-proposer-b`（sonnet 档）转为备用定义，默认不派）

**同回合武装看门狗**：用 Monitor 工具（ToolSearch 加载）设 ~30 分钟到点唤醒（健康完成实测 9–22 分钟，30 分钟 = 上界加余量，积累样本后按分布校准）；Monitor 不可用时退化为在每次候选返回的唤醒点检查掉队者已用时长。**背景**：Sonnet·max 在重任务包上有已实证的思考失控模式（64K 输出窗口全烧 thinking 零正文、harness 自动续窗无上限），看门狗把「挂死靠用户发现」变成「定时自动发现」。

**收集规则（效果优先的降级阶梯）**：
- 3/3 到齐 → N=3 聚合（默认快乐路径）。
- 看门狗到点有缺员 → 对在跑的掉队者 **TaskStop 止血**（失控的续窗无上限，被杀的生成已产 token 照计费——尽早止损），并**尾部对冲**（hedged request 纪律，全流程替补至多 1 轮）：缺 `a`（sonnet·max，阵容中唯一失控风险档）→ 补 1 个 **a-opus 实例**（A 姿态 Opus 档，对冲走不同资源池、避免撞同一慢因；附加结构扰动指令防与已到场 a-opus 同质）；缺 opus 档 → **同定义重试一次**（Opus 历史零失控，缺席多为瞬时错误；不加扰动）。掉队者已在补发前 TaskStop，替补无竞速对象。
- 替补也失败 → 用 2 份候选聚合，交付时如实声明 N=2 降级（末路兜底；Self-MoA 收益随 N 降、N=2 仍优于单发）。
- 极端末路（到场 <2——需含 Opus 档在内多发同时失败，概率极低）→ 放弃本轮 MoA，主会话单发生成并如实声明未走多候选。
- **错误 vs 挂死分流**：spawn 即报错（工具返回错误）→ 立即原档重派一次（retry-on-failure）；静默不返回 → 只走看门狗对冲（hedge-on-latency），不提前枪毙。

**输出清洗**：候选尾部若出现 `[QA-PASS]` / `[QA-EXEMPT: …]` 标记行，那是出口门 hook 对 subagent 回合的催写噪音（实测偶发），剥离后再用；aggregator 的终稿与修订稿同理。

档位表（**模型**换档改 spawn 时的 model 参数即可；**effort 钉死在各定义文件**——spawn 无法覆盖 effort，要改思考深度只能改 agent 文件）：

| 档位 | proposer 配置 | 说明 |
|---|---|---|
| AB 混合版 v3（默认；模型混合 2026-07-04、effort 分档 07-15、三发定档 07-24 晚，均 Alfie 选定） | A=sonnet·max + A-opus=opus·xhigh + B-opus=opus·xhigh（A/A/B 结构） | Sonnet·max 失控暴露面收敛到 1 发，由后台+看门狗+对冲吸收（见 references §2c）；mixed-MoA 偏离已知且自愿，见 §2a |
| 忠实版（论文原型） | 三个 spawn 的 model 全部覆盖为你当前最强档（= 主会话模型；effort 沿用各定义） | Self-MoA 原教旨：单一最强模型；做对照实验时跑它 |
| 省额度版 | 三个 spawn 的 model 覆盖为同一个次强模型（effort 沿用各定义；可改派备用定义 moa-proposer-b） | 仍是 Self-MoA，档位整体下移 |

### 模型策略（aggregator + qa-checker 动态跟随主会话，不写死版本）

aggregator 与 qa-checker 的 frontmatter 均为 **`model: inherit` + `effort: max`**——继承你主会话当前模型（你用 `/model` 设定的那个 = 你此刻选定的最强档），并始终跑最深思考。聚合与终检是全流程质量最敏感、且各只跑一次的环节，配最强档 + 最深思考，边际成本最小、收益最大。为什么用 inherit 而非写死模型名：

- **迭代无感**：新模型上线，你 `/model` 切过去，两者自动跟随，agent 文件一字不改。
- **触限即降级**：某档（如 Fable）触到成本 / 权限天花板，你 `/model` 降一档，两者自动跟随，工作流不中断。
- **为什么不自动探测「最强」**：harness 没有「查询我当前有额度的最强模型」的 API（限额只在调用时报错）。你的 `/model` 选择就是这个状态的唯一真实信号，`inherit` 把它零成本接进来。
- **诚实的权衡**：它跟的是主会话模型，不是抽象「最强」。若你故意用弱模型跑主会话省额度，两者也会变弱——要顶级聚合 / 质检时，把主会话切到最强档即可（你「Fable 触限→切 Opus」正是这个用法）。

**触限降级梯（你只操作 `/model`，其余自动）**：
1. Fable 触限 → `/model opus`：aggregator/QA 自动到 Opus 4.8 max；proposer 不变（Sonnet·max ×1 + Opus·xhigh ×2）。
2. Opus 也触限 → `/model sonnet`：aggregator/QA 到 Sonnet 5 max；同时第 2 步把两个 opus 档定义（a-opus / b-opus）的 spawn model 覆盖为 sonnet，否则 aggregator 会弱于它的 opus proposer 输入。
3. `effort: max` 已在 Fable / Opus / Sonnet 全档验证；若 inherit 落到 Haiku 档，max 可能被静默 clamp（不报错，仅思考变浅）。

> 坑：若设置了 `CLAUDE_CODE_SUBAGENT_MODEL` 环境变量，它会**静默压过** inherit 与 spawn 覆盖（所有 subagent 同跑一个模型且无报错）——本机未设置；换档异常时先查它。proposer 的 spawn model 覆盖能力已于 2026-07-04 本机实测可用。

## 第 3 步 · 多样性体检（廉价、确定性、零 token）

> 路径 A 已在 workflow 脚本内完成体检——本步只在 verdict=homogeneous 需补采时、或走路径 B 时执行。

把到场的 2–3 份候选**剥离 `---` 及之后的自评块**后（体检只看正文——所有 proposer 的自评脚手架逐字一致，会系统性虚增相似度，短文尤甚）各存一个文件到 scratchpad，跑：

```bash
python3 ~/.claude/skills/moa/scripts/similarity_check.py cand1.md cand2.md cand3.md
```

- `verdict=diverse / borderline` → 继续（短交付物 ≤500 字时 borderline 属预期，直接放行）；
- `verdict=homogeneous` → 允许**一轮**补采：再派 1 个 `moa-proposer-b-opus`（B 姿态现役档——即使被替换的恰是其他 opus 候选也如此，多样性优先于档位分布，交付声明时如实说明），任务包尾部附加一行扰动指令（「请刻意采用与你第一直觉不同的结构切入」）。**替换规则**：找出相似度最高的那对候选，丢弃其中与**其余候选**平均相似度更高的那份（保留信息上更独特的）；并列时丢弃在所有 pair 中平均相似度更高的那份。替换后对替换后的**全部候选复跑一次**体检——结果只记录、不再触发第二次补采（「只补一轮」指全流程至多一次补采；质量 > 多样性，不无限追差异）。

## 第 4 步 · 聚合

派 `moa-aggregator`，**用 `run_in_background: true` 方式派生**——后台派生保证 spawn 结果返回 agentId，且会话可被 SendMessage 续联（第 5 步闭环的机制前提）。传：任务包 + 全部到场候选（2–3 份）全文，标注 候选1/2/…，**不透露**各自来自哪个 proposer 定义或模型（候选自评格式已统一，无泄露源）。

**记下 agentId。** 终稿的切割锚点：定位「## 聚合说明」（修订轮为「## 修订说明」）标题及其**紧邻上方**的那条 `---`——该线之前是终稿全文（终稿正文自身含水平线也不受影响），之后的说明供你审阅、交付用户前剥离。

## 第 5 步 · QA 闭环（MoA 专用路径）

**交检版本 = 剥离聚合/修订说明后的终稿**（qa-checker 评的应是用户将收到的东西）；聚合说明可作为背景放进委派 prompt 的上下文段。委派时注明：**「MoA 模式：修订执行者是 moa-aggregator（会话保活），必修项请写成自包含、可直接转发」**。

**轮次定义：一轮 = 一次「aggregator 修订 + qa-checker 复检」；首次终检不计轮。** 上限 3 轮（qa-checker 全程最多被调 4 次）。按 verdict 行动：

- **PASS** → 交付，末行 `[QA-PASS]`。
- **PASS WITH FIXES** → SendMessage 把必修项**原文**发给 aggregator 的 agentId（不重跑 proposer——这是 MoA 闭环与普通闭环的核心差异）→ 拿修订稿。若必修项不涉及事实断言 → 修订后可直接交付，末行同样以 `[QA-PASS]` 收口（verdict 属过检语义且必修项已执行）；涉及事实 → 复检（与 qa-checker 自身协议一致）。
- **FAIL** → 同上转发修订，但**必须**复检（委派时注明第几轮 + 上轮必修项）。
- 3 轮用尽仍不过 → 如实呈现剩余问题让用户裁决（与全局 QA 规则一致），末行写 `[QA-EXEMPT: MoA 闭环 3 轮未收敛，剩余问题已如实呈报]`——此时不得写 [QA-PASS]，诚实优先。
- 回退：若 SendMessage 无法送达（aggregator 会话不可续），重新后台派一个 `moa-aggregator`，传任务包 + 全部到场候选 + 上一版终稿 + QA 必修项——效果等价，只是多花一次调用。

## 交付纪律

- 交付时向用户一句话声明：用了 MoA、什么档位、QA 走了几轮（真实性要求，不可省略）。
- 交付前确认已剥离 `---` 之后的聚合/修订说明。
- 成本自觉：一次 MoA ≈ 6+ 个重型 agent 调用（scout 1 + proposer 3 + aggregator 1 + qa 1，闭环每轮再 +2；对冲替补仅慢尾偶发 +1）。只在 scout 路由判「启用」或用户显式触发时使用，绝不因为「顺手」自动全开。

## 资源

- `references/design-rationale.md` — 论文依据、设计决策记录、档位 ADR、边界与已知偏差（改本 skill 前必读）
- `scripts/moa-fanout.workflow.js` — 第 2-3 步 fan-out 段的 Workflow 确定性编排脚本（路径 A 的执行体；改它须同步 SKILL 第 2 步叙述）
- `scripts/similarity_check.py` — 候选同质化体检（stdlib，零 token）
- `evals/evals.json` — 回归测试用例（改 skill 后按 skill-creator 流程跑）
````

## 14.Y 2026-07-13 Cursor 误触发热修（磁盘直读）
> 覆盖 §4.4 qa-gate.sh 与 §4.7 prd-sync-gate.sh 的现行磁盘版本。

### `~/.claude/hooks/qa-gate.sh`

```
#!/bin/bash
# Stop hook: 后置 QA 准出门 (qa-gate) + 运行时遥测 (L1)
#
# 作用: 主 agent 每次想结束回合时拦一道——交付前必须就"质检"表态，二选一并在回复"最末一行"写标记:
#       ① 实质交付 → 委派 qa-checker 终检，PASS 后写 [QA-PASS]
#       ② 无需检(纯查询/一句话/闲聊/琐碎机械/用户明说别检) → 写 [QA-EXEMPT: 理由]
#       未表态 → block 拉回，注入 reason 强制处理。
#
# 设计哲学(对应 Alfie 需求): "强制"在流程层(本 hook 在"结束"这个确定性卡点拦截),
#       "克制"分两层——主 agent(有完整上下文, 判断这次要不要检) + qa-checker(自身 PASS/FAIL)。
#       关键: 不为闲聊/查询起 Opus subagent —— 主 agent 判定无需检时直接 [QA-EXEMPT] 放行。
#
# 与前置对称: research-gate.sh(UserPromptSubmit) + qa-gate.sh(Stop) 构成"双门"。
#
# 标记检测: 行首锚定(^\s*\[QA-...)，与 CLAUDE.md "标记单独写在最末一行" 对齐;
#       句中引述 [QA-PASS] 等字样(如讨论本机制时)不会被误判放行。
#
# 防循环: ① stop_hook_active=true(已在 block 后的 continuation) → 放行, 只催一次不死缠。
#         ② 优先读官方 last_assistant_message 字段; 缺失时回退解析 transcript。
#
# 遥测(L1): 判定同时, 在 python 内用 json.dumps 写一行到 ~/.claude/dual-gate/gate-events.jsonl。
#       用 json.dumps(非 bash 字符串拼接)→ session_id 含特殊字符也不会损坏 JSON 行;
#       UTC 时间戳在 python 内生成(无外部 date 依赖); 写失败静默——对门 stdout/decision/exit 零副作用。
#       decision: pass([QA-PASS]) / exempt([QA-EXEMPT]) / block(无标记被拦) /
#                 skip_continuation(stop_hook_active 续跑放行) / skip_noop(异常/无 transcript)。
#
# 机制: 检测到表态标记 → exit 0 放行; 否则 → exit 0 + JSON {decision:block, reason}。

INPUT=$(cat)

DECISION=$(printf '%s' "$INPUT" | python3 -c '
import sys, json, re, os
from datetime import datetime, timezone

def emit(decision, sid=""):
    # 先写遥测(独立文件, json.dumps 序列化, 失败静默), 再把 decision 交给 bash
    teldir = os.path.expanduser("~/.claude/dual-gate")
    if os.path.isdir(teldir):
        try:
            line = json.dumps({
                "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "event": "qa_gate",
                "decision": decision,
                "session_id": sid or "",
            }, ensure_ascii=False)
            with open(os.path.join(teldir, "gate-events.jsonl"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
    print(decision)

try:
    d = json.load(sys.stdin)
except Exception:
    emit("skip_noop"); sys.exit()
if not isinstance(d, dict):
    emit("skip_noop"); sys.exit()

sid = d.get("session_id", "") or d.get("conversation_id", "") or ""
if not isinstance(sid, str):
    sid = ""

if d.get("stop_hook_active"):
    emit("skip_continuation", sid); sys.exit()

# Cursor 载荷识别: Cursor stop 用 loop_count / conversation_id, 且通常无 Claude 的 last_assistant_message。
# 若本 hook 被误挂到 Cursor 会话, 不得按 Claude 语义无限 block(Cursor 自有 qa-gate)。
is_cursor = ("loop_count" in d) or (
    isinstance(d.get("conversation_id"), str) and d.get("conversation_id")
    and not (isinstance(d.get("last_assistant_message"), str) and d.get("last_assistant_message"))
)
if is_cursor:
    # 若 Cursor 状态文件已有表态标记, 按标记记遥测后放行; 否则直接 skip, 交给 Cursor 门处理
    try:
        sf = os.path.expanduser("~/.cursor/dual-gate/state/" + sid + ".last.txt")
        if sid and os.path.isfile(sf):
            with open(sf, encoding="utf-8") as f:
                ct = f.read()
            m = re.search(r"^\s*\[QA-(PASS|EXEMPT)", ct, re.M)
            if m:
                emit("pass" if m.group(1) == "PASS" else "exempt", sid); sys.exit()
    except Exception:
        pass
    emit("skip_noop", sid); sys.exit()

MARKER = re.compile(r"^\s*\[QA-(PASS|EXEMPT)", re.M)  # 行首锚定 + 多行
def verdict(text):
    m = MARKER.search(text or "")
    if not m:
        return "block"
    return "pass" if m.group(1) == "PASS" else "exempt"

# 优先: 官方 last_assistant_message(主 agent 最终回复, 不含 subagent sidechain)
lam = d.get("last_assistant_message")
if isinstance(lam, str) and lam:
    emit(verdict(lam), sid); sys.exit()

# 回退: 解析 transcript, 取"最后一条带 text 的非 sidechain assistant 消息"
tp = d.get("transcript_path", "")
if not tp:
    emit("skip_noop", sid); sys.exit()
last_text = ""
try:
    with open(tp, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            if o.get("type") != "assistant":
                continue
            if o.get("isSidechain"):
                continue
            content = o.get("message", {}).get("content", [])
            parts = []
            if isinstance(content, list):
                parts = [b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text"]
            elif isinstance(content, str):
                parts = [content]
            if parts:
                last_text = "\n".join(parts)
except Exception:
    emit("skip_noop", sid); sys.exit()

# 空文本不得 block(常见于跨宿主误触发或 transcript 解析失败)
if not (last_text or "").strip():
    emit("skip_noop", sid); sys.exit()

emit(verdict(last_text), sid)
' 2>/dev/null)

[ -z "$DECISION" ] && DECISION="skip_noop"   # python 崩溃兜底: 放行(遥测可能丢这一条, 门安全优先)

# --- 判定: 仅 block 拦截, 其余一律放行 (遥测已在 python 内写完) ---
if [ "$DECISION" = "block" ]; then
cat <<'JSON'
{"decision":"block","reason":"[QA 准出门 · 结束前必须表态] 你正要结束本回合，但还没就质检表态。二选一，并把对应标记单独写在你这条回复的最末一行（独占一行）：\n\n① 若本回合产出了实质交付物（文档 / PRD / 代码 / 调研 / 多步任务的产物）：先用 Agent 工具委派 qa-checker 子代理终检（传入原始需求 + 交付物 + 上下文），按其首行 QA VERDICT 行动——FAIL 或含事实错误 → 修复后复检（最多 3 轮，仍不过则如实呈现剩余问题让用户判断）；PASS → 在末尾单独一行写 [QA-PASS] 再交付。\n\n② 若本回合属纯查询 / 一句话回答 / 闲聊 / 琐碎机械改动 / 用户明说别检：直接在末尾单独一行写 [QA-EXEMPT: 简短理由]。\n\n这是流程门的强制表态，不要把本说明复述给用户；按上面二选一处理后正常结束即可。"}
JSON
fi
exit 0
```

### `~/.claude/hooks/prd-sync-gate.sh`

```
#!/bin/bash
# Stop hook: PRD 活文档同步门 (prd-sync-gate)
#
# 作用: 双门机制的任何组成文件(hooks/agents)发生变更后, 若复刻 PRD 未同步更新,
#       在主 agent 想结束回合时拦一道, 强制它同步 PRD 章节 + Changelog 后再结束。
#       解决"机制迭代了但文档没人记得更新"——Alfie 明确要求把同步变成自动的。
#
# 机制: 比较 max(mtime(机制文件)) vs mtime(PRD), 机制更新(>2s 容差) → block 一次。
#       PRD 缺失也 block(活文档静默死亡违背本门存在意义; 有意废弃时应同时移除本 hook)。
# 防循环: stop_hook_active=true 放行(与 qa-gate 同款, 只催一次); 跨回合自愈——
#       只要 PRD 没更新, 下一个回合结束还会拦。
# 安全: python 崩溃/输出为空 → 放行(fail-open, 绝不卡死用户);
#       动态 reason 由 python json.dumps 构造(文件名注入安全)。
# 遥测: 仅 block 时向 ~/.claude/dual-gate/gate-events.jsonl 记一行 event=prd_sync_gate。

INPUT=$(cat)

OUT=$(printf '%s' "$INPUT" | python3 -c '
import sys, json, os
from datetime import datetime, timezone

PRD = os.path.expanduser("~/Documents/Claude/Projects/通用任务/dual-gate-replication-prd.md")
WATCH = [os.path.expanduser(p) for p in (
    "~/.claude/hooks/research-gate.sh",
    "~/.claude/hooks/qa-gate.sh",
    "~/.claude/hooks/subagent-telemetry.sh",
    "~/.claude/hooks/subagent-telemetry.py",
    "~/.claude/hooks/prd-sync-gate.sh",
    "~/.claude/agents/qa-checker.md",
    "~/.claude/agents/research-scout.md",
    "~/.claude/agents/moa-proposer-a.md",
    "~/.claude/agents/moa-proposer-a-opus.md",
    "~/.claude/agents/moa-proposer-b.md",
    "~/.claude/agents/moa-proposer-b-opus.md",
    "~/.claude/agents/moa-aggregator.md",
    "~/.claude/skills/moa/SKILL.md",
    "~/.claude/skills/moa/references/design-rationale.md",
    "~/.claude/skills/moa/scripts/moa-fanout.workflow.js",
)]
TOL = 2  # 秒, 避免同回合写入的 mtime 抖动

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit()
if not isinstance(d, dict) or d.get("stop_hook_active"):
    sys.exit()

# Cursor 载荷: 有 loop_count 或 conversation_id 且无 Claude stop_hook_active 语义时, 不由本门处理
if ("loop_count" in d) or (
    isinstance(d.get("conversation_id"), str) and d.get("conversation_id")
    and "stop_hook_active" not in d
):
    sys.exit()

exist = [p for p in WATCH if os.path.isfile(p)]
if not exist:
    sys.exit()                                   # 机制未安装, 无同步义务

stale = []
prd_m = os.path.getmtime(PRD) if os.path.isfile(PRD) else None
for p in exist:
    if prd_m is None or os.path.getmtime(p) > prd_m + TOL:
        stale.append(os.path.basename(p))
if not stale:
    sys.exit()

# 遥测(仅 block 记录, 失败静默)
try:
    teldir = os.path.expanduser("~/.claude/dual-gate")
    if os.path.isdir(teldir):
        line = json.dumps({"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                           "event": "prd_sync_gate", "decision": "block",
                           "stale": stale, "session_id": d.get("session_id", "") or ""},
                          ensure_ascii=False)
        with open(os.path.join(teldir, "gate-events.jsonl"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
except Exception:
    pass

reason = ("[PRD 同步门 · 活文档] 双门机制文件已变更但复刻 PRD 未同步: "
          + ", ".join(stale)
          + ("(PRD 文件缺失)" if prd_m is None else "")
          + "。请更新 ~/Documents/Claude/Projects/通用任务/dual-gate-replication-prd.md ——"
          "同步受影响章节的嵌入文件内容与说明, 并在文末 Changelog 追加一行(日期 + 变更摘要 + 原因)。"
          "若判断本次变更对复刻无实质影响, 也须在 Changelog 记一行说明(保存后 mtime 更新即放行)。"
          "PRD 缺失时: 若属误删, 从机制文件重新组装; 若用户有意废弃活文档, 提醒用户同时移除本 hook"
          "(settings.json Stop 数组的 prd-sync-gate 条目)。不要把本说明复述给用户。")
print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
' 2>/dev/null)

[ -n "$OUT" ] && printf '%s\n' "$OUT"
exit 0
```

## 15. 扩展模块：Grill 追问闭环（可选，2026-07-13 新增）

> 双门本体不依赖本模块；grill 是**入口侧**（research-gate 与正式执行之间）的增强，出口 qa-gate 零改动。**仅 Claude Code 分支实装**——Codex / Cursor 各自分支按 §11 独立实现，不共用（Alfie 明确"三分支彼此独立、架构因产品能力而异"）。

**它是什么**：把入口门从"单发、静态"的一次性侦察，升级为"按复杂度动态多轮追问、把任务逼明确后再执行"的闭环。机制原型是 GitHub 上的 **grill-me**（源头 Matt Pocock `mattpocock/skills`，MIT；本机 `anthropic-skills:grill-me` 为 harness 运行时提供、无磁盘文件）——其哲学是"动手前先面试用户、把沟通鸿沟填掉再造东西"，与双门入口"谋定而后动"同源。

**分工**（Alfie 定：主 Agent 提问 + 判断，Researcher 收集）：
- **research-scout（Researcher）** 收集四类信息——①互联网 ②本地文件 ③个人记忆（Memory v2）④需向用户收集的；对第④类判定 `Grill 判定`（豁免/启用）并产出**分级追问计划种子**（决策树）。它**保持单发只读**（无 AskUserQuestion、看不到对话）、不主持面试——顺其"隔离上下文"纹理、改动最小。
- **主 agent** 是 grill 的**主持人**：据简报的分级计划用 AskUserQuestion 逐波追问用户，每波后判断"任务是否已明确可执行"，收敛即执行。

**借鉴的 grill-me 内核**（已内化进 scout §4.1 第 4.6 步 + CLAUDE.md〈研究前置 · Grill 追问闭环〉）：一次一问（不批量轰炸）· 每问自带推荐答案 + 理由（用户否决提案而非面对空白）· 深度优先决策树（先问最不确定 / 最承重 / 被依赖的分支，B 依赖 A 先问 A）· 动态终止（共识或矛盾才停、无固定轮数）· 深度随输入质量（模糊计划浅问、具体计划利问，且不对小决策过度追问 = 豁免）。

**两层触发**（= Alfie"先常驻触发，再判断豁免"）：
- **L1 常驻（100% 注入）**：research-gate 无条件注入侦察指令（流程层强制、现状流程一字不改）；委派由主 agent 判断执行（§1.3 软触发语义），委派率由 reconcile.py 对账（§9-2/§9-6 第五指标）。
- **L2 Grill（按复杂度豁免 / 分级）**：scout 简报多输出 `Grill 判定`；主 agent 据此决定是否起多波追问。**与"强制在流程层、克制在内容层"同构**——base 侦察是流程层强制，grill 深浅是内容层克制（和 §14 MoA 路由前置到 scout 是同一手法）。

**分级激进档**（Alfie 2026-07-13 选定；反转 grill-me 的用户手动触发为"按复杂度自动升级"）：

| 复杂度 × 风险 | 波数上限 | 说明 |
|---|---|---|
| 琐碎 / 明确 | 豁免 | scout Triage 秒退或 Grill=豁免，零打断 |
| 简单 | ≤1 轮 | 就最承重的 1 条缺口问一次 |
| 中等 | 1–2 波 | 波间递减，无新承重分支即停 |
| 复杂 / 高风险 | 最多 ~3 波（累计 ≤6–8 问） | 只有高风险不可逆 · 对外承诺类才值得逼近上限 |

克制仍是默认引力：能自己填的绝不问用户（1 个 user decision ≈ 30K tokens），宁可几波精准追问、不做问卷轰炸、也不无谓追问简单任务。

**事件流**（发生在 research-gate 与执行**之间**；出口双门不变）：
```
research-gate 注入 → 委派 research-scout（现状侦察 + Grill 判定 + 分级计划）
  → 简报回主 agent
  ├─ Grill=豁免 → 直接执行（或就 ≤1 承重缺口问一次）
  └─ Grill=启用 → 主 agent 逐波追问用户（一次一问 · 带推荐答案 · 按依赖序）
       → 每波后判断"够明确了吗" → 够 → 执行 / 不够且未到上限 → 下一波
       → 用户答案解锁新可查事实 → 起一次定向补查（新 scout / 直接检索）
  → 任务明确 → 进入正式执行 →（后续照旧走出口 qa-gate）
```

**接线（改了什么；无新增 文件 / hook / agent）**：
- `research-scout.md`（§4.1 嵌入副本已同步）：新增第 4.6 步「Grill 判定 + 分级追问计划」；开篇"两件事"重构为四类信源框架；输出契约结论加 `Grill 判定` 行、§二「缺口清单」升级为「分级追问计划」（波次 / 依赖 / 推荐答案）；**并顺手修复现状 bug——信源路由补进 Memory v2（`search_memory.py`）**，此前 scout 只覆盖 ①②、漏了 ③记忆（qa-checker 一直有、scout 无，本次对齐）。
- `research-gate.sh`（§4.3 嵌入副本已同步）：注入文本的"返回处理"分支从"缺口清单 → 问一次"升级为 grill 闭环控制流（细节指向 CLAUDE.md、保持每回合注入精简；改后实测 JSON 合法、additionalContext ~507 字符）。
- `CLAUDE.md`：新增〈研究前置 · Grill 追问闭环〉行为协议（主 agent 克制层完整规格；CLAUDE.md 不在 prd-sync WATCH 内，故全文嵌入本节末尾、复刻以此为准）。
- **hooks / agents 零新增**：不加新门、不加新 subagent；**评估后不把 scout 改成"可反复调用的面试官"**（那逆其只读隔离纹理、成本更高）。prd-sync-gate 的 WATCH 列表**无需扩展**（改动的 research-scout.md / research-gate.sh 本就在列）。

**ADR 摘要**：
1. **主 agent 主持、scout 保持单发只读**（而非把 scout 重构成有状态面试官）——只有主 agent 有 AskUserQuestion + 完整对话上下文；scout 是隔离上下文、物理上开不了活面试。顺纹理、改动面最小（Alfie 原话"主 Agent 提问 + 判断"直接背书此分工）。
2. **base 自动常驻 + grill 按复杂度自动升级**（反转 grill-me 的 `disable-model-invocation` 手动触发）——有意适配，与"强制在流程层"一致；代价是偶发对中等任务多问，用分级上限 + 克制引力压住。
3. **grill 是扩展模块、不进 §11 A–E 核心契约**——多轮追问依赖 AskUserQuestion 这类跨分支不一致的能力；像 MoA 一样只在 Claude Code 分支实装，§11 补降级段给未来复刻。
4. **与 MoA 正交**：grill 问清"要做什么"（入口澄清），MoA 决定"怎么写"（执行模式）；两者都是 scout 前置判定，顺序上 grill 在前。

**复刻指引**：先装双门（§7）；grill 为可选叠加——按上方"接线"对 §4.1（research-scout.md）、§4.3（research-gate.sh）的嵌入副本落盘，并把下方 CLAUDE.md 段并入目标环境的 CLAUDE.md / 等价常驻指令。无 AskUserQuestion 的分支按 §11 grill 降级段处理。agent 与 hook 均可热加载（改完新开会话最稳）。

### `~/.claude/CLAUDE.md` 新增段〈研究前置 · Grill 追问闭环〉（全文嵌入；此段不在 prd-sync WATCH 内，复刻以本嵌入为准）

````markdown
## 研究前置 · Grill 追问闭环（准入 Gate 的克制层）

入口门 `research-gate.sh`（UserPromptSubmit）**100% 常驻注入**"先侦察再执行"——双门入口侧的"强制"层；**克制**在内容层，两层触发（="先常驻触发，再判断豁免"）：
- **L1 常驻（100% 注入）**：新任务 100% 被注入侦察指令；是否委派由主 agent 判断执行（延续性追问/闲聊不重复委派、scout 不可用则跳过），委派率由 `~/.claude/dual-gate/reconcile.py` 对账度量（周检）。
- **L2 Grill（按复杂度豁免/分级）**：scout 简报的 `Grill 判定` = `豁免` 或 `启用（N 波·M 问）`。**你（主 agent）是 grill 主持人**——scout 无 AskUserQuestion、看不到对话，只产"分级追问计划种子"；提问与"是否已明确可执行"的判断都在你。

**Grill=启用 的闭环（借 grill-me 哲学 · 分级激进档）**：
1. **一次一问 / 一小波**（AskUserQuestion，别一次甩一堆）；**每问自带推荐答案 + 理由**（让用户否决提案而非面对空白）；**按依赖/承重排序**（B 依赖 A 先问 A，先啃最不确定的承重分支）。
2. **每波后判断**"任务是否已明确到可开始执行"——够了立即停，不硬凑轮次（动态终止 = 克制）。
3. **轮次上限（复杂度×风险）**：琐碎豁免 / 简单 ≤1 轮 / 中等 1–2 波 / 复杂高风险最多 ~3 波（≤6–8 问）；只有高风险不可逆·对外承诺才值得逼近上限。
4. **答案回灌**：用户回答解锁了新的可查事实 → 起一次定向补查（新 scout 或直接检索），别拿旧简报硬套。
5. **收敛即执行**：关键分支锁定 → 简短复述已定决策 → 执行；撞出矛盾 → 摆给用户裁决。

**Grill=豁免**：缺口 0 → 直接执行；缺口 ≤1 且非承重 → 就那条问一次即可。

> **克制仍是默认引力**：能自己填的绝不问用户（1 个 decision ≈ 30K tokens）；宁可几波精准追问，不做问卷轰炸，也不无谓追问简单任务。grill 是 Claude Code 分支入口增强，Codex/Cursor 各分支独立实现（PRD §11/§15）；与 MoA 正交——grill 问清"做什么"，MoA 决定"怎么写"。
````

## Changelog（新在上）

- **2026-07-24 v1.8** — 产品能力榨干轮（Workflow / scheduled-tasks / Memory 回路）+ 三发定档澄清。**①Workflow 化**：新增 `~/.claude/skills/moa/scripts/moa-fanout.workflow.js`（fan-out 段确定性编排：三发后台并行 + 收集阶梯 + 对冲 + similarity 体检 schema 化，node --check 校验通过）；SKILL.md 升 v1.6.0——第 2 步拆路径 A（Workflow 默认，skill 指示 = 合法显式 opt-in）/ 路径 B（手动 fallback 全文保留）；外层看门狗职责归主会话（Monitor ~35min 到点 → TaskStop workflow → journal.jsonl 捞已完成候选 → 转路径 B，断点恢复不重跑）。**②三发定档澄清（更正 v1.7 误读）**：业主"加一个独立 proposer"原意为"第三实例独立成 sub-agent 定义"（即 v1.5 拆 a-opus 方向）而非加第 4 发——v1.7 的四发矩阵回收；业主定档三发 A/A/B = a·sonnet·max + a-opus·opus·xhigh + b-opus·opus·xhigh（Sonnet 保 max 不变，失控暴露面 2→1 发，成本回 ≈6 调用）；`moa-proposer-b`（sonnet 档）转备用定义（保留、不删、仍在 WATCH）；对冲规则特化：缺 a 补 a-opus 实例（不同资源池）、缺 opus 档同定义重试（瞬时错误语义）。**③周检自动化**：scheduled-tasks MCP 建持久任务 `dual-gate-weekly-reconcile`（cron 周一 10:17 + 调度 jitter ≈10:21 生效，落盘 ~/.claude/scheduled-tasks/；跑 reconcile → 新增违规才 PushNotification → §9-7 观测窗核对 → 回写 runbook fact）——O1 的"谁来跑"最后一环闭合；CronCreate 经查为 session-only 不适用，弃。**④Memory 回路**：新增 Memory v2 fact `f-dualgate-moa-runbook`（global/project_state/，运行参数 + 每周快照，周检任务自动更新）——遥测→记忆的反向回路首次接通。§4.1/§14.X 六个嵌入按磁盘程序化重组装（§13-5 方式）；§14 叙述（它是什么/事件流/文件清单/复刻指引）同步；design-rationale 升 v1.6.0（§2c 两段式决策记录含误读更正）；CLAUDE.md moa 快查行更新。原因：Alfie 指令"把 Workflow 用起来、榨干产品能力优化效果与稳定性"+ 中途澄清三发原意。**终检收口（PASS WITH FIXES 三必修）**：①三发数字型残留 7 处清零（design-rationale §2c 阶梯重写为现行三发语义并标注 v1.5.0 历史、§2c 标题去"四发矩阵"、§2 表注、§6"2–3 候选"；SKILL 第 3/4 步与 aggregator"3–4 份"→"2–3 份"）；②moa-fanout.workflow.js 接入活文档体系（全文入 §14.X 嵌入 + prd-sync WATCH 增补——moa 侧共八个，§4.7/§14.Y 嵌入同步）；③未实跑披露（design-rationale v1.6.0 条目 + §9-7 挂"路径 A 首跑复盘"）。顺手：周检时间口径统一 cron 10:17+jitter；路径 B 竞速残句清理（掉队者补发前已 TaskStop，替补无竞速对象）；hedge 扰动按对冲/重试语义分支（重试不加扰动）；design-rationale §2c 历史注后悬空的四发时代成本句（"快乐路径 +1 重调用"）并入历史注并标注作废——三发快乐路径零新增成本（该文件无 PRD 全文嵌入，仅此留痕）。
- **2026-07-24 v1.7.1** — v1.7 终检收口（qa-checker PASS WITH FIXES 三必修）：① 3→4 一致性 sweep——research-scout（MoA 路由成本基准 ≈6→7）、SKILL（mixed 变体行/忠实·省额度档"三个 spawn"→四个/补采替换规则泛化为 N-agnostic/收集阶梯补"<2 放弃 MoA 单发声明"极端末路）、proposer a/a-opus/b 的 body 首段与 description 改 N-agnostic 四发矩阵措辞（对齐 b-opus 示范）、aggregator"通常 3 份"→3–4 份、design-rationale §2/§4/§5/§6（含复刻文件清单补 b-opus、WATCH 段修正"本文件不在 watch"的 07-16 遗留错误）；对应 §4.1/§14.X 嵌入全部字节重同步。② evals.json eval 1/eval 3 断言更新至四发后台+看门狗+收集阶梯语义（旧断言会把正确执行 v1.5.0 判 FAIL）。③ §2c 事实修正：失控概率表述从简报笔误"~50%（4 窗 2 恢复）"改为取证实况"3 次运行全部首窗撞满、仅 1 次靠续窗恢复（未恢复率 2/3，A 补跑保守计未恢复）"；"推翻 07-16 审计 N+1 否决"的出处修正为"本轮 scout 简报手段清单的初判否决"（07-16 无书面否决记录，溯源诚实）。原因：落地终检抓出的一致性残留与两处事实表述缺陷。复检收口（第 2 轮）：SKILL 第 5 步 SendMessage 回退行「3 候选」→「全部到场候选」（含 §14.X 镜像，复检唯一漏网）；design-rationale §2 表 persona 措辞四发化（建议项顺手）。QA 判定免第三轮复检。
- **2026-07-24 v1.7** — MoA 稳定性改版（事故驱动：07-23 社会学会话 Sonnet·max proposer 思考失控 ×3/3 + 前台 barrier 致 13 小时冻结，取证全链见 moa design-rationale §2c 新 ADR）。SKILL.md 升 v1.5.0：第 2 步改「四发矩阵 + 全后台派生 + Monitor 看门狗（~30min）+ 收集阶梯（4/4 全用 N=4 → 到点 ≥3 即聚合 + TaskStop 掉队者 → <3 对冲替补 opus·xhigh ×1 轮 → 末路 N=2 声明降级）+ 错误/挂死分流」；新增第 4 发 `moa-proposer-b-opus.md`（opus·xhigh，业主"加一个 proposer"提案的落地——冗余 × N=4 多样性双重作用，Cost-Aware Speculative EV 背书、推翻 07-16 对事前 N+1 的低失败率否决）；4 个 proposer 定义统一加规则 5「输出纪律」软护栏（thinking 只规划不起草、先骨架后充实）。业主决策：Sonnet effort **保 max 不变**（反转"回 xhigh"提议，编排层吸收失控风险）。b-opus 入 WATCH（moa 侧共七个；§4.7/§14.Y 嵌入已同步）；§4.1 scout 档位建议行、§14 叙述/事件流/文件清单/复刻指引、§14.X 全部 proposer 嵌入 + 新增 b-opus 嵌入 + SKILL 嵌入均已同步；CLAUDE.md moa 快查行更新（不在 WATCH）。外部依据：Dean & Barroso hedged requests（CACM 2013）、Anthropic multi-agent 工程实践、MAST（arXiv:2503.13657）。原因：Alfie 三点指令——review 执行情况、修并行 proposer 稳定性（效果优先）、结合外部最佳实践。
- **2026-07-16 v1.6** — MoA 深度审计（审计 2026-07-15、落地 2026-07-16；本机首次完整 MoA run：3 候选 diverse 0.153 + Fable·max 聚合 + QA 1 轮修订）9 项优化落地/裁决。**O1** 新增 `~/.claude/dual-gate/reconcile.py`（§9-2 配方代码化：裸 pass 清单/FAIL 抢跑告警/入口疑似漏派/基线当期值/grill 观测窗；只读离线周检；首跑抓出 dd748544 ×2 真裸 pass + fa6d68e2 一例「FAIL 后未复检先写 PASS」——首版判定的去重次序缺陷经落地终检 QA 复核修正，prior 检查改用原始 verdict 事件）。**O2** 入口宣称对齐实测：CLAUDE.md〈Grill〉L1 从"不可豁免/100% 触发"改为"100% 注入 + 委派由主 agent 判断"（§15 叙述与嵌入已同步；对齐 §1.3 软触发语义）。**O3** 双源接线：§7 步骤 3 与 §4.4/§4.7 标题下补"以 §14.Y 现行版为准"警示、§14 矛盾句（"不二次嵌入"）修正——消除复刻装出无 Cursor 防护旧版的陷阱。**O4** design-rationale §2b 补录"评审独立性"已知权衡（arXiv:2404.13076 self-preference；不改档，结构性缓解叙事）。**O5** 遥测测试行 5 条 + fcfd7076 装机簇共 35 行归档至 `gate-events.install.jsonl`（不删除留痕）；§8 补测试 sid `test-` 前缀约定；Changelog 排序统一新在上。**O6** prd-sync WATCH 增 design-rationale.md（第 13 个文件；§4.7/§14.Y 嵌入已同步）；§6 补 CLAUDE.md 刻意不入 WATCH 的理由。**O7**（Alfie 委托查证后裁决走路径②）：全盘搜索确认迁移前旧遥测不存在于本机 → §12 加数据溯源注 + 五处活体引用（:3 来源行/§1.2/§1.3/§9-6/ADR#2）改写为"迁移前环境"口径，Changelog v1.0 条目作为历史记录保留原样。**O8**（授权代定）：§9 新增第 7 条"扩展模块自证观测窗"——MoA N=3 忠实版对照、Grill enabled 首触发复盘、evals 下次变更复跑，自然积累。**O9**（授权代定）：**暂缓**——在线遥测埋点（continuation_marker/subagent_unresolved）待 reconcile.py 数据证明需要后再动最敏感 hook，克制清单留档。审计报告全文见 `2026-07-15_agent-loop-dual-gate-audit.md`。原因：Alfie 指令 MoA 深度审核并优化架构（设计层 + 落地层），拍板项 O7 委托查证、O8/O9 授权代定。
- **2026-07-15 v1.5** — subagent 思考深度分档（Alfie 选定）：① research-scout 加 `effort: max`（此前未钉、随会话浮动；§4.1 嵌入已同步）；② MoA proposer effort 分档——Sonnet 档（a / b）xhigh→max，Opus 档 A 实例拆为独立定义 `moa-proposer-a-opus.md`（model: opus + effort: xhigh，body 与 a 逐字一致；因 harness Agent 工具 spawn 只能覆盖 model 不能覆盖 effort，替代旧的「spawn 覆盖 opus」方案）。SKILL.md 升 v1.4.0（第 2 步 spawn 清单 / 档位表 / 降级梯 step 2；§14.X 嵌入已同步）；prd-sync-gate WATCH 增 a-opus（§4.7/§14.Y 嵌入已同步）；§14 叙述（它是什么 / 文件清单 / 复刻指引 / WATCH 计数）随之更新；moa design-rationale.md 记 v1.4.0 一行。aggregator / qa-checker 保持 inherit+max 不变。原因：Alfie 要求 Research Squad 思考深度钉 max；MoA proposer Sonnet 用 max、Opus 4.8 用 xhigh。
- **2026-07-14 v1.4.1** — Grill 判定遥测补全：`subagent-telemetry.py` 新增 `grill_verdict()`，在 `research_scout_verdict` 事件并入 `{grill: exempt/enabled/unparsed, grill_waves: N}`（§4.6 嵌入副本已同步）；§9 schema 表对应行更新。解析用负向判定（有数字波数判 enabled、只剩豁免判 exempt、模板未填两词并存判 unparsed），无 Grill 行的旧简报返回空、向后兼容；纯观测零 stdout 强制 exit 0 不变（§10 ADR #4）。12 项单测通过、`research_verdict` 零回归、wrapper 安全。原因：v1.4 新增的 Grill 决策层此前无独立遥测，补齐以复盘分级激进档实际分布（用户经后台任务触发）。
- **2026-07-13 v1.4** — 新增扩展模块 §15：Grill 追问闭环（入口侧动态多轮追问，借 grill-me 哲学 / Matt Pocock，MIT）。research-scout 新增第 4.6 步「Grill 判定 + 分级追问计划」、开篇重构为四类信源框架、输出契约加 `Grill 判定` 行 + §二缺口清单升级为分级追问计划，并修复信源路由漏 Memory v2 的现状 bug（§4.1 嵌入副本已同步）；research-gate.sh 注入"返回处理"分支升级为 grill 闭环控制流（§4.3 嵌入副本已同步，实测 JSON 合法）；CLAUDE.md 新增〈研究前置 · Grill 追问闭环〉行为协议（§15 末尾全文嵌入）；§11 补 grill 跨分支降级段；§1.4/§2 同步。分级激进档（Alfie 选定）：简单≤1轮 / 中等1–2波 / 复杂高风险≤3波≤6–8问，克制仍是默认引力。hooks/agents 零新增、prd-sync WATCH 无需扩展。仅 Claude Code 分支实装，Codex/Cursor 各自独立。原因：Alfie 要求主 Agent↔Researcher 借 grill-me 哲学交互——先常驻触发再判断豁免、轮次随复杂度动态。
- **2026-07-24 v1.3.2 对账** — picker 整理任务为 10 个 ai-automation 参考技能的 SKILL.md 增加 `user-invocable: false`（仅隐藏 "/" 列表手动入口，模型侧调用与内容零变化；lark 27 个尝试后已全量还原为出厂状态）。双门机制文件（hooks / research-scout / qa-checker / moa 套件）零改动，对复刻无实质影响。原因：prd-sync-gate 按 SKILL.md mtime 对账，记行放行。
- **2026-07-13 v1.3.2** — qa-gate/prd-sync-gate 增加 Cursor 载荷识别：遇 loop_count/conversation_id 时放行并优先读 ~/.cursor/dual-gate/state 标记；避免 Claude 门在 Cursor 会话上无限 block。原因：同机双宿主 hook 误触发导致 QA 门死循环。
- **2026-07-13 v1.3.1** — 同步 WATCH 漂移：§4.1 research-scout 档位建议行对齐磁盘；新增 §14.X 全文嵌入 moa-proposer-a/b、moa-aggregator、moa/SKILL.md（此前 §14 仅列路径）。hooks 与 qa-checker 嵌入仍与磁盘一致。过程中曾误截断本文档，已从 dual-gate-moa 目录 v1.3 备份恢复后再同步。原因：prd-sync-gate 活文档对账。
- **2026-07-04 v1.3** — qa-checker 的 model 从写死 `opus` 改为 `model: inherit` + `effort: max`（§4.2 嵌入副本 + 宿主适配注释已同步）；MoA aggregator 同改 inherit（§14 描述 + 文件清单 + 复刻指引已同步）。两者继承主会话当前最强档，随 `/model` 动态跟随。moa skill 侧升至 v1.3.0，新增「模型策略」段 + ADR §2b（Fable→Opus→Sonnet 降级梯）。原因：Alfie 要求模型版本免写死（迭代免维护）+ 触限可优雅降级。注意 qa-checker 是双门共享组件——本改动影响所有实质交付的终检模型档（轻任务走 [QA-EXEMPT] 不受影响）。
- **2026-07-04 v1.2.1** — moa-aggregator 模型策略 `fable` → `inherit` 同步：§14「它是什么」段与文件清单的 aggregator model 表述，从「最强模型 + 任何档位不降级 / model: fable」改为「继承主会话当前最强档 / model: inherit」，对齐实际 `moa-aggregator.md` frontmatter（`model: inherit`）与 moa skill description（「继承主会话当前最强档」），与 qa-checker 同款 inherit 语义。`qa-checker.md` 本次 mtime 刷新但内容与 §4.2 嵌入逐字一致、无实质差异，未改。原因：aggregator 档位从写死 fable 改为随主会话 `/model` 动态跟随（免版本维护 + 触限可降级），此前 §14 未同步。
- **2026-07-04 v1.2** — 第二轮对抗审查（5 视角）收口：prd-sync-gate WATCH 列表扩展纳入 moa-proposer-a/b、moa-aggregator、moa SKILL.md（§4.7 嵌入副本已同步；§14「hooks 零改动」表述更新为「仅 WATCH 扩展、行为逻辑零改动」）。moa skill 侧同步 15 项修复至 v1.2.0（明细见 moa design-rationale.md Changelog）：闭环末行标记语义、体检剥自评、eval 路径隔离与闭环专测、脚本头尾采样 + autojunk 修正等。smoke test 全链路已验证（SendMessage 修订闭环含两条必修项精确执行）。原因：审查确认项落地 + 活文档条款对扩展模块的覆盖补全。
- **2026-07-04 v1.1.1** — MoA 默认档改为 AB 混合版（Sonnet×2+Opus×1，Alfie 显式选定；proposer 定义 model 改 sonnet，第 2 个 A 实例 spawn 时覆盖 opus），§14 与 §4.1 嵌入副本（scout 档位建议行）已同步；同时采纳冷读审查 9 项修复（轮次定义、剥离规则、补采替换规则、自评格式统一防盲化泄露、aggregator 后台派生保 agentId 等，全文见 moa skill design-rationale.md v1.1.0 Changelog）。原因：用户档位决策 + 审查发现的可执行性歧义。
- **2026-07-04 v1.1** — 新增扩展模块 §14：MoA 多候选竞争（Self-MoA 工程化：moa skill + moa-proposer-a/b + moa-aggregator，QA 必修项经 SendMessage 直达 aggregator 修订）。research-scout 新增第 4.5 步「MoA 路由判定」与简报第「四」节（§4.1 嵌入副本已同步）；qa-checker「你会收到什么」新增第⑤项、闭环协议新增 MoA 变体段（§4.2 嵌入副本已同步）。双门 hooks 零改动。原因：Alfie 要求将执行环节升级为多候选竞争，路由权交 scout、修订闭环直达 aggregator。
- **2026-07-02 v1.0** — 初版。含双门（research-gate/qa-gate）+ 判定遥测（subagent-telemetry，含 4 周数据验证）+ 活文档门（prd-sync-gate，今日新增）。同日修复：verdict 正则兼容 markdown 加粗包裹（历史回归 151/151 零翻转）；确认 SubagentStop 多次停靠语义并写入分析纪律（§9-1）。机制四周复盘结论：架构不变，数据背书见 §12。
