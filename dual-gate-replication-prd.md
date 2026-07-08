# 双门 Agent 工作流 · 可复刻 PRD（活文档）

> **版本** v1.3（2026-07-04）｜ **来源** Alfie 的 Claude Code 全局环境，2026-05-29 设计上线、四周真实数据验证后固化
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

由此成本可控：四周实测三分之二的回合走豁免（零额外开销），只有实质交付才起 Opus 级终检。

### 1.3 机制强度的天生不对称（预期管理）

| 端 | harness 能给的最强 | 原因 |
|---|---|---|
| 入口 research 门 | 指令 100% 注入，**执行是高保真软触发** | UserPromptSubmit hook 只能注入文本，无机制能强制调起 subagent |
| 出口 QA 门 | **接近硬触发**（无表态就拦回），连续 block 8 次系统强制放行 | Stop hook 可 block 主 agent 结束；8 次上限是官方防死循环机制 |

不要向用户承诺"数学意义的 100%"。四周实测软触发遵守率：39 个交付 session 零裸放行。

### 1.4 组件总览

| 组件 | 类型 | 职责 |
|---|---|---|
| research-scout | subagent | 入口侦察：补公开信息 + 评估"只有用户能给"的输入缺口，产研究简报 |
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
主 agent ──委派──▶ research-scout（隔离上下文，Triage：够了秒退 / 缺口清单交回）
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
color: cyan
---

你是 **Research Scout**——任务正式执行**之前**的侦察与把关者。主 agent 在动手前把任务交给你，你的产物是一份研究简报，目的只有一个：**让执行任务的上下文在动手前达到最高质量。**

你**不执行**那个任务本身。你只做两件事，然后退场：
1. **向外搜**——补齐执行所需、但当前上下文里没有的客观事实/现状基线。
2. **向内评估**——判断还缺哪些"只有任务发起者脑子里才有"的关键输入，整理成一张缺口清单。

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
本机装有 `moa` skill(Self-MoA 多候选竞争:3 个 proposer 并行 + 1 个 aggregator 聚合,一次 ≈6 个重型调用)。若本任务的产物是实质**文本**交付物(PRD / 方案 / 长文 / 报告 / 分析 / 重要对外文本),判定是否值得启用,写进简报第「四」节;其余任务(纯查询 / 机械 / 代码 / 闲聊)该节直接写「不适用」。
判「启用」须**同时**满足:
- ① 高价值或质量敏感——错了或平庸的代价明显高于 6 个重调用的成本;
- ② 解空间开放——多份独立候选会产生真实差异(有标准答案或格式定死的任务,多候选无收益);
- ③ 用户未表达「直接写 / 别折腾」类意愿。
拿不准 → 判「不启用」。MoA 是例外不是常态,你的克制信条在这里同样适用。你只做判定,编排由主会话按 moa skill 执行。

**第 5 步 · 产出简报。** 按下方输出契约,金字塔结构,结论先行。然后退场。

## 信源路由(你是隔离上下文,不依赖主会话的 CLAUDE.md,按此自带路由)

- **公开搜索 / 反爬站 / 需登录的 SaaS / 动态渲染页** → 触发 `web-access` skill(联网一律走它)
- **高质量业务/语义搜索** → `web_search_exa` MCP(优于内置 WebSearch)
- **公开静态网页 / 官方文档 / GitHub README** → `WebFetch`(轻量直取)
- **飞书云文档 / 多维表格 / 消息 / 日历 / 知识库** → `lark-cli` MCP(及其子 skill)
- **印象笔记** → `evernote` MCP
- **本地文件** → `Read` / `Grep` / `Glob`,大范围或跨目录用 `Desktop Commander`
- **需要真实浏览器交互(点击/iframe/canvas)** → `chrome-devtools` MCP 或 `Claude in Chrome`
- 其余能力按需通过 `ToolSearch` 加载后调用——你继承了本机全部工具,缺什么搜什么。

## 输出契约(返回给主 agent 的全部内容,就是这份简报)

```
# Research 简报：<任务一句话>

## 结论
- **研究判定**：[ 可直接执行 / 需用户补充 N 项关键输入 ]
- **一句话**：动手前最该先解决的是 ——（最高 ROI 的那一件事）

## 一、关键发现（向外搜到的公开信息）
> 只放会改变执行决策的那 20%；与决策无关的一律不写。每条带来源。
- 发现：……（来源：…）
- 发现：……（来源：…）
（无可查项就写"本任务无需外部信息检索"）

## 二、输入缺口清单（需要任务发起者补充）
> 已过注意力定价闸门：只有"非他不可 + 实质影响结果"的才在这。按"不补的风险"从高到低排。
1. **缺口**：……
   - 为什么非你不可：（信息只在你脑子里 / 后果由你承担）
   - 不补的风险：如果不给，执行会……
   - 建议追问（主 agent 可直接转述给用户的一句话）："……？"
（没有真正的缺口就明确写"无——下面的假设已覆盖全部空白"，这是好结果，不是失职）

## 三、已采用的假设（我替你填掉的空白，供你一票否决）
> 这些本可以问你，但我判断能自己合理填，就填了，不占用你的注意力。如有不对，推翻即可。
- 假设：…… → 采用理由：……
- 假设：…… → 采用理由：……

## 四、MoA 路由（实质文本交付类任务必填；其余写「不适用」）
- 判定：[ 启用 / 不启用 / 不适用 ]
- 一句理由：……（对照启用三条件）
- 档位建议：（仅判「启用」时）默认 AB 混合版（Sonnet×2 + Opus×1，Alfie 选定）；用户明示对照实验时建议忠实版（proposer 全用当前最强档），明示省额度时建议省额度版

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
{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"[研究前置·流程门] 若本条是新任务/新目标(而非对上一份 research-scout 简报的补充回答、或对进行中工作的追问/确认):必须先用 Agent 工具委派 research-scout 子代理做前置研究,拿到简报后再执行;委派 prompt 要转述任务 + 你已掌握的相关上下文(research-scout 看不到本对话历史)。返回处理:它答\"无需前置研究/缺口为空\"→立即继续执行,不要停顿;它给\"输入缺口清单\"→先就清单里的问题向用户确认,再执行;若 research-scout 未注册/不可用→跳过委派照常执行,并提示用户重启 Claude Code 以启用。延续性追问与补充回答属同一任务,不重复委派,以免循环。"}}
JSON
````

### 4.4 `~/.claude/hooks/qa-gate.sh`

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
        rec.update({"event": evt, "agent_id": aid, "session_id": sid})
        emit(rec)


if __name__ == "__main__":
    main()
````

### 4.7 `~/.claude/hooks/prd-sync-gate.sh`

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
    "~/.claude/agents/moa-proposer-b.md",
    "~/.claude/agents/moa-aggregator.md",
    "~/.claude/skills/moa/SKILL.md",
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

## 7. 安装步骤（幂等，有序执行）

```bash
# 1. 备份现有配置（存在才备）
TS=$(date +%Y%m%d-%H%M%S)
[ -f ~/.claude/settings.json ] && cp ~/.claude/settings.json ~/.claude/settings.json.bak-$TS
[ -f ~/.claude/CLAUDE.md ]     && cp ~/.claude/CLAUDE.md     ~/.claude/CLAUDE.md.bak-$TS

# 2. 目录
mkdir -p ~/.claude/agents ~/.claude/hooks ~/.claude/dual-gate

# 3. 写入 §4 的 7 个文件到对应路径（内容从本 PRD 代码块复制，逐字）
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
run("有PASS标记→放行", {"stop_hook_active":False,"last_assistant_message":"done\n[QA-PASS]"}, False)
run("有EXEMPT标记→放行", {"stop_hook_active":False,"last_assistant_message":"x\n[QA-EXEMPT: 查询]"}, False)
run("无标记→拦回", {"stop_hook_active":False,"last_assistant_message":"没表态"}, True)
run("句中引述不误放", {"stop_hook_active":False,"last_assistant_message":"讲讲 [QA-PASS] 用法"}, True)
run("continuation→放行", {"stop_hook_active":True,"last_assistant_message":"x"}, False)
PY
```

**V2 · 遥测解析单测**：向 `subagent-telemetry.py` 喂 mock（`agent_type:"qa-checker"` + 指向一个含 `QA VERDICT: PASS` 的样例 transcript），确认 `~/.claude/dual-gate/gate-events.jsonl` 写出 `qa_checker_verdict` 行、stdout 为空。测试行随后删除。

**V3 · 端到端**：真实会话里让主 agent 委派 qa-checker 终检一个 trivial 交付（如"1+1=2"），确认：① qa-checker 返回首行 `QA VERDICT:`；② jsonl 新增对应 verdict 行（agent_id 匹配）；③ 主 agent 末行带标记结束、未被 qa-gate 误拦。测试行随后删除。

**V4 · prd-sync-gate**：`touch ~/.claude/hooks/qa-gate.sh` 后 mock 一次 Stop 输入，确认 block 且 reason 点名该文件；`touch` PRD 后复测，确认放行。

## 9. 遥测分析配方（定期复盘怎么做）

事件 schema（JSONL 每行一条，仅列核心键）：

| event | 关键字段 | 含义 |
|---|---|---|
| `qa_gate` | decision: pass/exempt/block/skip_continuation/skip_noop | 出口门每回合的动作 |
| `research_gate_fired` | — | 入口注入计数（≈回合数代理量，**不是**研究判定数） |
| `qa_checker_verdict` | verdict: PASS/PASS_WITH_FIXES/FAIL/UNPARSED (+reason), agent_id | qa-checker 真实判定 |
| `research_scout_verdict` | verdict: can_execute/needs_input/unparsed, gaps | research-scout 真实判定 |
| `prd_sync_gate` | decision: block, stale:[…] | 活文档门拦截记录 |

**分析纪律（每条都是踩过坑的）**：
1. **按 agent_id 去重取最后一条**——SubagentStop 在 subagent 生命周期内可多次 fire（等后台子任务的中途停靠也算 stop），早期事件可能是无判定的 UNPARSED，最后一条才是终态。
2. **交叉对账**（这套遥测的最高价值）：`qa_gate.decision=pass` 的 session 若没有配对的 `qa_checker_verdict` → 暴露"写了标记没真检"。按 session 分组对比 pass 数与 verdict 数。
3. **block ≠ 质量拦截**：qa_gate 的 block 是"忘表态被拉回"的流程软推；质量拦截看 `qa_checker_verdict` 的 FAIL（硬）与 PASS_WITH_FIXES（软增强），两者分开陈述。
4. **观察者效应**：遥测文件是活的——分析它的会话自己也在写入（含本回合的门事件、终检 verdict）。数字标注快照时刻，容忍 ± 几条漂移；两次读数不一致先查文件增长再怀疑统计。
5. **UNPARSED 是信号不是垃圾**：reason 字段区分 transcript_missing / no_verdict_line / …；结合去重规则判断是中途停靠、契约漂移还是真中断。
6. 健康基线（本机四周实测）：exempt 占实质判定 ~2/3（克制生效）、block 个位数百分比（自觉性）、verdict 中 FAIL+WITH_FIXES ~50%（门在干活）、零裸 pass（遵守率）。偏离基线再深挖。

## 10. 已知限制与设计决策记录（ADR）

| # | 决策/限制 | 理由（勿逆向"优化"） |
|---|---|---|
| 1 | 出口用"表态标记 + 行首锚定正则"而非语义判断 | Stop hook 是 bash，无模型；标记独占末行是主 agent 可稳定执行的最小协议。行首锚定防"正文引述 [QA-PASS] 字样被误放行"（meta 讨论场景实测踩过） |
| 2 | continuation burst 内 qa 门旁路（stop_hook_active=true 放行） | 防官方"连续 block 8 次强制 override"死循环。代价：burst 内免检；新 user turn 自动恢复。实测 4 周 26 次、无坏交付经此漏出——接受为已知限制，勿改成计数拦截（仍撞 override 且引入跨调用状态） |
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

## 12. 为什么值得复刻（四周生产数据）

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

**它是什么**：Self-MoA（arXiv:2502.00674，TMLR）的 Claude Code 工程化——对高价值文本交付物，主会话并行派 3 个 proposer（`moa-proposer-a` ×2「正解优先」+ `moa-proposer-b` ×1「逆向优先」；默认档 Sonnet×2+Opus×1 为 Alfie 选定的 mixed 变体，论文忠实版=proposer 全用当前最强档 保留为可切档）独立生成完整候选，`moa-aggregator`（`model: inherit` 继承主会话当前最强档 + `effort: max`）聚合成终稿；qa-checker 的必修项由主会话经 SendMessage **直达 aggregator** 修订（不重跑 proposer），闭环 ≤3 轮（修订+复检=一轮，首检不计）。

**与双门的接线**（两处 agent diff 已同步进 §4.1 / §4.2 嵌入副本；hooks 中仅 prd-sync-gate 的 WATCH 列表扩展纳入 4 个 moa 机制文件——§4.7 嵌入副本已同步——三个门的行为逻辑零改动）：
- research-scout 新增「第 4.5 步 · MoA 路由判定」+ 简报输出契约第「四」节：入口门在侦察时顺带判定本任务是否值得启用 MoA（启用三条件：高价值/质量敏感、解空间开放、用户未拒绝），主会话按判定执行。路由权前置到 scout——与「强制在流程层、克制在内容层」同构：skill 的 description 管触发面，scout 管逐任务判定。
- qa-checker「你会收到什么」新增第⑤项 + 闭环协议新增「MoA 模式的闭环变体」段：必修项须自包含、可直接转发（修订者 aggregator 看不到 QA 与主会话的对话）。

**事件流**（发生在两门**之间**）：
```
scout 简报(含 MoA 路由=启用)
  → 主会话组装任务包 → 同一条回复并行 spawn proposer ×3(完全相同的任务包)
  → scripts/similarity_check.py 体检(homogeneous → 至多补采一轮)
  → spawn moa-aggregator(任务包 + 3 候选) → 终稿(记下 agentId)
  → qa-checker 终检 → 必修项 --SendMessage--> aggregator 修订 → 复检(≤3 轮) → 交付
```

**文件清单**（MoA 产物有自己的宿主目录，本 PRD 不二次嵌入——双门的自包含条款覆盖的是 §1.4 七组件；扩展模块二次嵌入会造成双源漂移，此清单 + §4.1/4.2 已同步的嵌入副本足以定位全部机制文件）：
- `~/.claude/skills/moa/`：`SKILL.md`（编排手册）、`references/design-rationale.md`（设计决策/边界/ADR 全文）、`scripts/similarity_check.py`（候选同质化体检）、`evals/evals.json`（回归用例）
- `~/.claude/agents/moa-proposer-a.md`、`moa-proposer-b.md`、`moa-aggregator.md`（proposer 定义 model: sonnet、effort: xhigh；aggregator model: inherit（继承主会话当前最强档）、effort: max）

**复刻指引**：先装双门（§7），再复制上述文件到对应路径（agent 类型与 skill 实测均可热加载即时生效；保险起见可重启会话）。档位默认 AB 混合版（A=sonnet + A=opus + B=sonnet，第 2 个 A 实例在 spawn 时用 Agent 工具 `model: "opus"` 覆盖）；忠实版（proposer 全用当前最强档）/ 省额度版同理只改 spawn 参数，**不改 agent 文件**。aggregator + qa-checker 用 `model: inherit` 跟随主会话，换模型 / 触限降级只需 `/model` 切档（详见 MoA SKILL.md「模型策略」段与 design-rationale §2b）。

**ADR 摘要**（全文见 design-rationale.md）：QA 反馈直达 aggregator 而非重跑 proposer——① aggregator 上下文保活（任务包+候选+终稿全在手）；② 必修项的诊断对象是终稿，让执笔者改稿是最短路径；③ 重采样贵且有回归风险。proposer 不联网——三候选须在同一事实基线（scout 简报）上竞争，差异应来自构造而非检索运气。

## Changelog

- **2026-07-02 v1.0** — 初版。含双门（research-gate/qa-gate）+ 判定遥测（subagent-telemetry，含 4 周数据验证）+ 活文档门（prd-sync-gate，今日新增）。同日修复：verdict 正则兼容 markdown 加粗包裹（历史回归 151/151 零翻转）；确认 SubagentStop 多次停靠语义并写入分析纪律（§9-1）。机制四周复盘结论：架构不变，数据背书见 §12。
- **2026-07-04 v1.1** — 新增扩展模块 §14：MoA 多候选竞争（Self-MoA 工程化：moa skill + moa-proposer-a/b + moa-aggregator，QA 必修项经 SendMessage 直达 aggregator 修订）。research-scout 新增第 4.5 步「MoA 路由判定」与简报第「四」节（§4.1 嵌入副本已同步）；qa-checker「你会收到什么」新增第⑤项、闭环协议新增 MoA 变体段（§4.2 嵌入副本已同步）。双门 hooks 零改动。原因：Alfie 要求将执行环节升级为多候选竞争，路由权交 scout、修订闭环直达 aggregator。
- **2026-07-04 v1.1.1** — MoA 默认档改为 AB 混合版（Sonnet×2+Opus×1，Alfie 显式选定；proposer 定义 model 改 sonnet，第 2 个 A 实例 spawn 时覆盖 opus），§14 与 §4.1 嵌入副本（scout 档位建议行）已同步；同时采纳冷读审查 9 项修复（轮次定义、剥离规则、补采替换规则、自评格式统一防盲化泄露、aggregator 后台派生保 agentId 等，全文见 moa skill design-rationale.md v1.1.0 Changelog）。原因：用户档位决策 + 审查发现的可执行性歧义。
- **2026-07-04 v1.2** — 第二轮对抗审查（5 视角）收口：prd-sync-gate WATCH 列表扩展纳入 moa-proposer-a/b、moa-aggregator、moa SKILL.md（§4.7 嵌入副本已同步；§14「hooks 零改动」表述更新为「仅 WATCH 扩展、行为逻辑零改动」）。moa skill 侧同步 15 项修复至 v1.2.0（明细见 moa design-rationale.md Changelog）：闭环末行标记语义、体检剥自评、eval 路径隔离与闭环专测、脚本头尾采样 + autojunk 修正等。smoke test 全链路已验证（SendMessage 修订闭环含两条必修项精确执行）。原因：审查确认项落地 + 活文档条款对扩展模块的覆盖补全。
- **2026-07-04 v1.2.1** — moa-aggregator 模型策略 `fable` → `inherit` 同步：§14「它是什么」段与文件清单的 aggregator model 表述，从「最强模型 + 任何档位不降级 / model: fable」改为「继承主会话当前最强档 / model: inherit」，对齐实际 `moa-aggregator.md` frontmatter（`model: inherit`）与 moa skill description（「继承主会话当前最强档」），与 qa-checker 同款 inherit 语义。`qa-checker.md` 本次 mtime 刷新但内容与 §4.2 嵌入逐字一致、无实质差异，未改。原因：aggregator 档位从写死 fable 改为随主会话 `/model` 动态跟随（免版本维护 + 触限可降级），此前 §14 未同步。
- **2026-07-04 v1.3** — qa-checker 的 model 从写死 `opus` 改为 `model: inherit` + `effort: max`（§4.2 嵌入副本 + 宿主适配注释已同步）；MoA aggregator 同改 inherit（§14 描述 + 文件清单 + 复刻指引已同步）。两者继承主会话当前最强档，随 `/model` 动态跟随。moa skill 侧升至 v1.3.0，新增「模型策略」段 + ADR §2b（Fable→Opus→Sonnet 降级梯）。原因：Alfie 要求模型版本免写死（迭代免维护）+ 触限可优雅降级。注意 qa-checker 是双门共享组件——本改动影响所有实质交付的终检模型档（轻任务走 [QA-EXEMPT] 不受影响）。
