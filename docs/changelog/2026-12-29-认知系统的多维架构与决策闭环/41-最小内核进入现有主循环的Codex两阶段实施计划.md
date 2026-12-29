# 最小内核进入现有主循环的 Codex 两阶段实施计划

台北时间 2026 年 12 月 29 日，星期二。原实施分支 `impl/2026-12-26-v22-cap-gap-cognition`，只读核对 [50cef03e7fe0](https://github.com/zdx3578/TddESCat/tree/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。本次提交到 `docs/2026-12-26-v22-cap-gap-cognition`，只含文档与嵌入式研究程序。下面的生产修改尚待实施。接续[原有两阶段计划](33-面向Codex的最小基础与递归发明实施计划.md)，本轮把前置条件改为“由真实用途触发可检验分歧”，不另建第二套运行时。

先阅读[构建原理](38-从首笔动作差分到自主预测实验和控制的最小内核.md)、[删项与再遇实验](39-从后果分歧生成事前读法和验证程序.md)、[主动选择与局部控制实验](40-原生范畴生成实验与控制请求的双命令实证.md)。复算命令和全部算法实现见[第 42 篇](42-预测产生与复用判断的完整复算程序.md)、[第 43 篇](43-原生实验选择与双向控制的完整复算程序.md)。研究程序的职责是提供固定事实与对照。生产端复用现有 Julia 证据和执行流程，通用有限映射构造由原生 Categories, Algorithms, Programming（范畴、算法与编程框架，CAP）负责，不将研究脚本并列部署成另一条决策路线。

## 一、先确认接入处和真实断点

| 具体问题 | 源码位置 | 当前逻辑 | 后果 | 解决方案 |
|---|---|---|---|---|
| 终点预测不足以验证过程 | [ActionFrameDiff.jl 8–81](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionFrameDiff.jl#L8-L81)、[OnlineSession.jl 597–635](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L597-L635) | 已有相邻窗口和端点，接收处已建立动作样本、区域与已有判断 | 只读末帧会遗漏中间变化后恢复的 371 笔 | 保持原件唯一。按实际用途独立派生端点、窗口顺序和受保护成员读法，共用同一发生身份 |
| 旧例存在但新问题还得被命名 | [Discovery.gi 1019–1067](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L1019-L1067)、[UnclaimedObservations.jl 64–95](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L64-L95)、[UnclaimedObservations.jl 369–437](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L369-L437) | 原生和宿主都描述若干固定遗漏类型，原生选择同定义的首个代表 | 未在这些分类里的后果分歧不能直接生成新问题，两侧逻辑存在重复 | 从读数、实际后果、未消费输出和可替代程序构造分歧。旧名降为输出解释，原生端保存完整成员与投影证据，宿主只编码和验收 |
| 时序特征和观察端口在入口已选好 | [ProcessConditions.jl 4–34](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ProcessConditions.jl#L4-L34)、[ProcessConditions.jl 58–121](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ProcessConditions.jl#L58-L121)、[RecursiveDiscovery.jl 363–406](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RecursiveDiscovery.jl#L363-L406) | 过程问题依赖给定菜单、前置索引及命令。七项登记读数按不同标签的位分别求切分再取并。通用分辨器接收外传端口 | 各位独立成立不能保证联合不可删。上游未提供的维度不参与竞争 | 从冲突样本反查事前原端口，按联合后果求删项见证。在同输入异答时，延长到上一笔真实窗口或历史前缀 |
| 矛盾在进入实验前消失 | [UnclaimedObservations.jl 119–157](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L119-L157)、[UnclaimedObservations.jl 199–231](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L199-L231)、[UnclaimedObservations.jl 234–262](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L234-L262) | 指定接触读数第 2 至 5 列，区分未完成可返回空，调用处跳过，主动候选限于 repeat | “没有适用问题”和“有问题但当前分不开”合流。最需要提问的反例被排除 | 无适用前提不发令。另存已出现的冲突、待补证据及每项解释会预测什么。能分开的命令才转实验 |
| 同一命令的多个读者会丢失或拒收 | [OnlineDriver.jl 1039–1044](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1039-L1044)、[OnlineDriver.jl 1740–1752](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1740-L1752)、[ActionAgenda.jl 1539–1552](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionAgenda.jl#L1539-L1552)、[UnclaimedObservations.jl 264–283](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L264-L283)、[UnclaimedObservations.jl 307–335](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L307-L335) | 被动项取首个，伴随观测至多一个，结算可读多项但恢复也有限一项的条件 | 仅把一个字段改为数组会破坏恢复，或让同一命令多投票 | 同时修改提案、冻结、结算与恢复。按完整命令合并服务，独立保留各项检查，投票来源单独唯一化 |
| 何时尝试部分取决于步序 | [InterventionLearning.jl 143–202](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InterventionLearning.jl#L143-L202)、[InterventionLearning.jl 272–283](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InterventionLearning.jl#L272-L283) | 已有目标和对象实验，也有确认次数的奇偶、模七、重复次数平方间隔 | 固定时间出现不保证作用前提恢复或能裁决争议 | 将尝试条件交给定义域重访、未决问题可分性和真实再用效益。保留动作可用性检查与实际使用覆盖记录 |
| 新预测容易在仲裁结束后才挂上 | [OnlineDriver.jl 545–578](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L545-L578)、[OnlineDriver.jl 878–952](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L878-L952)、[OnlineDriver.jl 1135–1195](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1135-L1195)、[OnlineDriver.jl 2233–2275](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2233-L2275) | 候选准备、任务仲裁、选定后做预测、保存决定和派发凭据各有时点 | 只在最终预测处接入不能改变动作 | 在第 1143 行仲裁前提供竞争后果，选定后核对范围及版本，最终提交只绑定实际命令 |
| 改变选令与真实受益可能混记 | [InformationRoutes.jl 108–167](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InformationRoutes.jl#L108-L167)、[GoalLearning.jl 29–38](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalLearning.jl#L29-L38)、[GoalLearning.jl 45–92](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalLearning.jl#L45-L92) | 已有重算不同路由的比较，进度检验明确将同轨迹后续标为非独立干预 | 拿路由差异当收益，或拿局部颜色命中当进度，会污染目标 | 继续区分决策变化、真实后果、独立对照和公开进度。对未执行分支保留未知 |
| 控制证据必须按适用范围撤销 | [ControlQualifications.jl 461–545](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ControlQualifications.jl#L461-L545)、[ControlQualifications.jl 709–779](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ControlQualifications.jl#L709-L779)、[Transactions.gi 291–321](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L291-L321) | 已按使用、证据、授权、撤回状态及范围执行核验 | 绕过此处直接提升新局部规律会失去撤销链 | 只交候选用途和成员证据，沿现有控制审核。方向、范围、保护项、来源变化均触发复核 |

## 二、里程碑一　从公开发生到可撤回的事前预测

**完成条件**　从空的对象、问题、特征和方法选择记录启动。给定真实前缀和实际命令，能交出第一次有依据的预测、一次删项见证、一次未来失败、一次针对原因的修订，并在再次满足前提时重新验证。此阶段允许随已经选定的真实命令观察，不能凭这项研究判断额外派发命令。

### 第一步　把原始作用和用途分开

在 [OnlineSession.jl 1194–1199](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1194-L1199) 及 [AdjacentEffects.jl 482–539](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/AdjacentEffects.jl#L482-L539) 复用已有结算和记录。以已经存在的发生身份引用原始窗口与端点。每个编辑的输入是位置与原色，输出是该次真实角色下的新色。恒等项可压缩存储，但不丢地址。所有读取附可见时点，未结算的这一笔绝不能混进旧例查询。

- 首次没有实际调用时，把“下一笔可独立观测的端点”标示为外给的启动方向。出现真实调用以后，记录调用者读取过的值，替换该值并重算至首次不同的决策。若下一次调用缺的是编辑输入资格，预测是否满足该资格。若消费的是整个轨迹，末色相同仍须验证过程。
- 逐组记录同一次命令的发生集合、实际编辑、完整成员映射、程序版本。发生集合指出可回查的原始样本，实际编辑决定分组，成员映射用于逐一验收与恢复，版本隔离已经被撤的计算。分组每次按旧类与已结算编辑取联合像。第一次全空变化保持一类，不强行制造区别。
- 程序的读取路径仅列真实用过的端口。原始命令、画面和已结算历史是可用来源，游戏名、步号、回执编号和档案角色只用于审计。保留终局和重置本身的风险事件，不把它们当作段内普通颜色样本。

### 第二步　将分歧、删项和定义域重访接入原生计算

在 [Discovery.gi 1019–1067](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L1019-L1067) 所在包补通用入口。由宿主提交带边界的整数有限表，在原生端做联合像、读数纤维冲突、等化子和必要条件验证。回传原成员索引、冲突样本对和删除后会混入的旧例。索引用于恢复真实身份，不能作为预测特征。复用同一已连接工作进程，按相同有限域与版本批量计算。只算真正不同的映射。缺包或验证失败显式记录未完成，禁止静默换一套手写认证。

```text
生成一次局部判断(调用, 事前输入, 旧样本)
    如果本次调用需要的是一个未来值，先求会改变其答案的值类
    以同段旧样本为起点
    只要还存在异答对
        取能说明差别的两份原始旧例
        对齐它们发令前的已知读数，取等化子补集
        没有区别时，沿它们的前驱向前追溯到最近不同的可见历史
        仍然相同则交还冲突证据，不能用当前结果补齐
        选择能分开这两例的实际读数，保存来源
        按当前读数限制支持集，变空则交还缺答
    冻结支持集和原预测
    在完整旧样本内查验删除每个已读条件是否引入异答
    可删则移除，不可删则保留一个独立旧例，最后整体复核
    将完整条件与删减条件在首次实际满足输入前提时并排检验
```

有多条可区分读数时，先缓存同一旧例对的差集。对每个读数计算尚未分开的异答对数减去按此读数分桶后各桶内异答对数之和。桶内异答对数等于总对数减各答案内部的同答对数。优先选择能消去更多冲突且不新增读取成本的读数。其余保留可替代关系，成本不可比较时不随意写死权重。先查命令与反向查画面仅作第 39 篇复算对照。每项条件有删除反例也不能证明全局最短。找不到可用读数可登记确定性失败，继续观察更长历史或重复分布。

### 第三步　冻结后结算，结算后才改学习器

在 [OnlineDriver.jl 1698–1707](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1698-L1707) 和 [OnlineDriver.jl 1740–1752](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1740-L1752) 按最后采用的完整命令冻结读者。一个读者必须能说明谁用了这个结论、用哪些过去事实、许诺了什么、哪种回执会否决它、何时再用。每项都可独立恢复。通过 [OnlineSession.jl 1312–1360](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1312-L1360) 和 [OnlineSession.jl 1612–1628](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1612-L1628) 对齐此次回执并形成只读判断。按 [OnlineSession.jl 1653–1684](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1653-L1684) 的现有结算边界提交新增结构与修订，重复恢复同一事件只能产生一次信用变化。

- 保留两份判据。差集只结算两程序相对得失，全体公开读数负责检出共同漏报。两者均错时生成第三种结果，不能硬分胜负。
- 非恒等写入真实成立后，按输入前提为所有受影响成员登记下次可用机会。定位维护用旧编辑输入色和公开位置，不将地址误作物体。若前提再现前遭遇撤证、跨段或输入绑定更换，终止待办并保存原因。要比较冻结旧版本的迁移时用只读副本，不能借此恢复行动资格。
- 一次错误先定位最早发生问题的环节。真实回显与命令不合先检查绑定。组内成员实答不同则分裂。删项版错而完整版本对则撤对应简化。两者都错则扩充证据或更改假设。目标外受损单独撤控制资格。旧例及无关用途保持有效。

## 三、里程碑二　从问题改变选令，到局部控制、进度和自我修订

**完成条件**　至少能复盘一条新问题在仲裁前怎样改变实际选择、这条命令能裁决哪些问题、回执怎样改变下一条规则、是否出现后续真实收益。另有一条局部请求虽达成却因保护条件失败而失去控制资格的记录。没有真实进度对照时只能交局部检验，关卡控制保持未完成。

### 第一步　让提问实际参与选择

在 [OnlineDriver.jl 878–952](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L878-L952) 准备真实可用命令，根据当前菜单和前缀合并相同完整命令。ACTION1 至 ACTION5 分别维护已尝试、缺答、对照与后果。ACTION6 依据真实可用成员和候选点绑定坐标，沿现有 `grid_to_screen` 换算并核回显，区分格点位置、屏幕坐标与完整命令。已有坐标与新点提案分开评估，新点不能继承旧点结果。ACTION7 按独立边界处理。做离线校准时先复现第 40 篇限定在有历史完整命令上的结果。

给每个命令收集竞争版本，包括未删条件与删减条件，最近同令与新条件读法，不同操作组合与不同方法选择。两份判断只有成员、时间范围和用途同型时才能比较。对共同可答域计算分歧，对单边缺答单列覆盖，对共同未知记录需要哪类证据。历史实验中无支持处采用原色完成全图计分，生产端不得由此宣称不变。

在 [OnlineDriver.jl 1135–1195](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1135-L1195) 的 `task_arbitration` 调用之前交入提议及其可检验后果。禁止把同一命令附带的问题数转为票数。修改 [InformationRoutes.jl 108–167](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InformationRoutes.jl#L108-L167) 记录哪项直接提案、排序或历史影响改变了决定，保持公开输入、权限及候选来源固定，重算删除该来源后的选择。两次选令不同只证明参与了决策。

```text
为每个允许命令计算实验用途
    由各竞争预测的有限映射提取分歧组和可检验的支持差
    将同一个组、同一问题、同一后续决定的重复读者合并
    若不同回执都不会改变现有用途，只随已选命令被动观察
    对每个有预期作用的真实后续决定
        从同范围的已结算历史估计再用概率、过期比例和支持数
        依可能结果更新临时副本，重算最佳后续选择及其损失
        记录本次实验后预期减少的损失、实际动作代价及风险
    证据不足时标注未知，保留其能直接裁决的争议和新覆盖
    先排除越权和违反保护者，再按有依据的目标和实验价值比较
    平手记为平手，照原有合法仲裁处理，不给候选伪造收益
```

首次落地先将第 40 篇的分歧组数作为可证伪的排序方案，与等概率、分歧格点、频率、乘积和少见命令对比。再接[下游实际价值](38-从首笔动作差分到自主预测实验和控制的最小内核.md)。已结束的待办中“获得真实再用的数量除以已完成或到期的数量”可作再用频率的经验估计。未到期的待办独立列出，分母为零时保持未知。不能把同前缀中未执行命令的成绩设成零。实验导致后继情境改变时，固定主轨迹样本价值和实际控制回报分两份报告。

### 第二步　从预测结果反查命令，逐层授予资格

1. **提出能力问题。** 对指定成员和允许命令构造有限结果像。若两个命令得到同一个预测结果，不发双向控制承诺。若存在不同输出，对每个预测结果保留能实现它的全部命令。组内成员若不一致，改用整组有序结果。
2. **接入真实用途。** 找现在未满足的作用前提、保护要求、合法目标或已验证的进度关系。若某命令的可达结果满足另一项作用的定义域，由此导出一个候选子目标。以满足该前提后，下一动作是否真的可用、是否仍符合保护和进度为后续检验。没有调用者的结果可作为实验，不直接写成任务目标。
3. **问清需要保持什么。** 将可达结果与目标同时拉回到命令域，再与已满足的权限和保护条件取交。指定组、允许受影响范围、明确要求不变的部分、尚未知风险分别留存。没有依据把整张图都当保护区，也不许在看到副作用以后扩大允许范围。找不到许可命令就报告哪一项约束排空了候选。
4. **领取一份真实授权。** 把唯一选定的完整命令、范围、引用的证据与待观察者一起冻结。经 [OnlineSession.jl 2195–2249](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L2195-L2249) 校验前缀、命令、授权仍一致后，使用 [OnlineSession.jl 2145–2174](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L2145-L2174) 已有实际派发通道。过期只归档未发出，禁止私自换令。实验副本无派发能力。
5. **按用途结算。** 逐成员核目标色、实际影响、未知写入、受保护处和中间过程。对照成立仍只限同一前缀下两条具体命令。跨前缀独立复验、作用归因、反向命令、稳定性、可交给下一动作与真实关卡提升各有自己的证据。后继进度读取公开 `levels_completed`，另核终局、重开与换段。复用 [ControlQualifications.jl 709–779](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ControlQualifications.jl#L709-L779) 及 [Transactions.gi 291–321](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L291-L321) 做拒绝、撤权、恢复与重复提交检查。
6. **回写生成方法。** 把生成路径、完整和精简的两份判断、实际删项损益、目标外损失、运行时间与真实再用连接起来。先在更晚前缀上比较不同删序、读序、实验选择方法。若删项在不同场合的结果相反，对两份过去的计算输入运行同一异答对分离器，生成决定何时删的程序。新程序只能在其未参与生成的后续资料上取得新信用。方法不能改写原始回执、解除外部权限或批准自身使用。

```mermaid
flowchart TD
    Use["真实调用或未决冲突"] --> Proposal["仲裁前比较合法命令"]
    Proposal --> Question["模型分歧和待验证问题"]
    Proposal --> Goal["结果像和可达子目标"]
    Question --> Authority{"有许可且有实际用途"}
    Goal --> Authority
    Authority -->|没有| Hold["保留未知和所缺证据"]
    Authority -->|有| Freeze["绑定一条命令与全部检查"]
    Freeze --> Dispatch["已有通道只发一次"]
    Dispatch --> Receipt["公开回执逐项结算"]
    Receipt -->|预测或保护失败| Revoke["按范围撤证"]
    Receipt -->|有后续使用| Credit["重算实际收益"]
    Revoke --> Use
    Credit --> Use
    Hold -->|新证据出现| Use
    classDef incoming fill:#e5f4ff,stroke:#27619f,color:#113758
    classDef allowed fill:#daf5e9,stroke:#227358,color:#114332
    classDef watch fill:#fff3d6,stroke:#966100,color:#623e00
    classDef fail fill:#ffe0e7,stroke:#b33d65,color:#6c1733
    class Use,Proposal,Question,Goal incoming
    class Freeze,Dispatch,Receipt,Credit allowed
    class Authority,Hold watch
    class Revoke fail
```

## 四、闭环验收与交付顺序

### 源码级回归入口

| 现有测试 | 必增检验 | 失败说明 |
|---|---|---|
| [tests/julia/v22_unclaimed.jl 5–26](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_unclaimed.jl#L5-L26)、[tests/julia/v21_unclaimed.jl 51–76](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_unclaimed.jl#L51-L76)、[tests/julia/v21_unclaimed.jl 109–133](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_unclaimed.jl#L109-L133) | 同命令多个未决读者只派发一次，投票数不变，每项都能恢复。漏项、重复、改命令、替换证据均须被拒 | 不能只改被动选择，不改恢复与核销 |
| [tests/julia/v21_process_conditions.jl 38–79](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_process_conditions.jl#L38-L79) | 七种既有读法不足时保留冲突并从真实事前位置取得新读法。跨段不复用。完整输入相同而异答须报告未知 | 无法发现新端口，或错误宣称确定性 |
| [tests/julia/v22_information_routes.jl 5–5](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_information_routes.jl#L5-L5)、[tests/julia/v21_information_routes.jl 65–110](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_information_routes.jl#L65-L110) | 逐一去除提案、排序及历史影响，核对是否真正换令。换令但后果未改善时不得加控制信用 | 决策参与被误当成控制收益 |
| 以第 42 篇同源公开样本增加原生对照 | 每一保留条件去掉必引入异答，原样本可回查。两命令相同输出不求逆，三命令两结果保留多原像，全体成员均验证 | 数学见证不完整或偷换成代表正确 |
| 沿现有真实动作执行测试加入恢复和权限变更 | 结算前中断后恢复仍只记账一次。授权消失不得发送。目标内命中但保护失败仅撤关联资格 | 同步、权限和撤回链断裂 |

### 验收次序

1. **固定历史重现。** 第 42 篇先执行完整来源核验。短档 1,250 次、长档 7,500 次先提出判断后筛选。连续可比 1,235 和 6,954 笔。原实验配置须复现长档 180,102 格点错误、600 次非空整图命中、72,065 次再遇中的 2,275 次改善和 247 次损坏。不得把这些数写进生产条件。
2. **盲读与抗泄漏。** 替换尚未开放的回执、主次标签、旧评分或旧目标，先前承诺必须不变。颠倒候选顺序只允许同一排列作用到答案。另一臂不能进入主训练。删项见证、真实后果检查和使用记录按原发生身份相连。生成当步的回执不作为该步的训练前提。
3. **原生与真实对照。** 第 43 篇固定输入复现 1,014 个盲读事件、993 个可比事件、670 个唯一首选与 343 个历史未覆盖。核单请求的 907、655、226、202 和零目标外变化的 0 次。固定历史端点另核 7,009、4,643、20 项。新算法若改变候选集，应在同一固定任务与全机会分母下另报，不要求复刻旧结果。
4. **主循环实跑。** 沿项目已有正式公开入口先做官方 25 款每款 50 步诊断，再做 25 款每款 300 步统一配置。保留每款、每动作、坐标和作用域明细。对真实分叉做可复核的独立前缀实验。按时间划开生成与检验，再做按游戏留出。均需报告无机会、未执行、同轨后续和独立干预的数量。不能用归档重算代替该步。
5. **五步诊断及撤证再用。** 每款每五步交出一条可追踪记录，分别列出新增与撤回读数、缺答原因、共同漏报、哪次选择真正改变、是否实际派发、试验后首次再用、局部达成、保护违例、进度、原生调用与复算耗时。能沿同一链找到最早失误、受影响用途、修订版本和下一次成功或再次失败。未再用就保持未闭合。

每个里程碑完成一次提交并推送实现分支，说明所对应的固定输入、变更范围、真实失败及未通过项。若实施跨越较长时间，按项目节奏持续小步提交。研究结果只能证明公开归档上的有限行为。当前最重要的上线判据是**能否从一项早先不知道要问的问题出发，在发令前实际改变选择，随后有真实证据决定这次改变是否值得再用**。
