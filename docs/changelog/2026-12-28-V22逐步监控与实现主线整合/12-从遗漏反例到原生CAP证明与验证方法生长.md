# 从遗漏反例到原生范畴证明与验证方法生长

台北时间 2026 年 12 月 28 日，星期一。实现基线 [17a3587f](https://github.com/zdx3578/TddESCat/commit/17a3587fd0130aac4afc945c905117038058eb7c)。[源码位置](11-从像素构建到机制使用的必要关系溯源.md) · [真实回放](13-公开轨迹的关系发现反证与后续复算.md) · [本地实施与验收](14-本地Codex两项实施与关系完整性验收.md)。下文是拟接入的算法。现有函数均给出链接，伪代码里的中文过程表示待实现的行为。

**每次认知有两个不同的证明问题。** 第一，给定关系是否真的成立。第二，手上的关系是否足以支持这一次结论。前者可以通过交换、回代等核对。后者要从独立原件和用途构造反例搜索，不能从“已经列出的检查都通过”推出。

## 一、限定能证明的命题

**Construction Provenance（构造来源）** 沿着实际计算记录依据。**Backward Slicing（反向切片）** 从消费者的具体判断倒查依赖。**Counterexample-Guided Abstraction Refinement（反例引导的抽象细化）** 用同一抽象下的异答实例迫使系统发现缺失区别。

给定当次可比较的有限原始实例、允许的重绑、已知可读范围和一个用途。例如目标是恢复末色，则两行“同答”指末色相同。若目标是保持路径，则须窗口有序相同或满足已声明的时间映射。若目标是选安全命令，判断全组是否有共同合格命令。用途先于候选冻结，包括要求相等的量、允许变化的量、禁写、时限和后继强度。

| 可以核实的声明 | 充分判据 | 不能越过的边界 |
|---|---|---|
| 构造过程完整 | 从原件重新确定全部适用输入发生项。每项有输出去向、有效排除理由或可核验的遗忘证明。反查每项输出有来源 | 仅对已定义规则、范围、时点与版本成立 |
| 关系外延完整 | 对可独立枚举的谓词，原件真值与实际交付双向一致，否定需要封闭域，重要的重数和顺序不能被集合化 | 未给出读法或读不全的关系仍未知 |
| 表示对用途充分 | 任何两条被合并的已知行在该用途下不可区分，或全组存在同一可选行动。所有必要未知另列 | 有限样本上的可分性不等于规律已被辨识 |
| 读法在解内必要 | 去掉这个读法，其余不变，存在由成功转为失败的原始行对或联合阻碍 | 别的极小解仍可能替代它 |
| 在给定语言中不可替代 | 给定有限语言搜索已闭合，禁止该读法及所指等价定义后没有充分解，保留不可行见证 | 不能称自然界唯一原因。不断增长的语言不能宣称穷尽 |
| 面向真实未来有效 | 独立前缀上先冻结，再观察，必要时有可比干预，后续真的被消费 | 与结构证明分开结算 |

等价的原始证据也可能来自两个未来行为不同的机制。若所有已获得的公开观测完全相同，任何只读取这些观测的算法都无法断定哪个机制为真。可做的事是证明当前范围、记录哪些竞争解释仍不可分、寻找下一次可区分的合法动作。公开可见域封闭、候选程序枚举封闭和环境后继封闭要分别记录。

```mermaid
flowchart TD
    Original["公开原件与有序窗口"] --> Build["记录实际构造、筛选和遗忘"]
    Original --> Reference["独立重建候选域与原始关系"]
    Consumer["冻结用途和后续读取"] --> Demand["逆推必要条件与量词"]
    Build --> Reconcile["逐发生项核对去向"]
    Reference --> Reconcile
    Demand --> Reconcile
    Reconcile -->|缺口或同读异答| Trace["定位首次失配的构造"]
    Trace --> Generate["沿原件与程序生成新读法"]
    Generate --> Refine["原生细化、求极小解、逐行回代"]
    Refine --> Reconcile
    Reconcile -->|仅在已证域通过| Gate["核经验证据与有效版本"]
    Gate -->|已具资格| Use["实际预测或控制"]
    Gate -->|缺读或多解| Experiment["最小辨识实验"]
    Use --> Receipt["同一公开动作只结算一次"]
    Experiment --> Receipt
    Receipt -->|反例| Trace
    Receipt -->|独立确认后另次再用| Consumer
    style Original fill:#dbeafe,stroke:#2563eb
    style Reference fill:#e0f2fe,stroke:#0369a1
    style Demand fill:#ede9fe,stroke:#7c3aed
    style Trace fill:#fee2e2,stroke:#dc2626
    style Refine fill:#bfdbfe,stroke:#1d4ed8
    style Gate fill:#dcfce7,stroke:#15803d
    style Experiment fill:#fef3c7,stroke:#ca8a04
```

## 二、沿构造自动产生需要验证的关系

### 从运算语义生成义务

先给有限的**计算原语**定义规则。每一条规则接收该次运行绑定的输入范围、输出用途和运算描述，产出待证明的条件、可重放办法和前置域。具体关系由真实程序的复合产生，不按游戏、颜色、形状或关卡列清单。没有可靠规则的外部计算必须保留输入并标为不透明，先用原件复算和反例确定可证的局部范围。

利用 [RelationQueries.jl 第 3005–3032 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/RelationQueries.jl#L3005-L3032) 的操作描述、[OpenRelationPrograms.jl 第 286–346 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/OpenRelationPrograms.jl#L286-L346) 的有序程序和 [RelationDemand.jl 第 757–822 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/RelationDemand.jl#L757-L822) 的读域与完成证据。普通 Julia 分支不会自动变成这套描述。先在 [LocalEffects.jl 第 96–134 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/LocalEffects.jl#L96-L134) 这类真正改变解释的函数边界把比较、枚举、选择、排除和投影记为同一套原语。对尚未迁入的路径统计缺口，禁止静默假设完整。

| 运算实际做了什么 | 由输出用途反推什么 | 独立核法与必要时的失配见证 |
|---|---|---|
| 取值、相对坐标、换参照 | 取值前置域、端点属于谁、坐标变换、预期相位 | 原件重读和往返对应。越界、缺读、背景色零各自保留 |
| 过滤、分支、短路 | 被选分支的守卫和输入。要声称唯一、全称或最优时追加未选域 | 从未过滤父域重新枚举。每个被排除者须有可重演条件或覆盖它的边界证明。短路真只证存在 |
| 连通、聚类、分裂、合并 | 覆盖、互斥或允许重叠、连接依据、边界割、前后对应 | 独立原格枚举，逐块查连通树和无遗漏可接边。任一未分配成员、遗漏桥或误接点都能反驳 |
| 投影、去重、取代表 | 每个输出的完整逆像，哪些输入区别被合并，消费者是否仍需身份、次序或次数 | 原行分组后找同投影异答。没有身份要求时允许多对一，仍保留可恢复引用 |
| 连接、共享变量、角色组合 | 共同端口、同一成员、端点次序、相位、相异条件和所有可行联合行 | 沿完整键求拉回，再逐因子回代。分别可满足但无共同绑定给出最小联合阻碍 |
| 聚合、计数、否定、唯一 | 分组域、重复定义、贡献来源、零组、未枚举范围、竞争项 | 从父域重数，补无贡献组。删除最后支持和追加新竞争者各验一次。正见证无法证明唯一 |
| 时序、程序复合及覆盖写 | 读前写后次序、中间接缝、资源归属、被覆盖原写入与保护义务 | 同原件逐窗回放。合法替换要重验替换后仍应履行的义务。恢复不等于全程保持 |
| 商、提升、抽象间映射 | 每条商纤维上的用途值、允许动作、后继和反向恢复要求 | 比较先执行再抽象与先抽象再执行。对迁移另查新域，不要求所有抽象可逆 |
| 排序、决策、方法生成及缓存 | 实际改变判断的依据、排除对手的证据、生成父项、依赖版本和受影响范围 | 从候选输入重跑并逐项遮蔽。只改执行顺序或缓存方式时语义及来源应相同。真实控制改善另验 |

例如选择判断里的“只有一个”把输入域从一个被选角色自动扩大为**所有符合该筛选前提的候选**。计数中的“至少有一处可见邻格”先需要一个见证，删除它时才沿备选路径补读。若结论改为“找到了所有可见邻格”，立即改为全域要求。同一个函数会产生不同的验证工作。

### 双向求闭包

```text
接收一次构造时
    用原始事件、程序版本、调用位置、端口次序为每次发生建立可重放定位
    对每个输出登记实际输入、控制分支、被筛选范围和合并前逆像
    原件未完全可读时登记缺口和唤醒条件，不能据此生成否定

某个用途将要读取结果时
    在读取候选自己的完整声明之前，冻结外部目标、允许变换与所需结论
    从消费者程序的参数、守卫、保护项和后继要求初始化工作队列
    反向解释每次构造的原语，把输出要求改写为可核验的父要求
    追加实际读到但未解释的依赖，标记为待判断是否可删
    对丢弃、取代表、短路或空扫描，回到未过滤祖先恢复所有相关输入
    对每个独立输入问去向，对每个交付结果问来源
    新暴露的父要求、缺失关系或额外实读再入队，直到不再增加
    将证据根、证明、缺口、首个反例和受影响用途一起交回原消费者
```

以“程序版本、调用发生、用途、范围、量词、相位、绑定”去重。范围扩大或从存在升级到唯一时重新入队。递归依赖按有限事实的最小不动点推进，纯循环不能给自己提供证据。对尚无界的程序生长只承诺本次已枚举范围，保留续算位置。**提前停止只能停止继续探索，不能让缺失的必要证明自动成立。**

实际用过的条件构成待核集合。要判定某一条件对该结论是否必要，固定其他可比前提，删除这项读取并从上一个完整阶段重新运行。若有合法的两条父行在遗忘后被合并而结论不同，即得必要性反例。若仅执行路径改变而所有用途值、许可及必要来源均能恢复，允许缩小保留内容。若没有足够可比实例，只能记录程序依赖或待验证假设。

## 三、独立发现双方都没声明的漏项

先建立三条相互独立的检查。**生产构造**输出它实际交付的成员和关系。**参考枚举**从原件、坐标范围和原语定义重新产生可能实例，不调用被审查的枚举器，不消费它的过滤结果或缓存。**用途核对**从最下游可观察的结果倒查上两条没有想过的区别。参考枚举仍可能与生产共享错误语义，须再用真实残差和破坏试验检验。

1. **找遗漏的实例。** 对给定关系，从原件确定可判域，按方向和参数位置重算每一项真假。应有而未交付的是缺项。交付却与可判原件不符的是错项。超出原件可判域的是未定。多个相同事实的不同证据与多条语义上不同的平行边要分开。
2. **找遗漏的关系种类。** 在同一用途、前置可比域、同一当前表示内找异答，或找两种局部都合法但对外部读者给出不同结果的绑定。回到最早合并这两行的原语，检查丢列、筛选余域、边界外邻、共同身份、先后窗及路径。不能从输出本身取得的区别向上游取。
3. **找遗漏的检查方法。** 在冻结的合法数学输入上改变一处关系，同时重建被测输出、全部派生声明和摘要。旧验证通过而独立用途失败，说明当前验证器有漏洞。来源保持不变的传输损坏、满足输入约束的结构变换、历史中的真实反例分别入账。人工变异不充当游戏回执。

按构造图从原件往下定位。对每个原语先独立核输入域，再核实际读取和输出。第一处“父项可恢复、此处应恢复但不可恢复”的节点承担修订。如果父域已经不全则继续追父项。如果单边恢复都正确而连接后出错，应记录共同接缝和多项联合原因。多条平行路径可以同时有最早错误，保留按依赖先后不可再提前的一组节点。只有完整重建全部相关上游且用途仍不可决定时，才触发新关系搜索。

### 动作前读法怎样产生

- 从反例两端指向的原件地址、原程序端口和被遗忘列构造起始项。按类型依次尝试已有读法、原语的参数重绑、沿一条父边或邻接边复合、共享端点的联接、集合或次数、时间先后与共同变换。对跨帧身份不明者保留所有吻合映射，禁止把某一次枚举顺序当身份。
- 例如从“成员属于区域”取逆像得到区域的成员，经有向邻格再取归属得到区域间定向接触。保留端点后还能求恰有一个邻接目标。再沿先前公开回执取接触出现顺序。若原语只能返回颜色，先比较相对位置，再把多个位置相同的作用归并为共同谓词。
- 同时保留两个来源。静态程序可达的条件用于发现此次未走分支。动态原件定位用于恢复这次实际发生的关系。若二者都没有解释残差，允许从完整前帧、合法菜单、已发生动作和有序历史重新起步。按构造长度逐层交替推进不同类型，空层不能终止其他语言。不得把事件号、样本顺序、答案、评分、调试字段或未来画面作为可执行预测特征。
- 对同一证据产生相同划分的读法，共享数学分区，保留每个定义和重绑条件。新行到来先重算所有仍有效别名，再拆分。观测等价本身不允许剪掉具有不同输入类型、可组合能力或未来取值的程序。
- 候选必需当前前缀可执行。事后获得的变化、可见性和实际后继只可作标签、构造证据及反驳。跨时读取要带原件截止点。若所有可读的原始证据都一致仍异答，返回多后继或未知，禁止无止境增加坐标。

### 路由的实际计算

先处理实际使用前的硬冲突、撤证及必要缺读。剩余候选中，对每一当前块统计异答无序对数。已知块的人数取二组合，减去该块内各答案人数取二组合之和。对新读法按值细分重算这个数，前后之差就是分开的冲突对数，复用 [PartitionSearch.jl 第 95–114 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/PartitionSearch.jl#L95-L114)。只在两边都能读取的同行域比较，缺读数和仍未分开的原始行另报。对多值允许集合，改数被消除的完整联合阻碍，不用两两冲突近似。

同一层内先比较能解决的当前必需阻碍数，再比较已分开冲突数、所需新增原始读取数、构造长度，最后用规范化程序次序保证可复算。冲突计数只排序。对暂未分开任何冲突、但能作为后续复合中间项的程序保留续算能力。已出现当前用途充分解便可复用。未穷尽候选时标为已找到充分解，禁止宣布全局最小。

有多个已支持假设时，对一个合法实验，枚举同一可比前缀下各假设允许的可观察结果。仅把两组预测集合都非空、已封闭且互不相交的假设对计入保证能分离的数量。按能解决的强许可阻碍、分离对数、改变的前置因素数从少到多、动作长度从短到长排序。分离数为零时可以安排补读，不能称作能保证辨识的干预。无合法控制时机则保留待办。

## 四、原生范畴如何构造见证

**Groups, Algorithms, Programming（群、算法与编程，GAP）** 负责搜索、调度与记录反例。**Categories, Algorithms, Programming（范畴、算法与编程，CAP）** 在 **FinSetsForCAP（有限集范畴程序包）** 中负责具体映射、拉回、等化、商与分解。下面使用[有限集手册](https://homalg-project.github.io/FinSetsForCAP/doc/chap1_mj.html)及[通用范畴手册](https://docs.gap-system.org/pkg/cap/doc/manual.pdf)的运算，具体编号遵从 [FiniteActions.gi 第 542–573 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/FiniteActions.gi#L542-L573) 所核的 `FinSet1`，不能混用从零起的有限集例子。像素坐标仍从零起，颜色零是有效值。原件到局部正整数编号保留反向字典。普通列表搜索、原生范畴构造、宿主回验分别计量。

### 关系是否交齐

将每次关系发生单独编号。一条发生包含谓词定义、相位、按位置排序的参数及确定的来源发生号。相同事实的多个可替代证明另存于依赖图。对不要求重数的集合语义，先取语义元组的像，再保留其证明逆像。要求重数时保留出现次数，禁止靠重复某一条边填补另一条。

```text
从源端规则与独立用途列出所需发生项，从编译结果提取交付发生项
沿同一成员绑定把两边参数送到共同坐标系
将谓词、相位、参数序号、端点、必要重数编码为共同标签
用两张到共同标签的映射做拉回，得到可配对的发生项
各取一支投影的像，比较应有域和交付域中的未覆盖位置
若只需包含，要求每个应有项能恢复。若声明外延相等，再查反向
若要求一一对应，验证两侧无重用、同一匹配和逆映射
把首次失败解码为原件、构造步、谓词、实参和遗漏方向
```

具体用 `ProjectionInFactorOfFiberProduct` 取两支投影，`ImageEmbedding` 取覆盖像，`EmbeddingOfEqualizer` 比较同一来源的两条计算路径。不能用拉回的总行数判断覆盖，重复键会产生多对多乘积。可先按键比较重数，再按共同来源或同键内秩使出现唯一。若存在多种成员映射，须在保持共同变量的全部约束中求联合赋值，不能为每条边各选一张成员表。一次失败的任选映射不证明不存在别的映射。

对有向多重图分别构造顶点映射和边发生映射。对每个端点核对“先取源端再映射成员”和“先映射边再取源端”，目标端、标签、相位同验。要求同构才对两映射用 `IsIsomorphism` 并回代正反两向。多元谓词用一个关系发生和每个参数槽的端点映射表示，避免两两投影消掉三元约束。原有 [FiniteActions.gi 第 744–784 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/FiniteActions.gi#L744-L784) 继续做端口推出，另把谓词和参数发生纳入检查。对仅要求投影充分的用途不强求同构。

**规模控制。** 先按来源、用途、谓词和相位分组。重复键先归并计数，必要身份另验。对大块不显式生成所有成对可能性。每次仅在受影响的旧块及其新旧外邻域补算，包含新进入、离开、跨边界和原先未改变的成员。改变桥接点时沿旧、新连通分量都扩展。无法证明局部闭合时回到完整父域重建。

### 同一表示能否决定用途

**Kernel Pair（核对关系）** 通过将表示映射与自身拉回，列出所有同表示的原始行对。分别沿两个投影读取所需答案，取等化子，未落入等化子的原始对就是反例。对已知、确定、全函数答案，这等价于“表示的核对关系包含于答案的核对关系”。

证明很短。若答案可以从表示恢复，相同表示经同一恢复函数必同答。反过来，若每个纤维同答，则给表示实像的每个值指定任一代表的答案，结果与代表选择无关。这个函数只在实像上确定。没有任何代表的新组合不能套用这个结论。

实际走 [FiniteActions.gi 第 335–377 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/FiniteActions.gi#L335-L377) 的排序和相邻等化检查，避免构造平方规模的核对关系。再用 [FiniteActions.gi 第 395–455 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/FiniteActions.gi#L395-L455) 中的 `CoastrictionToImage`、`IsColiftable`、`Colift` 及 `PreCompose` 生成稳定部分的映射并逐行回代。要求全域时，全部应有行均在已证域、无冲突且无必要未知才通过。不因局部箭头存在而放行整块。[FiniteActions.gi 第 460–477 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/FiniteActions.gi#L460-L477) 的 `ACFactor` 把后继及已知掩码置为常量，所以仅在答案包含全部所问内容且确已全知时使用。其余走带真实后继和掩码的 `finite` 请求。

- **允许多个后继。** 要恢复整个行为时，对各合法命令比较相位、完成状态、失败及后继类集合，要求双向匹配。对概率用途还要比较各类质量和读域。沿 [ControlRelations.jl 第 99–144 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ControlRelations.jl#L99-L144) 的前驱队列反复细化，直到不再分裂。未访问的命令不能记作保持。
- **只求共同安全动作。** 同块所有行的可行命令需有共同交集。三行分别允许“左或右”“右或停”“左或停”，两两都有交集，三者没有。用 [Discovery.gi 第 918–1017 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/Discovery.gi#L918-L1017) 和 [JointRefinements.jl 第 140–223 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/JointRefinements.jl#L140-L223) 还原联合阻碍。每个候选命令先检查绑定、合法性、非空后继、覆盖及全部允许后继的禁写与保持。只存在一个成功后继不能授予保证。
- **邻接细化。** [Discovery.gi 第 448–515 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/Discovery.gi#L448-L515) 按有向标签、重数和邻类切分。当前程序轮内会更新标签，保存实际分裂前的类快照或可重放的更新次序，不要假设所有块同步读取上一轮。原因 4 的见证必须能重算两组不同的邻类多重集。相同稳定类不等于同构，一个六点有向环与两个三点有向环的度和邻类都可相同。

### 从反例求必要区别

```text
固定原始行顺序、用途答案、已知掩码、合法前缀和允许的候选语言
把当前已有读法应用到原始行，按观察分区共享计算并保留所有别名
循环
    对每个候选键用原生有限作用或联合搜索核对全域
    若有同键异答，从反例行提取能分开它们的前置读法集合
    若出现联合无解，保留无公共选择的极小行组并重算可分支的列
    若所需值未读，保存缺读请求，不能制造一个新的区别值
    若所有可读列都分不开，回到第一次遗忘处生成新列并重新构造分区
    否则求覆盖全部已知阻碍的包含极小读法组合
    任何候选未通过全域复算，都把新阻碍加入并继续
    对每个通过的组合逐列删减。删后仍通过则继续缩小
    保存每次删除的原始异答对或联合阻碍，登记其他充分解
    达到本用途要求就停止扩展，未搜索的语言显式保留边界
```

固定列的确定问题可直接复用 [Discovery.gi 第 74–171 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/Discovery.gi#L74-L171) 的 `ACMinima` 与 [PartitionSearch.jl 第 20–82 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/PartitionSearch.jl#L20-L82)。一个异答对至少须被某列分开，因此任一充分解必须击中该对的区别集合。反过来，若所有同域异答对都被分开，已知答案在每个纤维中一致。无需一开始枚举所有行对，每次补一条未覆盖反例，在有限列集上剔除至少一个错误候选。候选空间不再变化时可终止。对开放生成过程不保证终止，在同一程序、同一原件、同一用途上没有新增可判信息时等待新证据。

**增量边界。** [Discovery.gi 第 365–391 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/Discovery.gi#L365-L391) 仅支持列序和旧前缀不变时追加一行。改变列、删除行、改变定义、重绑、调整用途答案或修订掩码都要重新核定受影响问题。可复用未变列的读数，重新搜索时从空键开始。例子为原来只靠“方向与颜色”联用才能分开，新增的“接触对象类别”单独可分，沿旧极小解只增列永远找不到这个替代。按 [NumericRelevance.jl 第 236–281 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/NumericRelevance.jl#L236-L281) 节省读列不等于可以沿用旧最小解。

## 五、让验证方法本身也能生长

**Program Synthesis（程序合成）** 在此产生受限、可复算的验证程序。新读法回答“看什么”，新验证器还要回答“在哪个输入域、用什么量词与同一见证判定、何时撤回”。仅增加一个预测特征，不计验证能力新增。

1. 在失败路径上对齐父域、原操作、被遗漏发生、消费结果和旧验证结论。从最相似反例开始做 **Anti-Unification（反统一）**，保留共同端点和量词，只把实际变化且类型匹配的常量改成参数。重复出现的同一参数必须同绑。单条反例先保留具体检查，不凭一条推广全架构。
2. 从已有原语生成可组合项。域由原件枚举、沿角色取逆像、联接或限制得到。读法由有类型的前置读取和关系复合得到。命题由存在、唯一、包含、相等、保持、恢复或所有后继等量词组合得到。反例是失败子对象的原始行、差集或最小阻碍。撤证范围由该程序真实依赖和用于否定的枚举范围自动推导。
3. 候选必须在旧验证已通过而参考失败的实例上产生正确拒绝或有依据的未定，同时保留可判正例、合法改名和不相关变换。缺证不能作为确定反例，始终拒绝的程序淘汰。对每个检查子句进行删项，若仍能排除全部当前反例且恢复同一结论，删去冗余，保留不可删反例。
4. 先在不同来源的保留样本与未参与合成的变异族上检验，再在另一构建路径上实例化。例子是从选择时的唯一目标与重绑时的唯一目的地提取“上游选一，下游依赖唯一”的共同规则。自动产生全域枚举、合格集合、唯一见证及新增竞争者撤证。计数的“至少一个可见邻格”应保持存在语义，不能被一并升级成唯一。
5. 在 [TypedRelationConstruction.jl 第 263–323 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/TypedRelationConstruction.jl#L263-L323) 扩展类型检查及生成谱系，沿 [ReadGenerationLearning.jl 第 144–226 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ReadGenerationLearning.jl#L144-L226) 分开训练和独立审查。记录原始定义到展开后程序的对应，保证新验证器自身也有构建见证。禁止它自行修改原件、量词、确认分组、评分或强许可规则。固定的原件重读与基本范畴等式负责终止自证循环。
6. 新版先重放旧反例和受影响正例，再得到独立确认，最后在另一真实机会被读、改变了可核的判断并有到期回执才算闭环。旧定义被撤时，沿 [TypedRelationConstruction.jl 第 314–343 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/TypedRelationConstruction.jl#L314-L343) 保留仍有完整独立证明的程序。无替代路径者撤掉相关许可，未受影响的用途继续使用。

```mermaid
flowchart TD
    Failure["旧检查通过，独立用途失败"] --> Slice["抽取第一次失配的父域与操作"]
    Slice --> Generalize["对齐同类反例，保留共同参数"]
    Generalize --> Compile["生成带量词与反例输出的核验程序"]
    Compile --> Replay["旧反例、正例与留出变异"]
    Replay -->|误拒或漏检| Slice
    Replay -->|通过| Observe["另一构造路径独立确认"]
    Observe --> Apply["新前缀实际读取与兑现"]
    Apply -->|发现新反例| Failure
    Apply -->|父证据撤回| Withdraw["按用途重验或撤证"]
    Withdraw --> Slice
    style Failure fill:#fecaca,stroke:#dc2626
    style Generalize fill:#ede9fe,stroke:#7c3aed
    style Compile fill:#bfdbfe,stroke:#2563eb
    style Apply fill:#bbf7d0,stroke:#15803d
    style Withdraw fill:#fde68a,stroke:#d97706
```

对于已经被证明的数学关系，新的现实反例首先推翻外推或适用条件。若同一固定输入的独立数学复算都不一致，则隔离编码、算法或缓存错误，直接修复实现，不能用更多训练掩盖。

## 六、交给本地直接运行的原生最小核对

下列 GAP 程序在实现分支根目录、按 [v22_public25.toml 第 13–16 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/config/v22_public25.toml#L13-L16) 配置的原生安装上运行。包定位沿用 [testall.g 第 1–7 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/tst/testall.g#L1-L7) 的加载方式。**本次仅核对了源码接口，当前执行机没有所需 GAP 与 Julia，以下原生断言待本地执行。** 第 13 篇内的公开历史 Python 复算已实际运行。两者验收分开。

前四行输入取自第 13 篇第 4、9、19、21 步，颜色按各列首次出现重新从 1 编号。左二与右二构成候选两列。先用三行证明旧解释能回代，再用第四行要求左二出现冲突，右二通过。对关系检查，独立要求两次发生，派生端只交一次，验证拉回覆盖缺一个。最后对比无边与有向路径的分区。

```bash
gap -q -b -r --quitonbreak <<'GAP'
SetPackagePath("ActionCognition", Filename(DirectoryCurrent(),"gap/ActionCognition/"));
if LoadPackage("ActionCognition",false)<>true then Error("ActionCognition unavailable"); fi;
ACRequireFiniteOperations(CanCompute);
CheckRelationDiscovery := function()
    local leftRead, rightRead, answers, prior, after, fit, required, given,
          labels, projections, coverage, plain, linked, relationRows, relationPaths,
          firstLeg, secondLeg, originalAnswer, common;
    leftRead := [1,1,2,2];
    rightRead := [1,1,2,1];
    answers := [1,1,2,1];
    prior := ACFiniteAction(leftRead{[1..3]},answers{[1..3]},[1,1,1],[1,1,1]);
    if prior{[1..4]} <> [1,3,0,0] then Error("old finite domain"); fi;
    after := ACFiniteAction(leftRead,answers,[1,1,1,1],[1,1,1,1]);
    if after{[1..4]} <> [2,2,2,0] then Error("missed counterexample"); fi;
    fit := ACMinima([leftRead,rightRead],answers,[[]]);
    if fit.seeds <> [[2]] then Error("retained an insufficient key"); fi;
    if ACFiniteAction(rightRead,answers,[1,1,1,1],[1,1,1,1]){[1..4]} <> [1,4,0,0]
        then Error("lost right reading"); fi;
    if ACFiniteAction(rightRead,answers,[1,1,1,1],[1,1,1,0]){[1..4]} <> [2,3,0,1]
        then Error("unseen row treated as proven"); fi;

    relationRows := FinSet1(4);
    labels := FinSet1(2);
    firstLeg := MapOfFinSets(relationRows,leftRead,labels);
    secondLeg := MapOfFinSets(relationRows,rightRead,labels);
    originalAnswer := MapOfFinSets(relationRows,answers,labels);
    for relationPaths in [[firstLeg,firstLeg],[secondLeg,secondLeg]] do
        projections := List([1,2],index->ProjectionInFactorOfFiberProduct(relationPaths,index));
        common := EmbeddingOfEqualizer(List(projections,leg->PreCompose(leg,originalAnswer)));
        if IsIsomorphism(common) <> (relationPaths[1]=secondLeg)
            then Error("kernel pair disagrees with finite action"); fi;
    od;
    required := MapOfFinSets(FinSet1(2),[1,2],labels);
    given := MapOfFinSets(FinSet1(1),[1],labels);
    coverage := ImageEmbedding(ProjectionInFactorOfFiberProduct([required,given],1));
    if AsList(coverage)<>[1] or IsIsomorphism(coverage)
        then Error("joint omission passed"); fi;
    plain := ACIncidence([1,1,1],[1],[1],1,[],[]);
    linked := ACIncidence([1,1,1],[1],[1],1,[],[[1,2,1],[2,3,1]]);
    if plain[1]<>1 or linked[1]<>3 then Error("relation did not refine"); fi;
    Print("relation discovery checks completed\n");
end;
CheckRelationDiscovery();
QUIT_GAP(0);
GAP
```

`ACFiniteAction` 的前四项依次为总体状态、稳定已知行数、冲突行数、未知行数。总体状态 1 表示全域稳定，2 表示仅有稳定子域，3 表示有已知行但无稳定行，0 表示没有已知行。`fit.seeds` 是按列号给出的极小读法组合，本例只保留第二列。`plain` 与 `linked` 的第一项都是行类数。此段直接核有限构造，不包含在线调度、撤证和真实再用。全链路仍按第 14 篇验收。
