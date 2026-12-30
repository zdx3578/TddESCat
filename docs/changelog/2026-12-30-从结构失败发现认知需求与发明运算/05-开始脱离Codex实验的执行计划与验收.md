# 开始脱离 Codex 的实验

台北时间 2026 年 12 月 30 日，星期三，09:19。交给本地 Codex 的执行入口。实现主线 `impl/2026-12-26-v22-cap-gap-cognition`，首个核查基点 [6db2f2d9](https://github.com/zdx3578/TddESCat/commit/6db2f2d96bff9cedf02d610b4d3a06eaead11925)。[下一篇](06-从自主提出需求到搜索调用已有软件的接线算法.md)给出源码接线、能力搜索算法和测试。本文是实验设计与源码核查记录，尚无这套新实验的游戏结果。

**09:38 补充。** [第 07 篇](07-从底层接地到范畴结构驱动的能力搜索.md)明确底层接地、结构出题和能力搜索的关系。[第 08 篇](08-去掉工具名称以后公开差分能否决定搜索结果.md)记录在 25 款旧公开短档上隐去工具名称的校准实验。它能检验给定要求后的选择，不能替代本篇无人指题的正式运行。

**10:29 更新。本地 Codex 实施从[第 09 篇统一搜索入口](09-统一搜索接口与本地Codex实施入口.md)开始。** [第 10 篇](10-从结构差异和新增可能性递归求解到独立验证.md)给出双向出题、递归搜索、组合、验证与计价算法。[第 11 篇](11-原生范畴搜索与公开历史接线实验及完整复算.md)是已完成的原生校准，[第 12 篇](12-主循环接线与逐项闭环验收.md)列出主循环接线、断点、修复和验收。第 09 至 12 篇细化下文两项交付，沿用本篇正式运行顺序。

## 先做哪件事

**立即封存一次现有主线的无人指导运行。先让旧系统完整暴露“下一步还要人做什么”，再只补可以跨任务复用的通用机制。** 不必等四个里程碑全部完成。第一条结果即使是零，也必须能说明卡在出题、找到软件、参数绑定、证明、交付、后续机会还是收益。

**最小内核从底层真实发生出发，以范畴结构组织区别、映射、组合和验证。** 最小性体现在必须预置的认知组织与自主发现机制上。语言、数学理论、现有算法与软件框架都能成为基础设施。实验要追究的决定包括谁依据哪次真实使用或新可能提出问题、怎样选实现和绑定参数、谁独立验真、谁决定下一次还该不该用。把工具做得更强，不应切断这些决定与原始证据之间的关系。

把一次真实用途留作主线。例如同一组证据撤销后，旧生成器失去资格。谁能发现还有任务等着它，谁能提出需要什么独立证据，谁能找到局部替代方法或在后续动作中重新取证，谁会在恢复后比较新旧两种做法？只要其中一步仍要研究者看了结果指定，这一步就是本轮定位到的人工工作。

### Codex 在实验中的职责

| 时段 | 允许做什么 | 何时中止该批自主性认定 |
|---|---|---|
| 封存前 | 实现通用接口、软件目录索引、独立核验器、实验编排和对照。登记版本、输入权限、现有先验、参考程序、正式参数与统计方法 | 根据验收局号、坐标、时间点、预期答案加专门路由，或把今早两个例题的专有解作为唯一候选 |
| 启动后至本批封存 | 预定程序自行调度。可只读观察进度、归档原始记录和故障。系统能更新知识、绑定、程序、检查和生成方法 | 人或外部模型指定一个新需求、选择某个工具、改参数或源码、挑选成功轨迹、替它指认应补哪份证据。记录首次介入前缀和原因 |
| 封存后 | Codex 做审计、提交结果、修复平台缺陷，开始另一构建的新批次 | 把修补后重跑接在旧批中段，或把已看过用于调参的材料继续称为盲验 |

首轮主组可以使用已装框架、已登记接口和自产程序。启动时建立机器可读索引，调用已有基础能力。新增定向检索由系统先固定实际结构要求，再用不透明标识、参数角色、前提、输入来源和可复验关系找实现。普通文字说明、人工任务名、通用网页与语言模型建议不进入主组的选路。需要比较文字检索时，按第 07 篇另设独立辅助组。首次实验固定可见软件版本及授权边界，运行中允许发现原先没选过的功能。系统自己选择既有算法计为自主调用。仅当它构造出库里没有的组合或生产规则时才另计发明。既有专用解可以作强对手。实验中由人新补的适配器记作本批依赖人工，在下批重新封存后可以成为基础。

## 一、这次提交改变了哪些判断

比较 [288817c7](https://github.com/zdx3578/TddESCat/commit/288817c75cb1d31a79ac62d56d26e8f29bf600e6) 之后合入主线的九个提交。按实际数据流合并解读。[合并提交 d27484ff](https://github.com/zdx3578/TddESCat/commit/d27484ff86589cf46c4c5303a5162221bc1c5f9c) 已把若干专项接入正式运行。第 04 篇关于旧第 3 版选路的判断需要更新。

| 具体问题 | 代码位置及当前逻辑 | 会影响什么 | 首轮必须查到的量 |
|---|---|---|---|
| 正常运行会不会开启生长 | [run.jl](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/run.jl#L241-L259)、[会话](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/run.jl#L302-L306)、[原生后端](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/NativeActionCategory.jl#L102-L119) 正常新局启用逐步复核和方法归纳。冻结评估关闭多项能力及在线范畴后端 | 误用 `frozen_evaluation` 会使实验失真 | 封存的是程序和外部配置。主实验正常学习，保存实际会话与后端身份，禁止用关闭学习的差值冒充新增机制贡献 |
| 反馈能否影响下一次选令 | [6c7b5142](https://github.com/zdx3578/TddESCat/commit/6c7b514266fd84820eab20d30d8914bfd72fa134) 已通过 [OnlineDriver](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineDriver.jl#L1153-L1165)、[选令](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineDriver.jl#L1219-L1227) 接入第 5 版。[GeneratedValue](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedValue.jl#L26-L81) 只比较同一用途情境、同类、尝试数相同、历史已结算的可比候选 | 候选历史最差结果对原案最好结果在各维均不差且有一项更好时，才可改推荐。改推荐仍可能不改最终命令 | 原案、历史缺少、可比、支配、改推荐、最终改令、实际服务、[接续或首次复用](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedValue.jl#L171-L244)、到期保持、未结算原因逐层计数。上下界为历史取值范围 |
| 每步是否真正有复核 | [StepReview](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/StepReview.jl#L375-L443)、[OnlineSession](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineSession.jl#L1643-L1693)、[CognitiveStore](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/CognitiveStore.jl#L2482-L2491) 签发、发令前重查、实收、恢复均已有入口 | [StepFollowup](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/StepFollowup.jl#L157-L207) 中独立且全组有真值即可关闭待查项。修订可能仍然全错 | 关闭后分同答、改对、改错、未作答，反查下一次有没有自动采取措施 |
| 撤证是否真改变判断 | [691548db](https://github.com/zdx3578/TddESCat/commit/691548dbf017fca0e2e85654faa996a6f8efc575) 接入[实读授权](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/KnowledgeAdmission.jl#L96-L130)。[DependencyImpact](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/DependencyImpact.jl#L1-L30) 可只读预演，保留替代证明 | 依赖断开只说明资格变化，不能证明用户程序改变了结果 | 先撤一条路径，再撤全部等价支持。重新执行原调用者和仲裁，记录第一次不同。控制变化另取真实回执 |
| 强控制是否已经有统计依据 | [2f2b836e](https://github.com/zdx3578/TddESCat/commit/2f2b836e4e042f22eb89350f5da94348701c17ee) 引入[预登记](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/ControlRiskAdmission.jl#L51-L125)、[联合判定](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/ControlRiskAdmission.jl#L190-L222)。[实际授予](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/ControlQualifications.jl#L574-L598) 区分未声明和已声明 | 在核查的启动与派发路径未见普遍安装风险计划。局部资格不能推出高置信控制 | 逐项报未声明、未到检查点、依赖样本、缺证、合格。检查设计安装时间，保留失败、未知和多步风险 |
| 未来信息会不会倒流 | [a3ee47ae](https://github.com/zdx3578/TddESCat/commit/a3ee47ae126879eb10a4e1f415bfcddd24373a26) 与 [6db2f2d9 的测试](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/julia/v14_active_control.jl#L515-L526) 修正旧测试中把第八步授权用于第七步的问题 | 最近一次合并是回归修正，不能按一次新游戏成功计算 | 第七步拒用，第九步可重审。对生成程序、软件索引和恢复点做同样的时间倒置测试 |
| 方法能否限制自己的错误 | [RevisionRequests](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/RevisionRequests.jl#L143-L183)、[FibrePolicy](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FibrePolicy.jl#L84-L162)、[FibreRuntime](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FibreRuntime.jl#L196-L242) 已核对历史竞争、停用与恢复 | [方法签发](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineDriver.jl#L2304-L2317) 在本次选令之后。历史计数与独立见证的筛选范围不同 | 原始方法、被选择的答案、实际调用者、将来是否改令分开记。独立留出重新按来源组算分 |
| 能否低成本连续运行 | [e74846c1](https://github.com/zdx3578/TddESCat/commit/e74846c18a0aa7b3c88c806cb63bdc6d6a17e9c6)、[5471ca3c](https://github.com/zdx3578/TddESCat/commit/5471ca3cd8d8db79291592c8051aca2bb1547a9f)、[93bb8498](https://github.com/zdx3578/TddESCat/commit/93bb84982d4a40f9fde247efac116def7c210a46) 涉及前沿、条件与探针复用和可逆归档 | 压缩会影响恢复成本，恢复同一原件不能算新增知识 | 对同输入比较完整结果、顺序、例外、权限，连同索引、复核、重建和峰值资源一起计价 |

### 当前一项最值得消除的人工工作

从同一实现提交重读 [拒用原始记录](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-29-认知能力自主构建/evidence/49-fibre-blocked.json) 的 `finish`。撤上游后退役 196 次调用，74 个候选、1,561 对中独立对为零。拒绝继续使用是正确结果。再看[重证记录](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-29-认知能力自主构建/evidence/49-fibre-reproved.json) 的 `after.counts` 与 `after.comparisons.cached`。新支持下有 595 次可判，其中 505 对、90 错，另有 287 次待答。与沿用原答案的共同作答比较，改对 11、改错 75，净少对 64。两批后续命令数量不同，不能把两批总数相减作因果推断。

关键在[诊断脚本第 154–175 行](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/bench/v22_fibre_reproof.py#L154-L175)和[第 220–225 行](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/bench/v22_fibre_reproof.py#L220-L225)。测试方指定了何时移除支持、何时切到独立库、何时取回新证据。[重证函数](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/bench/v22_fibre_reproof.jl#L93-L116) 已能按角色和根集筛选，生产侧[教例配对](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FibreLessons.jl#L92-L119) 也会自行尝试。**要拿走的是测试者替它安排下一次取证的工作。** 还要允许系统在重证后根据实际效果决定暂不采用。恢复可计算性和恢复默认使用资格分别验收。

## 二、首轮无人指导运行

### 立即启动现状测量，不等新算法

在实际启动前重读实现分支头。若已有更新，检查变动是否解决下篇所列缺口，更新挂接行号，固定真实完整提交号。使用原生机器的干净、固定工作目录及正式公开游戏包。先查是否有同提交同构建已完成的连续前置阶段，满足 [v22_chain_review.py 第 83–110 行](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_chain_review.py#L83-L110) 才续接。任何旧构建的七阶段、专项和故障批只供回归。已有正式采集在运行时，核对身份并只读跟踪，避免重复启动同批。

若尚未开始正式采集，可在原版先独立启动以下两条。第一条使用项目现有默认公开包和外部新目录。第二条的实际参数由启动器从第一条输出首行取得，先核实 `status.json` 的完成状态、批次身份和校验值。这里的目录文字是占位说明。使用项目配置指向的共同原生 Python，从实现仓库根目录启动。

```bash
python -m scripts.v22_acceptance --stage public50
python -m scripts.v22_acceptance --stage intervention --source "本轮已完成的public50绝对目录"
```

这是快速诊断。缺前置阶段时不并入正式验收，也不得拿它来选正式测试的游戏或成功案例。若已在正式顺序中推进，无需额外做这组快诊。记录最先失败的公开命令、协议、资源原因和待查项，不能用统计脚本事后替生产者补发票据。原实现若没记录需求来源或工具检索过程，标为“不可判定”。没有发生机会、从未发起、证据缺失要分开。

- 逐笔从原件复核已知分母，复用 [v22_step_contract.py](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_step_contract.py#L55-L99)、[v22_generated_value.py](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_generated_value.py#L85-L224) 和 [v22_acceptance.py](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_acceptance.py#L358-L420)。保存 `manifest.json`（本次构建）、`status.json`（是否完整及失败原因）、`checks/batch/summary.json`（每款实际运行）、`checks/receipts.json`（完整回执核对）及 `checks/health.json`（逐窗健康检查）。
- 新增一个重点诊断。[current_value](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedValue.jl#L26-L33) 要求已计价数与本用途尝试数相等，[结算](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedValue.jl#L171-L244) 对失联、过期等记未计价。因此一次未结算可能让该范围后续一直缺比较资格。按同一作用域及上下文报告首次失配、连续未恢复长度、以后有无可比较机会、边界和撤证。保留全部尝试，禁止将未结算填成成功或直接删掉。
- [准备期保护](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedSettlement.jl#L145-L154) 与[两段结算](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedValue.jl#L159-L169) 的违约字段反映开启时的检查。若实际用途要求一直保护到第二令或更晚，需按原定期限逐帧复核，另列未检查。不能凭两段终值正确推出全过程无损。
- 记录 [正式配置](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/config/v22_public25.toml#L13-L47) 的 25 款、每款 50 步、每五步诊断及尾窗。记录失败和早停，区分实际计费、选中与有实收。只读正式公开接口。ACTION1 至 ACTION5 分项，ACTION6 按完整坐标、`grid_to_screen`、菜单、回显和目标成员核验。ACTION7 隔离，重置、跨关、断档另计。关卡进度以公开 `env.metadata["levels_completed"]` 的实际变化核算。
- 不更换主程序、不手工指题。若系统遇到证据不足而放弃，保留本次合法拒绝。若确有用处却只能等待研究者决定下一步，把证据链的第一个缺口列为首要实现项。

### 接下来只交付两件事，沿用原四个里程碑

**第一项交付，自动出题、查找与调用。** 对应原里程碑一、二。按[接线算法](06-从自主提出需求到搜索调用已有软件的接线算法.md)把公开交互和真实计算失败、原先不可执行而刚变得可行的操作接入同一条需求链。先查现有软件，再组合或生成。下一次真实机会有原用途取用，撤走关键路径能定位变化。无须先取得控制权。至少能交付一个按实际用途产生的新绑定。用已有软件直接满足也计入。 先核对该要求能否在未查询候选名单时从同一前缀重建。删去某一软件可以改变解法，不能倒改已发生的缺口。

**第二项交付，自动判断效果、停用与恢复。** 对应原里程碑三、四。先证明新结果改变正式预测、保护、控制或计算中的一项。反例到达自动限制错误范围，有待解决用途则自行寻找替代证明或独立取证，恢复前重新比较。对跨任务发明，另检验生成方法如何因失败而改变，并用它产生另一个任务的新程序。把后者列为更高层证据，避免首轮被无限扩大。

两个交付都使用同一最小实验单位。一项用途从提出到选择、调用、复核和再决策，能由原始记录顺序追完。每个环节记录真实执行者及依据。若一个系统只能自动解决预先编好的问题，单列为“指定用途自主求解”。如果它自行发现需求并选中现成算法，记录“自主发现与调用”。由此可以精确指出脱离 Codex 到了哪一步。

## 三、对照怎么做才能区分会调用、会学习、真的有用

先登记比较规则，不提供具体游戏题目。对照分为同一时刻的局部因果检查和独立运行的整体比较，两类结果不合并。

| 实验 | 具体操作 | 哪个结论成立 |
|---|---|---|
| 指定用途校准 | [第 08 篇](08-去掉工具名称以后公开差分能否决定搜索结果.md)在旧历史上改变结果分组、重排读数、删除信息。正式接入后以相同已知行对照原生分解 | 已验证有限目录内的结构选择。自动产生用途、正式绑定和后续实际收益另验 |
| 完整运行 | 通用内核、获授权的本地软件和正常在线学习。无专用提问脚本。先从实际后继或可检验的新复合生成要求，再搜索。新绑定交付原使用路径并由后续事实结算 | 能否独立提出有依据的需求。人工指定的三类要求、审计输出与未来事实不得进入发现器 |
| 只屏蔽新交付 | 在相同公开前缀、相同旧知识的隔离副本上，只去掉该项新绑定对调用者的贡献，保留原基础软件、替代证明和其余学习。另做移除全部等价支持的诊断 | 新绑定是否改变结果，是否仅替代原有相同功能。若替代路径同答，另核成本 |
| 只屏蔽新发现路径 | 同一构建额外开独立新局。保留现有学习、固定业务读者、相同软件，分别阻止新增的失败触发、可能性触发或二者。停用一种触发后其他渠道仍可合法找到相同解 | 两种动力的边际贡献。按实际来源判定，缺其中一组时不宣称两者各自有效 |
| 只屏蔽后天保留 | 通用发现器和软件仍可重新算。禁跨机会读回本批新生成的绑定、适用域和路由经验，清除对应派生缓存，保留原始可读历史及原系统学习 | 临时求解能否解释成绩。若重新求解同样正确，比较时间和占用。不得把同前缀临时删一个项当作整局无记忆 |
| 真实动作对照 | 同一事前用途和可重建公共前缀，各自独立开局重走已知前缀，到决策点后分别执行完整与屏蔽版本选出的合法命令。只比较事前已承诺的成员、保护与期限 | 局部预测变化是否传到动作，以及不同动作的实际结果。未发令、前缀不符或无回执都不猜测 |

**先跑完整运行与同前缀屏蔽。** 其余独立组在同一构建、正式统一参数、独立目录下由预登记的编排器自动启动。用预定种子平衡同一游戏各组先后顺序，各组无共享可写缓存、知识和选择记录。每个比较都按真实可用前缀逐项对齐。首次命令或回执分歧后停止逐步配对，保留各组全局表现。公开前缀相同无法保证隐藏状态相同，不能读隐藏状态来筛局。独立重复后按游戏汇总波动。

同一入口[现有干预](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_forks.py#L354-L405)会先登记再分叉。[生成路线对照](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_generated_forks.py#L19-L53)里的备选未必是只删除本次新能力的命令，[原报告](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_generated_forks.py#L279-L296)明确不授予因果功劳。新增对照要保存去除此项后原仲裁完整重算的结果，二者相同才可共用一次回放。需要多步时各自执行并保存真实后继，禁止将原轨迹之后的回执贴给另一命令。

### 先固定读数，防止只挑好看的指标

- 建议第一轮把**独立确认的局部生长链数**作为主读数。分母是经独立观察器从全部原始替代、受阻调用和实际复合重建的不同需求数，另报观察器覆盖了哪些入口。相同来源、作用域、承诺、成员与时相的别名只算一次。先按发生时序固定资格，再读取成功与否。若观察器本身漏项或无法恢复分母，只列个案，不报闭环率。
- 进一步检验预测时，以原合格义务中整组确认正确的比例为主。主对手用当前主线、完整最近同命令前例、维持原值、已有相同用途的直接算法，逐一同域比较。计算和控制只按各自指标签收，不能跨项抵消。筛选了错误触发点后必须在后来全部合格机会再算，不能只挑原方案已错的位置。
- 建议默认长期评价把全部 25 款逐款公布，给出各款配对差值、平均差、最差款及去最大贡献款后的平均差。以游戏为单位成对重采样，沿用配置的 10,000 次、种子 220526，报告探索性 95% 区间。无可比机会的游戏保留并说明，只在可比游戏上计算差值。重复前缀归同组，样本相关或无法支持总体推断时只描述这批成绩。若主指标区间仍跨零，保留验证资格，不升级为稳定获益。该区间不为单个控制动作签发许可。

### 预先约定怎样读成绩

1. **最小存在性。** 在无人介入的一条连续历史中，先有真实未满足的需要或真实新可行的用途，再有系统主动查询、绑定、验证和发布。后续独立机会实际取用，相对不交付有正确结果、有效拒绝、降低同结果计算成本或受保护的真实目标改善之一。再有一次根据反馈作出的保留、限制或修订，且后续执行体现了这项决定。这证明一个局部实例。一次无记忆的函数调用不够。 需分别指出原始发生、结构依据、首个搜索时点、首个工具绑定与独立使用时点。程序内部先后可用同一步内的顺序证据表明。
2. **本轮完整闭环。** 失败与可能性各至少一条独立可复核的链。另有一个已使用能力被反例或撤证限制，系统自动重找证据，重证或改造后在后续独立机会重新交付、复验。同一条可以兼具修订，但同一事件不能同时作为两种动力的独立成功。没有自然反例时报告未检验，预定注入仅能证明抗故障能力。
3. **值得常用。** 每种用途固定最强可用直接解法和当前主线，在开发资料上确定比较对象并封存，同时保留每个强对手逐项结果。共同作答净改对为旧错新对次数减旧对新错次数。另报新增答对、新增答错、放弃正确、放弃错误、双未答、缺真值。独立确认组去重，按游戏等权及总量分别报告，去掉最大贡献款再算。缺答不可借降低覆盖获得优势。
4. **可交付的实际改善。** 整组正确率按有完整实收的整组作答计，覆盖率按已发完整答案除以合格机会计，兑现率按确认全对除以全部合格机会计。另报已答但无真值。完整轨迹、端点、先变后复原、非空多格、全部不变分别统计。控制比较从准备前尚未达成到期限内整组达成且必要保护从未失效的差值，同时统计丢失原目标、目标外变化、额外动作、关卡。计算比较包含检索、编译、验证、失败候选、缓存和恢复。成本同答有利只能记作计算改进。
5. **允许长期退出。** 限于已声明用途。新批独立复现，强对照下主指标净增为正，去最大贡献款仍为正，保护、覆盖和关键成本满足事前约束，退化能自动隔离和恢复。按同款配对、游戏为簇给出不确定性。样本不足只作描述。稳定控制另走风险准入。若只证明了计算改进，Codex 可以退出这一计算的日常选择，动作决策的缺口仍保留。

## 四、交给本地 Codex 的启动顺序

保留[第 03 篇](03-对照最新实现修订认知能力自主构建四个里程碑.md)和[第 04 篇](04-什么时候可以把Codex移出认知生长过程.md)的分工。第 05、06 篇给出顺序和接线。第 07、08 篇给出主组的结构搜索边界、反向试验和校准基线。第 09 至 12 篇统一六种搜索的入口、递归与实证要求。实现提交仍在上述实现分支，实验改动先读项目文档并核对本次实际源码。单独的研究和计划保存在固定文档分支，实际结果按执行日另存。每个提交保留分支、完整构建号、文件与测试命令。

1. **先记录现状。** 无需等待新增执行器。固定现有构建，按第二节做快诊或跟进同构建的正式采集，出第一份未干预记录。未发出第一条命令时，报告拦截启动的真实原因。启动器故障和认知失败分开。
2. **再做可证伪的最短改动。** 先读[主循环接线与逐项闭环验收](12-主循环接线与逐项闭环验收.md)，检查两处提案时点和同一前缀的交付。 先在 [v22_regression.py](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_regression.py#L279-L289) 登记第 06、12 篇的失败测试。沿原有目录、需求、发布和结算路径接通首个未满足需求。测试只向系统暴露公开历史和通用软件契约。删除具名路由、交换软件别名、屏蔽一条证据后，核验器必须能区分是否有实际变化。只改通用机制，保留原有强直接程序。
3. **最后封存新构建并一次运行。** 建议新增 `scripts/v22_autonomous_growth.py` 管理独立对照和 `config/v22_autonomous_growth.toml` 固定比较条件、测试顺序、输出位置、可用软件及风险声明。这两个文件是待实现建议。已有正式配置仍由 [v22_acceptance.py](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_acceptance.py#L71-L167) 原样校验，新增设置单独封存。正式主组不改含义，研究对照独立存放，不得伪装成标准阶段。

下列是编排器应调用的真实入口和顺序。以项目共同原生 Python 执行，每个进程成功后读取批次的原始目录和身份，再把依赖目录传给下一阶段。相同前置目录在两处复用。`--source` 必须显式填写，规避[干预自动选最近批次](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_forks.py#L288-L315)和[迁移自动选最近批次](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_transfer.py#L34-L53)。所有产物放在源码和数据包之外，阶段不交叠，不能把快诊插入已封存的顺序。

```bash
python -m scripts.v22_protocol --check
python -m scripts.v22_acceptance --stage regression
python -m scripts.v22_acceptance --stage replay
python -m scripts.v22_acceptance --stage readers
python -m scripts.v22_acceptance --stage derived
python -m scripts.v22_acceptance --stage constructions --source "本次derived绝对目录"
python -m scripts.v22_acceptance --stage refine --source "本次derived绝对目录"
python -m scripts.v22_acceptance --stage methods
python -m scripts.v22_acceptance --stage public50
python -m scripts.v22_acceptance --stage intervention --source "本次public50绝对目录"
python -m scripts.v22_acceptance --stage public300
python -m scripts.v22_acceptance --stage transfer --source "本次public300绝对目录"
```

[各阶段的实际参数](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_acceptance.py#L380-L439)和[统一顺序](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_chain_review.py#L19-L24)随构建核实。[全链复核](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_chain_review.py#L241-L288) 调用 `python -m scripts.v22_chain_review`，用 `--build` 给出完整实现提交，按顺序逐项重复 `--stage` 传入已封存的阶段目录，`--papers` 指向 [8feaf953 的原计划目录](https://github.com/zdx3578/TddESCat/tree/8feaf9532505f71d498bd326e56950cc66e04844/docs/changelog/2026-12-29-认知系统的多维架构与决策闭环) 中[五篇原文](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_construction_review.py#L18-L25)所在目录，`--output` 使用新的外部目录。收齐后用 `--require-complete`。该程序明确保留 `formal_acceptance=False`。另由新核验器从原始记录判断上述闭环。

正式迁移已有[冷启动与封存库对照](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_transfer.py#L315-L375)，双方继续在线学习，按[可比前缀](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_transfer.py#L82-L104)对齐。若要认定生成方法迁移，加做只带抽象生成方法的实验，排除目标同族的全部学习来源，不带旧答案、具体命令、坐标或游戏身份。必须用其产生新程序，重做同题去掉该方法的对照。用预置库成功只能证明库有用。

### 每五步及批次结束必须交付的结果

- **第一项可复查的成功与第一项未解决的请求。** 各给出原始命令、前缀、确认根、实际需要、候选来源、拒绝理由、所选实现及参数、签发、取用、撤证对照、回执和下一次决策。没有成功时保留空结果。
- **所有需求的去向。** 每个触发原因分别列合格机会、独立需求、直接找到、组合、生成、缺前提、合法拒绝、发布、实际取用、改变判断、改令、产生收益、反驳、重证及再次使用。每个需求按当前最早断点只计一次，另外保留完整历程和并行来源。未观测的字段标未知。
- **是否仍依赖 Codex。** 每次外部介入注明原因、前后版本及第一次受影响的决策。无人介入且没有任何学习机会，只能说完成无人值守运行。发现缺少软件适配器、缺新原语、独立证据不足和已有功能不会调用，分别列出。按实际未解决并影响决策的独立用途数排序，附计算开销和原始案例。

**本轮退出标准**是报告“哪些用途已经能在无人指导时变得更好，哪些仍要人做哪一个决定”。只有强对照、独立再用、自动限制与恢复均有依据的范围，才从日常人工开发清单中移出。
