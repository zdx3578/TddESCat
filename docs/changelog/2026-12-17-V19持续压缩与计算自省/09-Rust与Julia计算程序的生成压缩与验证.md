# Rust 与 Julia 计算程序的生成、压缩与验证

2026-12-17 台北 · 对照 [V19 实现 3dc1976](https://github.com/zdx3578/TddESCat/tree/3dc1976617525c0093a8e93d53a76f262958eb70) · 链接均指向所查源码或上游接口文档

## 一、先区分四个不同的复用机会

**已装的算法可以直接评估。** 现有 Catlab 能删去没有输出用途的纯工作、合并满足其同余条件的盒子、解释并编译部分计算图。已有 AlgebraicRewriting 能计算部分修订依赖。已有 egg 与程序证明重演代码能检查具体替换。首先核对这些能力需要的适配，避免重新写优化器。

**生成之前就能省的工作不能等到图构造之后。** 静态计划先确定读者、前提和必要输出，仅为可达的必要纯工作生成图。动态条件放在生成入口。若条件已经违反，在还没有创建候选行、存储所有参数和分配结果数组时就结束该分支。若条件未知而以后可能有用，保存能恢复它的最小引用。图优化只负责处理进入图后的残余冗余。

**同一个程序可以有多种解释。** 原定义仍属于已有方法库。静态解释器产生依赖和预计构造的结构上界，运行解释器产生实际值与调用记录，独立核验器重建预期。静态声明与运行轨迹相差大时先解释分支、共享和缓存差异。将这些差异作为新的改进问题。

**同一职责只选一条生产实现。** 同时比较多个软件的目的在于找到已实现的那一段。独立对照只读冻结输入。对照通过后生产调用切换到选定实现，未通过的候选没有普通执行资格。不能为了观察而长期同时建 Julia 图、Rust 图与第二套全量事件表。

## 二、Karpal 0.9.1 哪些实现真正有用

[Karpal Cargo.toml 1–12](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/Cargo.toml#L1-L12) 是 Rust 2024 版工作区，Apache 2.0 许可。以下按源码行为分析，不能从接口名推断自动优化效果。

### Selective Applicative Functor（选择性应用函子）

[Karpal selective.rs 7–31](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-core/src/selective.rs#L7-L31) 的 `OptionF.select` 有一个容易写反的细节。外层无值时无结果。内部为 `Ok` 才尝试调用函数，内部为 `Err` 时返回已有结果。这里的 `Err` 是已完成分支的载体，不代表一次业务失败。注释中的左右选择和具体类型容易混淆，验收以实际匹配分支为准。

| 计算时机 | 具体操作 | 自省如何发现未节省 |
|---|---|---|
| 创建候选前 | 用最低成本的已证必要条件区分已知答案、需展开、证据未决。昂贵枚举放入闭包体，由调用触发 | 已走直接返回路径，生成计数或分配仍增长，说明代价发生得太早 |
| 必须展开 | 只捕获紧凑且有效的输入引用，展开当前必要角色和条件 | 占用持续增长但未调用，查闭包是否捕获了整份历史或预先构造了参数 |
| 条件未决 | 保存缺少的读数与唤醒键，区分未知、不可用与已反驳 | 条件变为可读后未恢复旧零值或没有重新求证，说明延后丢了责任 |

对应 [NumericRelevance.jl 38–56](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/NumericRelevance.jl#L38-L56) 的首个区别、[Measurement.jl 352–403](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/Measurement.jl#L352-L403) 的旧事件更新与 [MechanismPrediction.jl 514–542](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/MechanismPrediction.jl#L514-L542) 的共享判断。Julia 主路径可以直接使用其已有的延迟分支和生产者调用。若昂贵构造已经在 Rust 内部才考虑引入这个小组件，为一个条件跨一次进程通常不值得。

**直接反例。** [Karpal apply.rs 51–64](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-core/src/apply.rs#L51-L64) 的 `VecF.ap` 先为函数数乘以参数数的结果分配容量，再双循环克隆并应用。只要问题的本意是带键匹配或只允许合法绑定，就应优先用 [GalleyAdapter.jl 16–97](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/GalleyAdapter.jl#L16-L97) 的已有连接和增量索引。应用函子的组合律本身不会避免候选爆炸。

### Free Applicative Functor（自由应用函子）与 Free Monad（自由单子）

[Karpal free_ap.rs 82–94](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-free/src/free_ap.rs#L82-L94)、[Karpal free_ap.rs 140–217](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-free/src/free_ap.rs#L140-L217) 中，`count_effects` 能数出提升进结构的原子效应次数。它不告诉我们每次读取具体对象、重复程度或实际耗时。`retract` 会先归约两侧再调用底层应用。当前公开接口不足以直接把已构造程序任意遍历成完整依赖图。因此从**现有 V19 构造调用**同时产生可检查的静态操作描述与可执行入口，保存定义、参数、依赖和读者，避免序列化 Rust 闭包。已有持久化程序存在时，不再复制一个同构的自由结构。

[Karpal free.rs 61–92](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-free/src/free.rs#L61-L92) 的 `chain` 与 `fold_map` 可表达读数决定后继的程序。在研究一种新方法时，可用同一操作语义分别解释为只读观察、候选生成、独立验证。递归解释会先映射子结构，不能据此推导自动短路。真正的派发操作不注册在研究解释器。实际输入决定新的动态分支时，记录分支选择的证据和对应版本，不能提前生成所有候选后再筛选。

### Recursion Schemes（递归模式）

[Karpal schemes.rs 56–81](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-recursion/src/schemes.rs#L56-L81) 的 `hylo` 将展开与折叠融合，省掉完整中间递归树。适合从一个未结读者逆向伸展依赖，同时汇总最早缺口。建议把依赖生成、计数和判定分别接到现有来源遍历，避免对历史再构造一棵全量树。

- 展开时先去掉过期、不在本用途、没有必要后继的边。折叠时保留所有共同前提和仍有效的替代证明。若问题是“有没有一条完整路径”，第一条满足即可返回。若问题是“恢复与撤回需要哪些支持”，就必须保留余下路径。
- 该实现仍递归。共享子图若按树展开会重新引入指数重复。先按带作用域的节点与版本共用已完成结果，遇到回边先确认是否是同一计算。单调有限闭包按变更队列求稳定，普通循环依赖未获证明就返回未决。
- [Karpal schemes.rs 141–168](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-recursion/src/schemes.rs#L141-L168) 的 `histo` 保留带历史的注释，适合局部解释为什么选择该分支。如需深层无栈递归，可评估 [recursion 0.5.4 的 try_expand_and_collapse](https://docs.rs/recursion/0.5.4/recursion/fn.try_expand_and_collapse.html)，它也不代替共享和循环处理。对 V19 已有的迭代队列先复用。

### Diagram Normalization（图式规范化）及验证

[Karpal diagram.rs 8–30](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-diagram/src/diagram.rs#L8-L30)、[Karpal diagram.rs 95–162](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-diagram/src/diagram.rs#L95-L162) 定义顺序、并行、规范化及轨迹。顺序组合先断言端口数，不能验证业务类型。规范化规则包括展平顺序和并行、消去两类恒等、抵消相邻交换与拉直杯帽。`normalize_with_trace` 的结果包含规范图和规则枚举。`equivalent_to` 比较规范结果，不证明所有语义等价，也没有给出每一步替换的原位置和完整输入证明。

**接入边界。** 仅在合法类型、明确支持对应律的纯片段采用。没有对偶与相应恒等式证明，不允许杯帽化简。发生替换时要保留原定义、规则版本、局部位置、替换映射及前后对应。先利用 [proof.rs 216–256](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/rust/bridge/src/proof.rs#L216-L256) 的按规则、位置与目标重演机制。Karpal 轨迹无法直接满足该机制时只当候选提名，不签发可替换证明。

[Karpal smt.rs 38–63](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-verify/src/smt.rs#L38-L63) 与 [Karpal runner.rs 63–85](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-verify/src/runner.rs#L63-L85) 可把义务转交外部验证命令。使用 Satisfiability Modulo Theories（模理论可满足性）验证时，先检查前提本身可满足，再检查前提与否定结论是否不可满足，避免矛盾前提使任意结论成立。求解器返回未知、没完成或理论不支持均保留未决。[Karpal trust.rs 114–145](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-verify/src/trust.rs#L114-L145) 含外部假定入口和局部摘要。这些都不能替代 V19 原始证据与真实采用。已有求解桥能表达问题时不用另起验证基础设施。

## 三、哪一套图软件负责哪一段

### V19 已锁定的 Catlab 优先处理纯计算

[Catlab.jl Algorithms.jl 28–115](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/wiring_diagrams/Algorithms.jl#L28-L115) 的 `normalize_cartesian!` 先删后并。`normalize_delete!` 逆拓扑检查所有输出都不再被需要的中间节点。`normalize_copy!` 从已满足输入条件的盒子开始，用并查集标记同余节点并重接输出。相同盒子且输入一致的纯工作才有机会归并。实现含初始盒子两两尝试和后继比较，每个输入端口有至多一条入线的断言。**先切片，再在片段内规范化。** 不把每个原始事件都变成盒子。

实施时按以下顺序处理。

1. 从当前请求倒查所有必保输出。除普通读者外，包含独立验证、未决唤醒、原始位置、反例和撤回所需的见证。否则对图而言没有读者的证据会被正确地删掉，对系统而言却损失了必要功能。
2. 用已有类型化算子定义形成盒子。相同显示名称不能作为等价判据。类型、定义版本、算子参数、未知处理和读者语义要进入等同性判断。若盒子不能承载必要差异，就在外层先分区。重排、随机性、可能抛出可观测异常的工作和可变写入留在边界外。
3. 在局部派生副本上规范化，保留原逻辑读者到新计算主体的回填映射。原件与原方法定义不可变。若静态图已足以解释，无需进一步编译。
4. [Catlab.jl Expressions.jl 69–115](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/wiring_diagrams/Expressions.jl#L69-L115) 的 `to_hom_expr` 将适用的接线图转换成复合表达式。[Catlab.jl GenerateJuliaPrograms.jl 39–129](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/programs/GenerateJuliaPrograms.jl#L39-L129) 具备 `compile_expr` 和 `compile`，[Catlab.jl GenerateJuliaPrograms.jl 213–244](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/programs/GenerateJuliaPrograms.jl#L213-L244) 有 `evaluate`。先用允许的具名纯函数解释核对，再对稳定高频片段比较预热、编译和普通运行。复制可能复用同一引用，解释器的交换分支只显式交换两个值，不能直接假设复合端口交换和可变对象也等价。
5. 比较构造前排除数、规范化前后盒子数、真正不再进入的函数、编译和维护开销、所有读者的不一致数。图变小而实际调用未少，优先查普通入口是否还沿旧路重复求值。

[Catlab.jl HomSearch.jl 60–77](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/categorical_algebra/pointwise/homsearch/HomSearch.jl#L60-L77) 和 [Catlab.jl HomSearch.jl 418–426](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/categorical_algebra/pointwise/homsearch/HomSearch.jl#L418-L426) 还可在逐点赋值时检查候选域。[CategoryBackend.jl 21–36](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/CategoryBackend.jl#L21-L36) 的完整映射过滤可以将同色等必要条件提前传入。保持最终同色、相对位移、单射和完整性复核。若锚点改变了有限前缀顺序，只有证明读者不依赖顺序才视为纯优化。

### Rust 的 Open Hypergraphs 与 Catgrad 可以接成一条局部执行链

[open-hypergraphs Cargo.toml 1–12](https://github.com/hellas-ai/open-hypergraphs/blob/d746affdc347b9a6137f34feeaf4bd97c4a8334b/Cargo.toml#L1-L12) 的 Open Hypergraphs 0.3.2 用顶点表示值，用超边表示多输入多输出操作。选择已经存在于 Rust 的一批同类纯子任务，先约简其外部需求，将每个运算的输入输出及操作标识映射为开放超图，保留各个出口的读者。不要将整个 V19 世界结构来回转换。

- [open-hypergraphs layer.rs 10–50](https://github.com/hellas-ai/open-hypergraphs/blob/d746affdc347b9a6137f34feeaf4bd97c4a8334b/src/strict/layer.rs#L10-L50) 给出依赖分层与未访问标识。[open-hypergraphs eval.rs 28–56](https://github.com/hellas-ai/open-hypergraphs/blob/d746affdc347b9a6137f34feeaf4bd97c4a8334b/src/strict/eval.rs#L28-L56) 和 [open-hypergraphs eval.rs 80–107](https://github.com/hellas-ai/open-hypergraphs/blob/d746affdc347b9a6137f34feeaf4bd97c4a8334b/src/strict/eval.rs#L80-L107) 对传入的图安排计算并为线分配默认值。先缩小图和分支，再交给它。未写入、缺读和合法零值显式区分，不能依赖默认初始化证明可读。
- [catgrad mod.rs 10–84](https://github.com/hellas-ai/catgrad/blob/7629a506680fdd9380706bd31b43017d1bf153fc/catgrad/src/ssa/mod.rs#L10-L84) 提供很有价值的通用功能。Static Single Assignment（静态单赋值）把每次定义的值单独命名。`ssa` 产生串行次序，`parallel_ssa` 产生可并行层，在有环时返回错误。`parallel_ssa_cyclic` 可返回尚未访问的节点。分层同时给自省提供“哪一层等待、哪些节点本可并置、哪条回边需要复核”的检查对象。它不会自动安排并行，也不能把未访问节点当已执行。
- [catgrad eval.rs 16–60](https://github.com/hellas-ai/catgrad/blob/7629a506680fdd9380706bd31b43017d1bf153fc/catgrad/src/abstract_interpreter/eval.rs#L16-L60) 的 `eval_with` 提供写入回调，限于其核心语言。V19 可以只取通用分层结果，用已有 Rust 计算内核执行，不必引入张量训练过程。若构造与跨界开销超过省下的实际调用，就不进入主循环。
- [open-hypergraphs mod.rs 1–11](https://github.com/hellas-ai/open-hypergraphs/blob/d746affdc347b9a6137f34feeaf4bd97c4a8334b/src/strict/open_hypergraph/mod.rs#L1-L11) 的重写功能受实验特性控制。[open-hypergraphs rewrite.rs 25–60](https://github.com/hellas-ai/open-hypergraphs/blob/d746affdc347b9a6137f34feeaf4bd97c4a8334b/src/strict/open_hypergraph/rewrite.rs#L25-L60)、[open-hypergraphs rewrite.rs 103–123](https://github.com/hellas-ai/open-hypergraphs/blob/d746affdc347b9a6137f34feeaf4bd97c4a8334b/src/strict/open_hypergraph/rewrite.rs#L103-L123) 对输入输出边界、单射、左边界互斥、无环与单一生产消费结构有要求。映射要由调用者提供。不能把一般共享读集直接当合法输入，尤其不能为满足图形写法复制真实行动。

### 新增候选 portgraph 与 portmatching

[portgraph dominators.rs 8–58](https://github.com/Quantinuum/portgraph/blob/1d6e59c5dbdd586f4bd1851aca97ab1b098ee5f6/src/algorithms/dominators.rs#L8-L58) 的 Dominator Tree（支配树）可从单一可达起点找出通往某个消费者的所有有向路径都经过的节点。输入应为某一真实任务的控制流，不能把同时必须满足的多个输入视为可替代分支。必经节点可能只花微秒，须与实际独占耗时和阻塞相交才能提名瓶颈。

[portgraph convex.rs 32–64](https://github.com/Quantinuum/portgraph/blob/1d6e59c5dbdd586f4bd1851aca97ab1b098ee5f6/src/algorithms/convex.rs#L32-L64) 的凸子图检查适合在压缩前发现“内部依赖绕到外部再回来”的路径。如果存在这种路径，直接收缩候选块可能制造循环，应缩小或扩展到符合条件的边界后重判。凸性只能证明相应拓扑条件，仍要检查语义、作用与授权。[portmatching 的 ManyMatcher](https://docs.rs/portmatching/latest/portmatching/) 可将一组频繁出现的结构模式编成匹配器。只有出现多个经验证、重复使用的模式且建表费用能回收时才值得试。记录构建、匹配、候选数、最终通过及内存，不能照搬量子电路式基准的速度。

## 四、效应、局部修订与可执行范畴语言的取舍

| 实现及源码 | 真正可以复用什么 | 本项目决策和验证 |
|---|---|---|
| [Karpal lib.rs 9–32](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-effect/src/lib.rs#L9-L32)、[Karpal writer_t.rs 47–70](https://github.com/Industrial-Algebra/Karpal/blob/62501a82aa9d629b51fa9d2ade10cb2929e38a9a/karpal-effect/src/writer_t.rs#L47-L70) | Reader、State、Writer、Except 等单子变换器组织环境、状态、日志和错误，日志访问可发生克隆 | Rust 内部把只读上下文、结果和声明分开。日志只携摘要引用。无法仅凭抽象保证真实操作只执行一次 |
| [ExtensibleEffects.jl effecthandler.jl 7–40](https://github.com/JuliaFunctional/ExtensibleEffects.jl/blob/2fed97070d00c5c83709814d88787ea2d6cb107b/src/effecthandler.jl#L7-L40)、[ExtensibleEffects.jl instances.jl 78–120](https://github.com/JuliaFunctional/ExtensibleEffects.jl/blob/2fed97070d00c5c83709814d88787ea2d6cb107b/src/instances.jl#L78-L120) | ExtensibleEffects.jl 从元组尾部开始解释操作，有写入及可调用处理器，未处理部分可原样留下 | 优先在现有 [ComputeBridge.jl 19–20](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ComputeBridge.jl#L19-L20) 与 [ComputeBridge.jl 262–270](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ComputeBridge.jl#L262-L270) 的作用域机制中传递追踪上下文。独立只读进程不持有发令入口。处理不完全必须明示。依赖冲突见下表 |
| [Accessors.jl optics.jl 190–223](https://github.com/JuliaObjects/Accessors.jl/blob/d963c55305fc87fbb855c5390c4366c03f0ba171/src/optics.jl#L190-L223)、[Accessors.jl TestExt.jl 6–29](https://github.com/JuliaObjects/Accessors.jl/blob/d963c55305fc87fbb855c5390c4366c03f0ba171/ext/TestExt.jl#L6-L29) | Accessors.jl 的组合局部访问与读写律可用于修改小型不可变计划，检查写回原值、写入再读、重复更新的效果 | [Accessors.jl setindex.jl 7–33](https://github.com/JuliaObjects/Accessors.jl/blob/d963c55305fc87fbb855c5390c4366c03f0ba171/src/setindex.jl#L7-L33) 的数组和字典更新可能整容器复制。大图仍用 [CognitiveStore.jl 307–319](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/CognitiveStore.jl#L307-L319) 的脏页，实测分配和被保留的祖先 |
| [FunctorFlow.jl compiler.jl 29–50](https://github.com/JuliaKnowledge/FunctorFlow.jl/blob/147ab09b745ce93011307c9fc96e8942224de924/src/compiler.jl#L29-L50)、[FunctorFlow.jl compiler.jl 82–114](https://github.com/JuliaKnowledge/FunctorFlow.jl/blob/147ab09b745ce93011307c9fc96e8942224de924/src/compiler.jl#L82-L114)、[FunctorFlow.jl compiler.jl 127–179](https://github.com/JuliaKnowledge/FunctorFlow.jl/blob/147ab09b745ce93011307c9fc96e8942224de924/src/compiler.jl#L127-L179) | FunctorFlow.jl 可将图与态射、归约器、比较器注册表绑定。可用两条复合路径和比较器发现不一致 | 适合离线对照原程序与压缩程序。按插入顺序执行，组合可能重复调用，Kan 操作调用所给归约器，不能假设自动最优。比较器应报告原始差异，不能只给聚合损失 |
| [FunctorFlow.jl semantic_compiler.jl 1376–1434](https://github.com/JuliaKnowledge/FunctorFlow.jl/blob/147ab09b745ce93011307c9fc96e8942224de924/src/semantic_compiler.jl#L1376-L1434)、[FunctorFlow.jl yoneda.jl 82–108](https://github.com/JuliaKnowledge/FunctorFlow.jl/blob/147ab09b745ce93011307c9fc96e8942224de924/src/cat/yoneda.jl#L82-L108) | 存在符号占位执行路径。自然变换计数先各自枚举函数后才检查组合上界 | 禁止将占位输出算真实执行。先用输入域大小估算每项函数总数和所需空间，优先定向构造分量，不能让自省自己进入全量枚举 |
| [Decapodes.jl simulation.jl 667–734](https://github.com/AlgebraicJulia/Decapodes.jl/blob/13c6d4525d61e07c30f54fa9d954268f725280bf/src/simulation.jl#L667-L734)、[affine-cat](https://docs.rs/affine-cat/latest/affine_cat/)、[comp-cat-rs](https://docs.rs/comp-cat-rs/latest/comp_cat_rs/) | Decapodes 展示类型推断、公共子表达式处理、收缩和预分配。后两者提供资源敏感组合、状态机或范畴基础构件 | 作为设计参照。前者主要面向离散微分算子。仿射资源可丢弃，不足以保证已付义务必结。现有项目尚无需要新增通用康扩张运行时的已证断点 |

## 五、构建前必须先核对的真实限制

| 候选 | 与 [toolchains.toml 1–10](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/config/toolchains.toml#L1-L10) 锁定环境的关系 | 接入判断 |
|---|---|---|
| Catlab、AlgebraicRewriting、Accessors | [Manifest.toml 40–44](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/Manifest.toml#L40-L44) 已锁 Accessors 0.1.46，另有此前两项。Accessors 为传递依赖 | 优先采用原版。要从项目直接导入 Accessors 时明确声明为直接依赖 |
| ExtensibleEffects 1.1.1 | [ExtensibleEffects.jl Project.toml 15–22](https://github.com/JuliaFunctional/ExtensibleEffects.jl/blob/2fed97070d00c5c83709814d88787ea2d6cb107b/Project.toml#L15-L22) 限 Compat 2.1 或 3，而 [Manifest.toml 192–196](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/Manifest.toml#L192-L196) 为 4.18.1 | 当前锁不能直接并装。保留现有作用域与明确的效果隔离 |
| FunctorFlow 0.6.0 | [FunctorFlow.jl Project.toml 12–48](https://github.com/JuliaKnowledge/FunctorFlow.jl/blob/147ab09b745ce93011307c9fc96e8942224de924/Project.toml#L12-L48) 有 Catlab 扩展，允许 0.16 和 0.17 | 仅通往原生构建验证，未确认完整依赖解析。先用已锁 Catlab 做同题参照 |
| portgraph | [portgraph Cargo.toml 1–15](https://github.com/Quantinuum/portgraph/blob/140e0e487bf1b0fc082de960803a14c54c1f226f/Cargo.toml#L1-L15) 的 0.16.4 需要 Rust 1.91，[portgraph Cargo.toml 1–15](https://github.com/Quantinuum/portgraph/blob/1d6e59c5dbdd586f4bd1851aca97ab1b098ee5f6/Cargo.toml#L1-L15) 的 0.16.3 声明 1.75 | V19 锁 1.90。试验必须精确锁候选，避免解析到较高小版本 |
| Catgrad 0.2.1 与 Open Hypergraphs 0.3.2 | [catgrad Cargo.toml 7–22](https://github.com/hellas-ai/catgrad/blob/7629a506680fdd9380706bd31b43017d1bf153fc/Cargo.toml#L7-L22) 声明 Rust 1.87 与开放超图 0.3.1 依赖范围 | 核对实际解析的单一类型版本、特性与传递依赖。跨版本同名类型不能直接互传 |
| Karpal、Catlog | Rust 2024 版语法本身不能证明最低编译器版本、依赖解析和适用接口均已满足 | 首先评审小组件，Catlog 有工作区路径依赖。不得依名称默认可从公共包仓库独立安装 |

本轮依据固定提交与源码静态核验，未在项目机器构建这些新增包。代码出处、依赖与许可随实际选定版本记录。无真实消费者时保存能力说明、接入前提和拒用原因即可，不给主进程增加长期依赖。

[返回总览](00-执行原则与研究结论.md) · [跨语言与范畴语义](08-CatColab互操作与认知计算的范畴结构.md)
