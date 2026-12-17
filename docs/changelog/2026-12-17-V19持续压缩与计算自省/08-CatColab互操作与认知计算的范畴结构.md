# CatColab 互操作与认知计算的范畴结构

2026-12-17 台北 · [V19 实现快照](https://github.com/zdx3578/TddESCat/tree/3dc1976617525c0093a8e93d53a76f262958eb70) · 上游采用固定提交。下述 V19 变换是待验证的研究方案

## 一、CatColab 怎样把两种语言接起来

[CatColab 开发文档](https://next.catcolab.org/dev/)与 [CatColab CHANGELOG.md 45–67](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/CHANGELOG.md#L45-L67) 确认，2026 年 5 月 27 日的 0.6.0 加入 Julia 和 AlgebraicJulia 计算服务，并提供数据模式实例的表格视图。以下实际调用路径核对的是 [2026 年 12 月主干 8a9c819](https://github.com/ToposInstitute/CatColab/tree/8a9c819c654b8060c3bd7aff6fed8ebe022b624e)，需要与发行记录区分。[CatColab CHANGELOG.md 12–33](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/CHANGELOG.md#L12-L33) 把模式路径方程列在未发布项下。

| 阶段 | 代码证据 | 实际发生的计算 | 对 V19 的具体启示 |
|---|---|---|---|
| 建立理论 | [CatColab simple-schema.ts 14–37](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/frontend/src/stdlib/theories/simple-schema.ts#L14-L37)、[CatColab Cargo.toml 1–41](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog/Cargo.toml#L1-L41) | Rust 的 Catlog 理论有浏览器绑定。前端将表格分析与语义对象放在一起 | 让一种已登记的能力声明可答问题，不能从软件名称猜接口 |
| 提取结构 | [CatColab model.rs 645–668](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog-wasm/src/model.rs#L645-L668)、[CatColab tabular_view.tsx 92–122](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/frontend/src/stdlib/analyses/tabular_view.tsx#L92-L122) | 导出模型展示和实例图展示，前端将两者编码为 JavaScript Object Notation（对象表示法，JSON），直达 `/acsetcolim` 或通过 `/julia/acsetcolim` | 跨界传计算所需结构和被约束的边界，不传任意内存对象或整局历史 |
| 服务分派 | [CatColab main.rs 235–299](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/backend/src/main.rs#L235-L299)、[CatColab endpoint.jl 37–47](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/algjulia-interop/scripts/endpoint.jl#L37-L47) | Rust 可转发请求，Julia 依据端点方法进行注册 | V19 已有本地原生进程与协议。无需新增网页前端、网络代理或另一套运行器 |
| 重建模式 | [CatColab Types.jl 55–72](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/algjulia-interop/src/Types.jl#L55-L72)、[CatColab CatlabInterop.jl 15–61](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/algjulia-interop/src/CatlabInterop.jl#L15-L61) | Julia 区分对象、箭头和实例元素，构造模式与实例图的等同约束 | 模式方程、实例等同、计算共享、来源相同要分开 |
| 执行范畴计算 | [CatColab CatlabInterop.jl 104–117](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/algjulia-interop/src/CatlabInterop.jl#L104-L117) | 构造匿名 Attributed C-Set（带属性的范畴集合），执行 `yoneda`、`colimit_representables`，最后生成表格 | 将可解释的局部结构交给合适的代数算法，再把结果与原身份对照。返回表格本身没有控制效力 |

**值得移植的是清楚的语义分工。** 同一个任务可以先在 Rust 产生结构、由 Julia 求解，也可以由 V19 现有的 Julia 形成已约简的请求、Rust 做搜索与执行、Julia 再核对结果。以谁持有权威状态、哪个算法已有成熟实现、数据是否需要来回搬运决定方向。

### 从真实源码发现的互操作风险

Rust 的模型展示能导出 `equations`。当前 Julia 的 `Model` 类型只列对象与态射生成元，模式构造向 `BasicSchema` 传空方程列表。另有 `diagram_to_data` 根据实例图的箭头生成实例级等同。**这条表格路径没有展示模式路径方程被完整重建。** 不能凭这一点断言所有输入都错误，亦不能用表格输出作为一般等式保真的证明。若 V19 把“只有作用域和证据用途一致时两条路径才相等”漏在跨语言边界，随后再做压缩会错误合并。

环境也不能整包照搬。CatColab 的 [CatColab Manifest.toml 3–11](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/algjulia-interop/Manifest.toml#L3-L11)、[CatColab Manifest.toml 51–55](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/algjulia-interop/Manifest.toml#L51-L55)、[CatColab Manifest.toml 194–198](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/algjulia-interop/Manifest.toml#L194-L198) 分别固定 Julia 1.12.6、ACSets 0.2.28、Catlab 0.17.5 及 HTTP 1.11.0。本项目 [Project.toml 28–42](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/Project.toml#L28-L42) 已有 Julia 1.12.6、ACSets 0.2.29、Catlab 0.17.6、HTTP 2.13.2、AlgebraicRewriting 0.5.0。直接优先复用已有函数，跨进程独立锁定确有冲突的试验实现。

## 二、如何让观察、查询和方法生成进入同一结构

用 Typed Symmetric Monoidal Category（带类型对称幺半范畴）描述能顺序连接、能并置、能重新排列端口的计算程序。这里的对象是**输入输出契约**，其中明确类型、作用范围、版本、可读性、完整性、顺序和重复次数。态射是有这些输入输出的计算步骤。两个步骤的接口和用途可以对齐才复合。并置表示两组接口放在一起。物理并发仍须检查共享状态、顺序和资源。

V19 最需要分清三类图。复用既有身份和索引构造三个观察视图，无须维护三份全量状态。

| 视图 | 节点或边表达什么 | 允许做的运算 | 不能推出的结论 |
|---|---|---|---|
| Program Diagram（程序图） | 可能执行的步骤、可选分支、数据端口、允许的效果 | 逆向切片、提前约简、等价变换、编译 | 声明了某个分支，它就一定实际执行过 |
| Execution Trace（执行轨迹） | 同一个程序在某个真实版本中实际发生的调用、等待、并发和终止 | 按调用身份归因、关联读者、观察热点、寻找首次放大 | 没有观察到某种读取，它就对未来永远无关 |
| Evidence and Authorization（证据与授权） | 谁可以使用什么结论，依赖哪些必要证据以及完整的替代证明 | 前提校验、按用途结算、撤证和恢复 | 相同数值、同一实现或同一键自动具备相同资格 |

**必须有明确的对应。** 一个程序节点可以有零次、一次或多次实际调用。多个逻辑请求可以共享一次纯求值。一个结果可被多个读者以互不相同的资格采用。单一调用树无法表达这些多对多关系。用已有运行代际、方法版本、请求和用途引用连接视图。保留没有被执行的必要请求，才可能发现“应该有却没有”的计算。

### 把八类工作转成可执行操作

| 认知工作 | 需要构造的操作 | 从哪里取实现 | 自省要核对什么 |
|---|---|---|---|
| 观察 | 把实际公开事件或运行事件投影成可读取的局部值，保存可读性与原件引用 | [ActionObjectEvidence.jl 15–46](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ActionObjectEvidence.jl#L15-L46)、[resource_watch.py 220–247](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/python/src/tddesc_tools/resource_watch.py#L220-L247) | 未读、零、未发生、失联能否区分 |
| 查询 | 从某个读者缺少的结论反查有效方法和输入，保留无法决定的分支 | [AssociationIndex.jl 212–278](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/AssociationIndex.jl#L212-L278)、[ConceptConstruction.jl 4106–4150](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ConceptConstruction.jl#L4106-L4150) | 召回遗漏、无消费者、扫描量与实际命中 |
| 计算 | 对必要操作端口做顺序或并置组合，结果依赖才动态续算 | [ComputeBridge.jl 209–270](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ComputeBridge.jl#L209-L270)、[GalleyAdapter.jl 16–97](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/GalleyAdapter.jl#L16-L97) | 生成量、分支真正进入次数、锁等待、核验与恢复 |
| 推理 | 由前提推出结果并保留完整支持路径，分开共同前提与替代证明 | [KnowledgeDependencies.jl 19–46](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/KnowledgeDependencies.jl#L19-L46)、[ExperimentDesign.jl 79–162](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ExperimentDesign.jl#L79-L162) | 证明是否循环自证、是否遗漏联合读集、哪项实验能分辨 |
| 压缩 | 对受保护输出作逆向保留，对已证同义的纯节点取商或共享 | [Catlab.jl Algorithms.jl 28–115](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/wiring_diagrams/Algorithms.jl#L28-L115) | 原始位置、次数、未来问题、反例和撤证是否完整 |
| 修订 | 由反例确定待替换局部，保留共同接口和未受影响的引用 | [CategoryBackend.jl 153–212](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/CategoryBackend.jl#L153-L212)、[AlgebraicRewriting.jl Processes.jl 41–84](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/analysis/Processes.jl#L41-L84) | 影响范围与实际重算是否相符，是否有失效未达 |
| 验证 | 在相同冻结输入下比较两条路径，用独立读者重演证据 | [proof.rs 216–256](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/rust/bridge/src/proof.rs#L216-L256)、[v14_public_diagnosis_audit.py 474–509](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/scripts/v14_public_diagnosis_audit.py#L474-L509) | 实际输出、顺序、合法状态变化、未决理由和缺失责任 |
| 方法生成 | 将多个修订轨迹反统一成带类型参数的程序变换 | [Library.jl 938–972](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/Library.jl#L938-L972)、[DiscoveryMethods.jl 192–214](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/DiscoveryMethods.jl#L192-L214) | 旧法是否确实不能表达，新法是否在保留任务中产生新解，后续普通读者是否使用 |

## 三、范畴论具体约束哪些改动

### 纯值可复制，承诺和授权需要精确结算

对完全定义、可无损丢弃、可复制且无可见副作用的纯计算，允许使用 Cartesian Category（笛卡尔范畴）的复制和删除。对真实发令、票据、责任结算、反例撤回，禁止随意复制或删除。将这些受保护效果作为边界，或把执行前后状态显式穿过相应步骤。一条公开动作只能由原授权入口发出一次。Rust 所有权能帮助限制误用，无法独自证明跨进程重放恰好一次。运行崩溃时仍须追查已有回执，不能重新派发来补计量。

### 需要验证的交换图

下面的每条路径都拿同一个真实输入，结论按实际读者比较。这里只读核对计算，绝不执行第二次真实动作。

```mermaid
flowchart TD
    original["冻结的原输入"] -->|原程序| normal["原输出及证据"]
    original -->|已证局部投影| reduced["压缩输入"]
    reduced -->|候选程序| newoutput["候选输出及见证"]
    normal -->|原用途读取| compare["分别比对各读者"]
    newoutput -->|回填身份与顺序| compare
    compare -->|差异| counter["保存最小反例"]
    compare -->|本域一致| future["再验撤证与后续查询"]
```

1. **求值保持。** 对每个受保护读者，`读取(原程序(输入)) = 读取(回填(新程序(投影(输入))))`。精确路径比较全部协议语义。纯加速不能偷偷改变搜索顺序或使候选早退。
2. **更新保持。** `先改原始输入再重算` 与 `先维护摘要再按变化更新`，在相同版本截止点应产生相同的可读结果、缺失状态与可撤销性。即使值不变，也要比较替代证明和最后一份授权的变化。
3. **复合保持。** 跨表示变换须保持恒等和已声明的可组合操作。若先组合再转换与先转换再组合产生不同的证据引用，差异必须被显式的身份对应解释。证明仅在已检查的片段有效。
4. **成本单列。** 等价图说明能不能改，实际测量说明值不值得改。并置两项共享计算时只算一次工作量，墙钟看等待关系，峰值看同时存活对象。一般耗时不会自动成为保持复合的函子。缓存、并发和首次编译状态要作为额外条件。

有限试验通过只能支持给定范围的观察等价。若要把改写视为 Natural Transformation（自然变换），先说明两个解释函子、分量映射及全部生成箭头上的交换条件，再验证关系和作用域。在仅有少数实际轨迹时，保留“已检查到何处”和可分裂的竞争解释。不能直接援引 Yoneda Lemma（米田引理）宣布两个黑箱等价。

### 把一次“可以共享”推导到方法层

取一个范围已经确定的来源判断。输入包含原事件、当前确认组与各来源的映射，缺失也必须可见。查询的读者至少有两类。一类只读“重叠、未定、分离”，另一类还读取缺失和重叠的具体来源。根据 [ActionConfirmation.jl 32–46](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ActionConfirmation.jl#L32-L46)，完整结果可以投影到类别，类别通常无法反向还原清单。**两种查询形成有方向的可回答关系。** 完整结果可供应较弱查询，反向复用须补足丢掉的信息。这个方向给出了预存能力检索的偏序。

**何时存在安全的压缩。** 将候选投影视为对完整输入的分组。在每个分组内，所有需要保留的读者都给出同一答案，才存在一个只看组标识就能回答这些问题的函数。必要性来自同一标识不能产生两个不同答案。充分性来自可以取组内任一代表的受保护答案，组内一致保证所取答案与代表无关。此构造在投影实际覆盖的范围上唯一。它只说明答案可由该投影决定，不保证计算它便宜。若分组仅来自历史样本，该结论也只在已检查样本上成立。

**何时可以跨更新保存。** 对同一分组内任意两个输入，再施加同一个对二者都合法的更新，要求新输入仍属于同一新分组，并能判断更新对各自是否合法。否则摘要不能独立更新。组映射更正、遗漏项补齐和证据撤销正好提供区别操作。若两者现在都是“重叠”，撤销一个来源之后可能一个仍重叠、另一个已分离。此时做法是保留足以定位和重建的来源引用，或细分分组。对看不到的新操作，先标成未覆盖，再通过真实反例修订。稳定条件对全部允许的单步更新成立时，可按复合长度归纳推广到这些更新组成的有限序列。

**怎样避免两两比较也发生爆炸。** 先按已有键分组。每个组对每种受保护读者保留当前代表与第一个分歧见证，只对有新读者、输入变更或反例到达的组补查。分裂时把依赖旧组的读者放回待查队列。若已有基于类型和等式的证明可以直接判定，则不再扫描历史。结果相等但未来更新不稳定的组可共享本次纯计算，不能作为永久合并的世界对象。

**生成方法该学习什么。** 从反例提取“哪个读者、哪次允许的更新、哪项被省略的区别导致错误”。把这三种位置作为有类型的可变参数，保留分组、核对、反例细分、重验的组合操作。新方法若能在另一个任务上提出更小的保留范围、保住所有必要答案并实际减少搜索，才有资格升级。这样，计算程序和修订程序的输入输出都可检查，方法生成器也能由同样的核对过程持续改进。

### 米田构造如何用在自省中

例如一个已封存的局部查询同时属于前置筛选、实际求值、证据复核。已有同一个原请求引用，可以把三个局部片段按共享接口拼接，检查哪些必需的后继和读者在实际轨迹里缺失。若三者只是结果相同，不能合并请求。历史记录引用可以相同，独立确认组仍按来源单独判断。

Catlab 的 [Catlab.jl Yoneda.jl 133–170](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/categorical_algebra/pointwise/datamigrations/Yoneda.jl#L133-L170) 根据模式构造可表对象，可传入缓存。[Catlab.jl Yoneda.jl 275–347](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/categorical_algebra/pointwise/datamigrations/Yoneda.jl#L275-L347) 的 `colimit_representables` 先做余积，再按指定方程识别元素。它可在**小型、有限、已有模式且接口方程明确**的自省问题上形成独立对照。先从带来源的原请求推导应有的局部结构，再与已提交事件形成的实际结构匹配，缺少的连接转成待核义务。余极限只实现声明的粘合，不能替系统发明什么是合法义务。

[Catlab.jl Yoneda.jl 15–36](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/categorical_algebra/pointwise/datamigrations/Yoneda.jl#L15-L36) 提醒可表对象可能无限，且该路径受稠密存储实现限制。只选在必要箭头和方程下封闭的有限子模式。若动态过程含循环，先以实际已提交版本展开有限前缀，标明其外部未决依赖。内部缓存以符号为键，外层按完整模式、方程、构造器和包版本隔离。同名的两个模式绝对不能直接共享。同一次查询如果用普通索引就能准确回答，直接使用索引。

## 四、直接利用 AlgebraicRewriting 计算修订依赖

[Manifest.toml 80–84](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/Manifest.toml#L80-L84) 已有 0.5.0。[AlgebraicRewriting.jl Processes.jl 28–84](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/analysis/Processes.jl#L28-L84) 的 `find_deps` 接受具体重写步骤，通过余极限把各步的元素对齐。若一步创建的元素在另一步中被保留或删除，产生依赖边。用于自省时要保留步骤所使用的映射和完整边界，不能只保存“修过一次”的摘要。

对一个发生反例的表示修订，取局部重写依赖后继、实际动态读取后继、证明与否定依赖后继的并集，再与实际重算逐项核对。**受影响、值得重查、必须重算**是不同判断。无效传播到达后若已有独立完整证明，或全部读者可见结果不变，可能只需重验。未重算且无法证明仍有效的用途优先复核。图外重复重算列为待查浪费，可能漏了动态读取，暂不自动删掉。

现成 [AlgebraicRewriting.jl Wiring.jl 148–175](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/schedules/Wiring.jl#L148-L175) 能复合、并置、反馈调度，[AlgebraicRewriting.jl RuleApps.jl 37–41](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/schedules/RuleApps.jl#L37-L41) 与 [AlgebraicRewriting.jl RuleApps.jl 70–80](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/schedules/RuleApps.jl#L70-L80) 已编译规则并区分成功和无匹配。要注意 [AlgebraicRewriting.jl Inplace.jl 213–216](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/rewrite/Inplace.jl#L213-L216) 对双推出规则的两侧单态限制。[AlgebraicRewriting.jl Queries.jl 118–124](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/schedules/Queries.jl#L118-L124) 有先求全体同态再过滤的路径，[AlgebraicRewriting.jl Eval.jl 31–76](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/schedules/Eval.jl#L31-L76) 的解释路径可能原位修改、复制变化轨迹或在超步时仅告警。只用于隔离的派生快照，外层明确核对终态。依赖分析含步骤两两比较，先从已变动对象选取闭合局部，不按每次动作全历史运行。

## 五、Catlog 何时比一般图匹配更合适

模型对象要映到另一模型对象，**原来的一步允许对应目标的一段路径**时，才值得引入 [CatColab model_morphism.rs 202–251](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog/src/dbl/discrete/model_morphism.rs#L202-L251) 的 `DiscreteDblModelMorphismFinder`。例如，原来的一次“验证来源”可能被展开为“解析确认组、判重叠、补缺失、交付见证”。要找到这种迁移候选，需要比较带类型的路径。

- 源模型必须自由，两侧共享同一理论实例，代码用引用身份检查。不要分别反序列化成两个同内容但不同实例的理论。若源含方程，不能悄悄抹去关系再宣称得到了原模型态射。
- 源端高连接对象优先，初始对象或箭头可作锚点。[CatColab model_morphism.rs 286–355](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog/src/dbl/discrete/model_morphism.rs#L286-L355) 普通搜索在端点间找简单路径并核类型，初始化分支直接赋值。对锚定结果再过 [CatColab model_morphism.rs 88–123](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog/src/dbl/discrete/model_morphism.rs#L88-L123) 的有效性核验。要求忠实性时 [CatColab model_morphism.rs 149–188](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog/src/dbl/discrete/model_morphism.rs#L149-L188) 还有自由目标等条件。
- `find_all` 在叶端克隆合格映射并全部收集。先按用途、类型、锚点、实际冲突和边界裁去无关结构。没有找到简单路径不能推断一般映射不存在。记录搜索耗时、生成路径、首个见证、收集内存及原读者采用。
- [CatColab fp_category.rs 7–45](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog/src/one/fp_category.rs#L7-L45) 和 [CatColab fp_category.rs 291–335](https://github.com/ToposInstitute/CatColab/blob/8a9c819c654b8060c3bd7aff6fed8ebe022b624e/packages/catlog/src/one/fp_category.rs#L291-L335) 另有基于等价图的有限展示范畴路径判断。查询可以改变内部缓存，通用路径等价也可能不可判定。此能力与 V19 已有的程序等价图用途不同。没有跨层路径任务时，不引入第二套等式搜索。

## 六、跨语言接入的最小约定

复用 V19 的 `ComputeBridge` 请求和现有学习任务提交链。只在真实缺口存在时为结构核增加显式操作登记。[ComputeBridge.jl 229–270](https://github.com/zdx3578/TddESCat/blob/3dc1976617525c0093a8e93d53a76f262958eb70/julia/TddESCat/src/ComputeBridge.jl#L229-L270) 已按后端名分派，新增后端必须明确声明操作及版本，不得落入因子内核分支。

- 发送前固定边界。记录原请求引用、定义与实现版本、已证明方程、未知前提、角色类型、读集、保留次序、允许作用及所需见证。传入只读的最小闭合片段，用不可变引用连接外部来源。
- 接收端先报告能解释的语义范围。未支持的强制方程、顺序、证据或作用不得忽略。缺任何必要语义，结果保持未决，不得作为生产替换依据。接收端回报实际采用的约束摘要，不能仅回显请求字符串。
- 返回结果同时给出原端口到新端口的对应、完整性、未决项及可重演见证。调用者用原件验证。跨语言序列化、候选构造、验包、重算和恢复都进入同题比较。
- 首轮用第 22 步的来源分类做纯值共享，保留 12,332 条未定声明及原有证据责任。直接来源集合归并得到的六组只是检查复用候选。只要已持有的本地索引能做同一任务，就不跨进程传这批数据。方法有真实复合路径迁移问题时再试 Catlog。

[返回总览](00-执行原则与研究结论.md) · [实时归因](07-实时自省与跨语言计算归因.md)
