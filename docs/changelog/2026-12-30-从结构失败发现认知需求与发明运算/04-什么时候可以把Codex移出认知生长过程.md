# 什么时候可以把 Codex 移出认知生长过程

台北时间 2026 年 12 月 30 日，星期三，09:01。核对实现分支 `impl/2026-12-26-v22-cap-gap-cognition` 的 [288817c7](https://github.com/zdx3578/TddESCat/commit/288817c75cb1d31a79ac62d56d26e8f29bf600e6)，沿第一父提交 [de46bd1c](https://github.com/zdx3578/TddESCat/tree/de46bd1ce06670d9d9900881666c0070ef8324ee) 检查既有调用链，另查合并增量。同日专项分支按文中链接单独取证，测试编译版本与报告归档提交分开。对照[四个里程碑修订稿](03-对照最新实现修订认知能力自主构建四个里程碑.md)和[七个命题、二十五条原理](../2026-12-30-从最小认知内核到自主构建高级智能/01-智能如何生长-从八条原理到二十五条命题.md)。

**可以立刻停止为每个新反例手工写专用解法，开始一轮禁止中途补代码的在线学习验收。当前可以交给系统的是限定范围的学习。尚不能交给它的是独立决定应当发明什么、怎样证明它比最简单的办法更好、何时该让它接管行动。**

本次沿调用顺序检查了主循环、原生有限程序构造、历史读数、作用候选、实际仲裁、方法修订及独立复核代码，并按游戏重新汇总封存数据。未重跑游戏，未逐个检查所有文件或每个提交。旧轨迹、固定命令、研发新局和统一正式评估分开记账。

## 一、先说清楚要脱离哪一部分人工工作

人可以提供公开交互接口、基本运算、合法动作范围、最终任务和必须保护的条件。只要系统自己学会了何时怀疑、缺哪项区分、用什么程序检验、什么时候调用和撤销，就算它永远不改一行宿主语言源码，也可能有真正的自主认知生长。反过来，程序数量或代数增加，不能证明能力变好。

| 要宣称的能力 | 能推翻宣称的试验 | 当前证据 |
|---|---|---|
| 运行时无需人逐步指导 | 固定源码及配置，保留学习。去掉中途提示、手工换策略和人为挑例，仍能行动、接收、学习 | 普通运行入口具备。要与整批运行可靠性分开 |
| 能在已有用途上自动生长 | 去掉那次反馈应失去新判断，恢复后在独立后继上再用，排除偷读未来和记住原答案 | 有局部实证，见下文 tr87 |
| 能自己发现缺少的功能 | 去掉专用判断、目标答案列和指定调用入口，保留通用操作与真实任务。系统仍提出要求、生成检查器、被后续调用 | 能发现具体问题及部分新读法。跨用途的首次需求仍依赖预置问题族或实验安排 |
| 生长能改善控制 | 同一前缀只撤去新增能力对决策的贡献，确实改令，分别真实执行并对比最终用途、保持及副作用 | 不同批次各有局部证据，缺同一能力的完整链及可重复优势 |
| 能改善自身的生长方式 | 只带生成方法去新用途，旧答案、游戏映射、现成读者不带入。反例使方法改版，再解决不同的新问题 | 有限定语言内的代际修订和后继实收。仍缺独立、稳定、跨问题的净收益 |

前三行划清从自动执行到自主发现的边界。单纯证明个体有学习能力，无须等到所有游戏通关或系统能够重写自己。要让它独立承担 ARC-AGI-3 的求解，至少还要有第四行。只有把“如何发现”也交出去，才要求第五行。

## 二、从一笔实际失败开始查

### 能证明已经发生的生长

在 [普通主路反例 第 5–16 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/29附六-隔离一次结果输入并追到下一次受理.md#L5-L16) 中，tr87 第 44 步四个成员都预测为 7，公开结果为 5、5、7、7。第 46 步相同命令再遇，按位置 3431 的事前颜色分组，纠正位置 3365、3366。第 50 步同程序再用仍对。位置编号按行排列，从 1 开始，仅用于指认原件。

| 不让该学习程序取得哪些结果 | 第 46 步两个原错误成员的预测 | 第 50 步 |
|---|---|---|
| 正常学习 | 5、5 | 5、5 |
| 隐去第 44 步反馈 | 7、7 | 5、5 |
| 隐去第 44 与 46 步反馈 | 第 46 步发令前还没有本步反馈 | 7、7 |

这说明第 44 步使修订提前发生，第 46 步又可成为替代支持。撤掉一份支持后仍正确，不能直接判定较早的支持无用。

按 [逐款封存数据](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/evidence/29-guard-signals.json) 中普通轨迹逐款求和。角色指在同一批成员上承担某项预测的程序用途。再用要求同一程序和同一组成员。严格归因还要求屏蔽原始失败后首次修订消失，后来原错误成员仍然答对。

| 游戏 | 登记角色 | 后次再用 | 严格归因角色 | 对应位置次 |
|---|---:|---:|---:|---:|
| tr87 | 11 | 6 | 3 | 8 |
| wa30 | 55 | 32 | 12 | 32 |
| su15 | 0 | 0 | 0 | 0 |
| 合计 | 66 | 38 | 15 | 40 |

另有 28 个角色未等到再用机会。不能把 15 除以 66 当作系统自主程度，也不能把 40 个位置当作 40 次独立实验。屏蔽反馈使用固定轨迹，对真实选令的影响需要另验。

### 最容易误判的四种好成绩

**一是把共同变化当作稳定对象。** [共同变化的换境复核 第 3–16 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/29附九-完整成员跨情境复验和未知用途的下一次调用.md#L3-L16) 在 25 款旧档中有 24,223 组候选，11,234 组换境再遇，6,829 组完整绑定，终色正确 6,142 组，有序过程复现 5,745 组。[GeneratedReadSettlement.jl 第 166–188 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedReadSettlement.jl#L166-L188) 生成候选时明确不给身份和控制资格。对象还要经受局部干预、成员分离、关系改变和逐帧保护的检验。

**二是把平均数当作可迁移的收益。** 在 [逐款改色比较](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/evidence/29-rebind-study.json) 中，以原预测错误位置次减严格读法错误位置次。25 款旧档中 6 款变好、5 款变差、14 款持平。合计少错 307，单款 sp80 少错 352，去掉它后其余合计多错 45。[适用条件的来源 第 11–16 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/29附八-补回旧读法缺失的改色预测并核算旧正确损失.md#L11-L16) 明确区分人提出的规则和系统构造的实例。

**三是把覆盖增加当作质量提高。** [双位置读法的十二款验证记录](https://github.com/zdx3578/TddESCat/blob/e151052e1de48809a470f28e2efc0f44688fa9a1/docs/changelog/2026-12-29-认知能力自主构建/evidence/49-fibre-validate.json) 属于专项 `impl/2026-12-29-v22-m4-methods`。我对[逐局原表](https://github.com/zdx3578/TddESCat/blob/e151052e1de48809a470f28e2efc0f44688fa9a1/docs/changelog/2026-12-29-认知能力自主构建/evidence/49-fibre-results.json)的验证部分单独求和，未混入两款开发局。457 个普通动作，4,969 个成员候选，1,238 对、441 错、2,910 待答、380 结算未知。明确结算只占 33.79%，来自 77 个独立事件。21 次结构修订中 10 次引入双位置判定。

这次问的是“该成员的旧值能否沿用”。下表只在共同有答案且有明确结果的成员上比较。

| 参照方法 | 新方法改对 | 新方法改错 | 净改对 | 要另外报告的事实 |
|---|---:|---:|---:|---|
| 直接父代 | 819 | 86 | +733 | 新增 4 对、5 错，原有 234 对和 709 错转为未答 |
| 使用同一反馈的单位置程序 | 0 | 0 | 0 | 新增 411 个正确回答，始终沿用旧值也全部答对 |
| 始终沿用旧值 | 38 | 416 | −378 | 相同 1,679 项中新方法对 1,238，始终沿用对 1,616，即 73.73% 对 96.25% |
| 全部可见列的条件闭包 | 281 | 172 | +109 | 去掉贡献最大的 g50t，变为 65 对 148，净 −83 |

各行的共同范围不同，不能横向相加。始终沿用在这一用途占优势，也会漏掉真实变化。要分开核验需要改变和需要保持的成员。[原表 第 30–54 行](https://github.com/zdx3578/TddESCat/blob/e151052e1de48809a470f28e2efc0f44688fa9a1/docs/changelog/2026-12-29-认知能力自主构建/49附-双位置读法在独立新局的实收与退化.md#L30-L54) 中首次新读者且完整输入未见的 100 个正确成员只来自一次实收。[实验选令 第 106–121 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/tests/bench/v22_fibre_sdk.py#L106-L121)、[权限声明 第 292–306 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/tests/bench/v22_fibre_sdk.py#L292-L306) 表明这一专项不让生成方法选择动作，不能计为主动控制。

**四是把到达当作保持。** [三款原仲裁撤票试验 第 7–22 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/39附九-同轮撤证后改令与原生双臂的独立重读.md#L7-L22) 的 [逐款汇总](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/evidence/39-dispatch-pilot03.json) 给出 150 步、135 次提案、36 次服务、26 次撤去提案后改令、21 次直接执行。[同前缀两条真实分支 第 37–67 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-29-认知能力自主构建/39附九-同轮撤证后改令与原生双臂的独立重读.md#L37-L67) 中完整局部目标为 18 对 6，同时满足保护为 18 对 5，关卡进度均为零。21 组按完整用途角色核对有 14 组确认来源全分离，扩展到含起始画面的全部读取来源时无一组全分离。su15 有 43 个点击提案但未获服务。不能据此推出所有动作、对象、关卡都具有稳定的因果控制能力。

本次合并已纳入专项 `impl/2026-12-29-v22-m3-control` 的 [接续对照 第 3–43 行](https://github.com/zdx3578/TddESCat/blob/b51426bb7a2a44f152ac6a0037ada6efddebc95a/docs/changelog/2026-12-29-认知能力自主构建/39附二十二-原仲裁选令后的自然重绑与两段真实收益.md#L3-L43) 只比较定序与原生成器这两类来源，另有直接调用对手。51 项用途中改了 14 次第二令，14 次都在两步时新增达成，固定第三令后只有 4 次保持。两步完整新达从原仲裁的 13 项变成 27 项，直接尝试调用者也达到 27 项。三步可比 49 项，原仲裁 12，观察程序和直接尝试均为 15。14 次改变都至少增加了一种目标外变化，这些变化需要判别有益、无害还是破坏。三款均无关卡进度。[独立复核入口 第 287–312 行](https://github.com/zdx3578/TddESCat/blob/b51426bb7a2a44f152ac6a0037ada6efddebc95a/tests/bench/v22_waiting_prices.py#L287-L312) 没有赋予正式控制资格。

## 三、为什么仍然需要 Codex

### 1. 最新增量直接暴露出两种生长动力的分界

**缺了一帧，系统可以主动追问下一次有没有这一帧。读到这一帧以后，谁决定它还可以用来做什么？**

[GeneratedPhaseAvailability.jl 第 75–93 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedPhaseAvailability.jl#L75-L93) 从过去的真实帧数生成“能否读到指定帧”的答案，求解能够区分成功和失败的条件。[回执处理 第 220–251 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedPhaseAvailability.jl#L220-L251) 在被推翻时撤回原程序，重新发问。[25 款旧档复算 第 14–41 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/docs/changelog/2026-12-29-认知能力自主构建/29附十-缺帧后生成复读资格并追到修订与实收.md#L14-L41) 中 2,759 条初始待办有 903 次首次机会，198 次反驳产生 198 条后继，41 个共享程序被撤回。取得 343 个位置与帧的组合，也延后了 261 个本可读的组合。这里有自主纠错，问题形式仍由开发者给定。

其中 305 项新颜色和原先预想有差异。用它们预测下一次颜色这个后续问题，由 [v22_observation_colours.py 第 51–69 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/tests/bench/v22_observation_colours.py#L51-L69) 和 [试验调度 第 140–173 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/tests/bench/v22_observation_colours.py#L140-L173) 在历史研究中安排。[研究记录 第 3–29 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/docs/changelog/2026-12-29-认知能力自主构建/29附十续-把新读到的颜色作为下一次预测证据.md#L3-L29) 与 [封存统计](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/docs/changelog/2026-12-29-认知能力自主构建/evidence/29-colour-study.json) 显示，原主路当时没有签出这批新增预测。对 116 个未覆盖组，遮去触发颜色后有 7 个位置帧次从对变错，全部来自 tu93 第 282 步至 287 步这一对发生。原整组投影与分段计算均答对 90 项、实际有帧却未答 32 项。下一步应该争取自动发现读数的用途，已有投影足够时直接复用。

**这就是可能性驱动最小、可复验的一步。** 旧程序判断的是“能不能看到”，这个任务可以完全成功。新获得的证据却可能支持“看到什么、下一步能否使用、哪条命令更合适”。用颜色错误否定读帧资格，会损害正确的旧能力。把新用途交给人逐项编写，又会持续依赖 Codex。

### 2. 主路源码与具体断点

以下行号绑定所引用的提交。每一行只评价相应路径。

| 具体问题 | 源码位置 | 当前逻辑 | 后果 | 最小改法 |
|---|---|---|---|---|
| 确定需求 | [CapabilitySettlement.jl 第 3–22 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/CapabilitySettlement.jl#L3-L22)、[RevisionClients.jl 第 4–42 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/RevisionClients.jl#L4-L42)、[RevisionRuntime.jl 第 125–151 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/RevisionRuntime.jl#L125-L151) | 规定胜负及共同错误的输出含义，另有终态、复用、保护和汇总等需求。成员和冲突可从实收派生 | 能自己生成实例，尚不能宣称任意缺失功能都会被发现 | 从两个实际调用在省略某项输入前后的异答、未服务的输入条件或可达的新组合反推所缺判断，保留真实调用者 |
| 数学验证 | [FiniteTerms.gi 第 165–193 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/gap/ActionCognition/gap/FiniteTerms.gi#L165-L193) | Categories, Algorithms, Programming（范畴、算法与编程框架）取像、检验是否可以经像分解、回代，再查输出匹配的表达式 | 可以严格核验给定范围的结构保持。输出列及哪种区别重要仍需来处 | 先从真实冲突取得应当保持的事实，再调用原生构造。检查器独立从原件计算，变更表达语言后重开检验 |
| 学习和修订 | [GeneratedReads.jl 第 192–215 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedReads.jl#L192-L215)、[区分分数 第 298–311 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedReads.jl#L298-L311)、[GeneratedConditions.jl 第 84–123 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedConditions.jl#L84-L123)、[GeneratedFeedback.jl 第 28–88 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedFeedback.jl#L28-L88) | 比较事前可读的命令、格点和历史阶段，按能分开的异答对计分，联合删项和局部撤证 | 预测中已能学习新条件。分开旧样本不保证新例有收益 | 只在下一独立机会比较新旧判断。同一失败不能给自己的修补记成功 |
| 对象与跟踪 | [GeneratedObjects.jl 第 1–18 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/julia/TddESCat/src/GeneratedObjects.jl#L1-L18)、[授权边界 第 175–187 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/julia/TddESCat/src/GeneratedObjects.jl#L175-L187)、[StepFollowup.jl 第 157–206 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/julia/TddESCat/src/StepFollowup.jl#L157-L206)、[GeneratedRouteAudit.jl 第 149–166 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/julia/TddESCat/src/GeneratedRouteAudit.jl#L149-L166) | 新合入的对象预测、首个独立再用及选令复核已有程序。对象身份和控制仍分开，复核记录没有改令权 | 模块载入和可复算都不能替代真实使用 | 用同一成员绑定追到真实决策，逐帧比对保护与目标外改变。用后续实际选令检验跟踪结果是否被消费 |
| 生成方法能否改变本次选令 | [OnlineDriver.jl 第 1146–1159 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/OnlineDriver.jl#L1146-L1159)、[选令 第 1216–1220 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/OnlineDriver.jl#L1216-L1220)、[生成方法 第 2293–2300 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/OnlineDriver.jl#L2293-L2300)、[OnlineSession.jl 第 1669–1679 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/OnlineSession.jl#L1669-L1679) | 生成实验可在仲裁前提案。另一条方法路径在动作已选定后才对该命令出具判断，回执后结算 | 前者能改令，无法把改令直接归因于后一条路径。两者有时间差 | 只将已经获得独立支持的读法投影到下一轮有实际需求的候选上，走原仲裁。保留同轮撤掉该贡献的重算 |
| 接续的收益是否影响下次选择 | [GeneratedExperiments.jl 第 153–154 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedExperiments.jl#L153-L154)、[优先级 第 188–209 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedExperiments.jl#L188-L209)、[GeneratedSettlement.jl 第 170–193 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedSettlement.jl#L170-L193)、[GeneratedOutcomes.jl 第 6–31 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedOutcomes.jl#L6-L31) | 主路 prepare 未传 assess_returns，默认 false，通常发第 3 版。准备前终值对照只在第 4 版计算。已存在 [实验首次再用反馈 第 108–128 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedUtility.jl#L108-L128) 和 [正常接续 第 139–157 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedHandoffs.jl#L139-L157) | 准备后恢复旧成果，仍可能看似成功。当前第 4 版只覆盖部分零增益情形 | 从准备前的真实起点算净新增，再追至预定期限与实际使用；同条件对照出现净退化即限制该用途。单开开关不能代替验证 |
| 发明与复用方法 | [FibreLessons.jl 第 92–119 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/FibreLessons.jl#L92-L119)、[FibreInvention.jl 第 159–202 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/FibreInvention.jl#L159-L202)、[FibreRuntime.jl 第 157–185 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/FibreRuntime.jl#L157-L185) | 能自己找到异用途且来源不重叠的修订，学习单位置或双位置判定。该修订函数遇到全对时保存证据并返回，遇异答时生成后代 | 有限语言内的归纳已成立。成功本身尚未在这条路径上自动推动新用途发现 | 成功后只增量检查新满足了哪些前提，失败后只重开有依赖的判断。新程序与新生成方法分开授予资格 |

### 3. 一个很具体的人工接管点

专项 `impl/2026-12-29-v22-m4-methods` 的 [撤证后重证试验 第 12–30 行](https://github.com/zdx3578/TddESCat/blob/ca5ab9dd517eeb796aefad85cc6af69fbd689bfd/docs/changelog/2026-12-29-认知能力自主构建/49附-双位置方法撤上游后拒用与独立重证.md#L12-L30) 更接近“什么时候可以脱离人”。撤去上游证据后，旧库的 74 条候选形成 1,561 对异用途证据，没有一对来源独立。拒绝恢复是正确行为。试验驱动器另取独立历史，在空库发现可替代证据，[v22_fibre_reproof.jl 第 93–115 行](https://github.com/zdx3578/TddESCat/blob/ca5ab9dd517eeb796aefad85cc6af69fbd689bfd/tests/bench/v22_fibre_reproof.jl#L93-L115) 与 [恢复指令 第 186–198 行](https://github.com/zdx3578/TddESCat/blob/ca5ab9dd517eeb796aefad85cc6af69fbd689bfd/tests/bench/v22_fibre_reproof.jl#L186-L198) 显式安排重新发布。随后在旧档 re86 发生 31 个独立事件、595 个成员判断，505 对、90 错。这属于旧语义的重新证明。

下一步让系统自己识别“所有候选共用同一来源”的阻塞原因，寻找一个能带来新独立观察的合法机会。复制知识库、更换编号、重复处理同一回执都不增加独立性。没有新证据就保持未授权。这里也不能把离线驱动器的恢复指令记成自动恢复。

## 四、最低自主生长验收只需要两次关键交付

沿用原四个里程碑。以下两次交付分别贯通前两项和后两项。它们是建议的验收办法，尚未在本次审查中执行。

### 第一次交付　从缺少的判断到新增的可用能力

固定程序版本、配置、初始知识、任务及许可，运行期间不补代码、不提供新答案、不更换选择策略。[run.jl 第 253–254 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/scripts/run.jl#L253-L254) 和 [OnlineDriver.jl 第 398–403 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/OnlineDriver.jl#L398-L403) 显示，直接开启 `frozen_evaluation` 会停用这里需要测的在线发现。[非冻结入口 第 300–301 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/scripts/run.jl#L300-L301) 会启用相关能力。**锁定源码，保持学习开启。**

用两种方向检查同一入口，避免只写一个专用颜色判断。

- **失败驱动。** 旧抽象合并了后续需要区分的经历。例如净改色为空，原局部操作却只允许既定原色。应从实际操作复合与适用域冲突提出需求，检验部分恒等。部分恒等只在允许的输入上保持原值，域外拒用旧程序。若后续只关心终态，不强迫恢复全过程。
- **可能性驱动。** 一项观察成功后，追到此前缺少这项事实而不能执行的计算，或新近能衔接的两段作用。即使颜色和原来预想完全一致，也应检查是否首次满足了某个行动的前提。否则，可能性发现又被限制成一种出错检测。

复用 [逐次履约入口 第 410–437 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/julia/TddESCat/src/StepFollowup.jl#L410-L437) 的事件、调用目的和原成员关系，接在 [读数与方法结算 第 1638–1679 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/OnlineSession.jl#L1638-L1679) 之后。当前合并可见模块定义和载入，未在上述主循环位置看到它用于下一轮改选。补接前核对其他分支，防止重复结算。

```text
每次取得独立公开回执后
    核对事前承诺，分别登记正确、反例、未答、未见结果
    对反例，沿实际计算找首个合并后出现异答的地方
    对新确认的能力，查刚刚满足的缺失前提以及新可组合的操作
    对两类候选，试算保留与省略该区别的后续判断
    若不能改变任何用途，也没有成本优势，停止展开
    若现有观测不能裁决，记录缺少的见证，寻找合法试探机会
    若已有程序满足用途，复用定义并重新核验适用域
    否则从真实见证构造最小区别、条件、后继运算和独立检查
    下次机会前固定程序、对照、读取范围、原成员、期限与保护要求
    后续独立回执到达，决定维持、限制、撤证或修订
```

优先用原生范畴运算在同一抽象下查异答，按同一发生做拉回以组合前提，核验抽象上的作用是否良定义。发现一个同输入异答的例子，说明旧表示不足以给出唯一后继。新事实可能在公开观察之外，也可能涉及随机性，不能直接认定真实机制。

**通过条件。** 拿走试验脚本中的专用出题器和预给答案，普通求解器在新流中仍能发现改变后续用途的区别，得到新程序或新组合，在下一独立机会实际调用。屏蔽关键支持并处理等价证明后，能说明哪次判断失去依据。再次取得独立支持后，能恢复正确使用。没有反例机会时记录修订未检验。两种动力各自给出一条可重放记录。

### 第二次交付　让新能力对实际选择负责

只把已经取得支持的读法交给 [原有仲裁 第 1150–1186 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/OnlineDriver.jl#L1150-L1186)。选令后才生成的判断只影响未来的机会。沿用 [真实回执结算 第 155–194 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/GeneratedSettlement.jl#L155-L194)，禁止为新能力绕开仲裁直接发令。

1. **先核资格。** 检查来源独立、适用域、时点、公开可读性、目标成员和保护要求。观察、预测、影响选令分别判断。
2. **比较预测。** 相同前缀、同一完整命令、同成员、同期限下，净改对等于旧错新对数减旧对新错数。另报新增正确、新增错误、放弃正确、放弃错误、皆未答以及无实收。保持与改变分账。比较直接计算、最近同命令和恒定沿用等适用对手。分别核算独立事件、各款和去掉最大贡献款后的变化。
3. **比较控制。** 同一公开前缀只撤去新增能力对仲裁的贡献，重算完整命令。命令未变不计改令收益。命令不同则按两条真实分支独立执行。准备前固定最终用途和需要维持的期限。以准备前尚未满足、到期完整达到、全过程满足保护为新增达成。对比双方新增达成、原目标丢失、目标外变化与关卡进度。短暂目标按实际使用期限验。
4. **自动限制和恢复。** 某一范围退化时撤去对应影响资格，保留原始证据与其他有效用途。专项 [收益比较 第 84–125 行](https://github.com/zdx3578/TddESCat/blob/a1e2dc917e597fbee7d7df9c8b141a07206dd61c/julia/TddESCat/src/FibrePolicy.jl#L84-L125) 和 [条件授权 第 150–162 行](https://github.com/zdx3578/TddESCat/blob/a1e2dc917e597fbee7d7df9c8b141a07206dd61c/julia/TddESCat/src/FibrePolicy.jl#L150-L162) 可作为计算层起点，仍受 [权限边界 第 1–13 行](https://github.com/zdx3578/TddESCat/blob/a1e2dc917e597fbee7d7df9c8b141a07206dd61c/julia/TddESCat/src/FibrePolicy.jl#L1-L13) 约束。恢复须有与被撤来源独立的支持、再次调用与后续结果。
5. **迁移方法。** 只带生成方法进入另一用途，不带旧答案、局名、步号、坐标规则和固定获胜动作。切断该方法并保留同语义直接计算。答案相同只能比较同覆盖下的实际计算成本。要证明方法发明，必须追出哪笔反例改变了生成规则、由它生成了哪个不同任务的新程序，以及独立使用结果。

```mermaid
flowchart TD
    Receipt["公开动作与独立回执"] --> Conflict["旧预期失败"]
    Receipt --> Capability["新增可用能力"]
    Conflict --> Missing["追踪丢失的区别"]
    Capability --> NewlyPossible["查找新满足的前提"]
    Missing --> Need["定位受影响的真实判断"]
    NewlyPossible --> Need
    Need --> Compare["生成或复用，事前对照"]
    Compare --> Test["独立再用，逐项核实"]
    Test -->|有收益| Action["按用途授权并参与仲裁"]
    Test -->|退化| Repair["局部撤证与重证"]
    Test -->|缺证| Wait["记录未知，等待或试探"]
    Action --> Receipt
    Repair --> Need
    Wait --> Receipt
    classDef observed fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef errorCase fill:#ffedd5,stroke:#c2410c,color:#7c2d12
    classDef extension fill:#dcfce7,stroke:#15803d,color:#14532d
    classDef testCase fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    class Receipt,Wait observed
    class Conflict,Missing,Repair errorCase
    class Capability,NewlyPossible,Action extension
    class Need,Compare,Test testCase
```

## 五、怎样决定以后还需不需要 Codex

以一次连续执行、同一项需求和同一条证据谱系为最小验收单位。一次独立成功可证明这种链条存在。要长期替代人工，需要不同机会上的重复、强对照下的净收益、失败时自动停止和恢复、换境后仍可使用。不能拿几个独立批次各自最好的片段拼接成同一条成功历史。

每五个真实动作报告从适用机会到后次再用的流失原因。[已有诊断排序 第 901–929 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/julia/TddESCat/src/WindowDiagnosis.jl#L901-L929) 可以接收真正未完成的用途。[逐步统计专项 第 1–10 行](https://github.com/zdx3578/TddESCat/blob/a23dd7d316c2586a27176065735ce3e98deb488d/julia/TddESCat/src/StepReview.jl#L1-L10) 本身只作描述。每次有效反馈要能指向下一次哪个候选被提前、延后、撤销或重新获得资格。如果只生成报告后等待 Codex 决定修改哪条规则，诊断仍在人工参与的外层。

正式扩展遵守 [统一配置 第 18–30 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/config/v22_public25.toml#L18-L30)。先核对 25 款每款 50 步与干预，再做 25 款每款 300 步和迁移。ACTION1 至 ACTION5 逐项统计，ACTION6 逐坐标核对合法菜单、网格到屏幕转换、回显和实际对象。ACTION7 单独隔离，重置不混作普通动作。未服务和不可比较不冒充失败或成功。公开关卡增量与局部作用分别结算。

可查的 [同构建阶段清单](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-30-认知能力自主构建/evidence/21-round11.json) 固定在 `6863a8f5`，记录前七阶段。[固定回放 第 9–17 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/docs/changelog/2026-12-30-认知能力自主构建/21-锁定构建的前七阶段与补验分母.md#L9-L17) 1,250 条命令中，活跃读法与对照同为 31,288 次命中、835 次整组全中，净增零。另有 319 次第三代后续用途，291 支持、28 反驳，308 次与直接计算同答。[正式采集中三场原失败的局部复核 第 153–161 行](https://github.com/zdx3578/TddESCat/blob/288817c75cb1d31a79ac62d56d26e8f29bf600e6/docs/changelog/2026-12-29-认知能力自主构建/59-七阶段来源回查与逐窗结算的证据边界.md#L153-L161) 保留判退。[独立核查脚本 第 266–274 行](https://github.com/zdx3578/TddESCat/blob/de46bd1ce06670d9d9900881666c0070ef8324ee/scripts/v22_chain_review.py#L266-L274) 把材料齐备和正式能力授权分开。不能把七个阶段当成已完成七成，也不能用不同构建的专项结果补齐 public50、intervention、public300、transfer。

**最终判据。** 把开发者移出学习过程以后，下一次错误由谁诊断，下一项用途由谁提出，下一次是否采用由谁根据证据决定，下一次退化由谁收回？四件事都由运行中的系统完成并有独立证据时，Codex 才可以从日常认知生长中退出，保留平台维护、审计和扩展基础原语的工作。
