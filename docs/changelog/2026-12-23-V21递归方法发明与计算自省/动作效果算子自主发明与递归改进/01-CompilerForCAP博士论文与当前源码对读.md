# 从数学构造自动得到程序，离发明算法还有多远

[总览](00-自主发明的边界与实施总览.md) · **博士论文** · [四类构造](02-范畴塔拓扑斯惰性计算与生成程序.md) · [动作算子](03-从真实动作差分生成可执行效果算子.md) · [九种递归](04-九种递归模式与展折算子合成.md) · [生成器](05-从程序修补到方法生成器的跨代改进.md) · [验收](06-实局接入独立归因与验收.md)

Fabian Zickgraf，2024 年博士论文 [CompilerForCAP – Building and compiling categorical towers in algorithmic category theory](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content)，《算法范畴论中范畴塔的建立与编译》。全文 219 个 PDF 物理页。本章页码按正文印刷页，链接加 12 定位到 PDF 页。源码以 [CAP_project 的固定快照](https://github.com/homalg-project/CAP_project/tree/2f323c6eb8c5bae991467601207bd97ac3cdf074) 为准，注意区分论文原型与今天的软件。

**决定性结论**　论文给出了从通用语义产生专用实现的可计算路径。要让 V21 继续向前，必须把“新问题该用哪座塔、哪些信息能舍去、为何要增加一项运算、哪些后续行为能推翻它”变成可由系统提出的研究问题。编译解决已选表示的实现，尚需独立的表示发现与干预验证。

## 一　八章之间的论证链

| 印刷页 | 作者实际处理的难点 | 对动作效果算子直接有用的判断 |
| --- | --- | --- |
| [第 1 章，5–34](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=17) | Algorithmic Category Theory（算法范畴论）作为高层计算语言。对象和态射如何包装、取出底层值，技术相等怎样与数学相等相容 | 先固定公开值、对象绑定、来源及版本的不同等价标准。不能让两个相同数组替代两份可独立撤回的观测 |
| [第 2 章，35–70](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=47) | 函子、自然变换、可判定提升与余提升、加性闭包、弗雷德范畴、极限、余跨度、闭幺半结构 | 把局部效果能否分解、能否沿对象映射迁移转成有类型的因子分解问题。没有可计算求解器就保留未解 |
| [第 3 章，71–80](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=83) | 将构造器按先决结构连接成塔。高层运算通过重解释映射进入紧凑数据类型 | 保持一份容易查错的关系语义，编译出稀疏写入内核。重解释、带同构的运输和有损投影分别处理 |
| [第 4 章，81–98](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=93) | 矩阵同态结构、有限展示模中的提升、对偶算法、箭图中的推出 | 重用构造证明和可组合边界。转置方向时必须带出所有前提，不能从前向可算直接断言动作可逆 |
| [第 5 章，99–120](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=111) | 用装饰箭图及余跨度组织 ZX 图示，研究闭结构和函数式语言 | 把一个程序的输入、共享边界、内部结构和输出显式分离。这里只迁移图和组合方法，不引入量子物理假设 |
| [第 6 章，121–146](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=133) | 求解调用、重写、减少装箱、缩小数据结构、替换算法、消除冗余、生成原语及对偶实现 | 高层参照和专用程序同时保留。先证明可观察结果一致，再比较代价 |
| [第 7 章，147–168](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=159) | 把带前提的引理约化为真，验证幺半群、加性闭包、零对象与矩阵同态结构 | 自动验证必须有明确可信基础和未履行前提。真实世界假设即使类型正确，也要接受外部反例 |
| [第 8 章，169–170](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=181) | 提出把编译器自身的程序表示为图，用范畴塔和双推出改写实现自举的方向 | 自举是展望。即便编译器可以编译自身，也不必然产生更会发现新方法的下一代 |

附录可回查 [数学基础及函数的技术相等](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=189)、[外代数和量子计算背景](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=193)、[基准条件](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=203)及 [第七章证明代码清单](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=205)。技术相等这一节与缓存识别关系最密切。

## 二　先分清五件被叫作“相同”的事

[例 1.4.2](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=34) 借可变对象说明，若把旧值与新值指向同一块数据，再原地修改，比较可能在第一轮就错误地判定不动点。[元定理 1.4.1 的证明](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=43)明确依赖底层数据数学与技术相等一致、装箱拆箱与操作纯、范畴对象的技术相等与元理论相等一致等条件。

| 要判定什么 | 可接受的依据 | 不能推出 |
| --- | --- | --- |
| 同一份实收 | 同一事前承诺、同一合法前驱、同一后继回执 | 两个不同回执看起来相同就能合并 |
| 同一计算表达式 | 规范操作、参数、源靶、绑定、时间范围、版本均同 | 两个不同程序不可得到同一个值 |
| 同一数学结果 | 给定结构中的相等或同余判断 | 底层对象标识、计算成本和撤证依赖相同 |
| 同一受限用途 | 所有允许的后续查询、动作、撤证与恢复在声明域一致 | 可把受限同答升级为任意用途的恒等 |
| 暂时不可区分 | 在现有公开样本中尚无分歧 | 未观察的条件下没有分歧 |

**实现建议**　生成器对旧程序、输入、实际证明根保留不可变快照。优化器以新节点引用原始父节点，不能就地修改父本。计算收敛时检验结构相等、未完成义务及证据版本三者。摘要值只作索引，命中后核对结构，以免共享可变引用污染对照。

## 三　从范畴塔直接生成实现

[定义 3.3.1](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=85)、[构造 3.3.5](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=87) 和 [备注 3.3.6](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=88) 给出了一个精确边界。定义“展开表示”为从紧凑对象或态射返回建模塔，“压紧表示”为反向操作。在此种严格重解释中，两者要互逆并保留所需额外结构。

```text
专用程序（紧凑输入）
    塔输入 ← 展开表示（紧凑输入）
    塔输出 ← 已验证的塔运算（塔输入）
    返回 压紧表示（塔输出）
```

编译器将中间层消去，得到能直接操作紧凑值的程序。若来回转换仅给出自然同构，复合中间对象可能只有同构关系，不能省略运输映射。若丢了信息，必须为指定用途另证充分性。

**真实源码的端到端例子**

| 源码 | 计算发生了什么 |
| --- | --- |
| [选择行范畴模型](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/LinearAlgebraForCAP/gap/MatrixCategory_as_CategoryOfRows.gi#L24-L56)、[数据转换](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/LinearAlgebraForCAP/gap/MatrixCategory_as_CategoryOfRows.gi#L92-L150) | 声明矩阵表示与建模范畴之间怎样取得对象和态射 |
| [重解释入口](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/ReinterpretationOfCategory.gi#L70-L95)、[建模塔构造和取值](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/ReinterpretationOfCategory.gi#L133-L178) | 将一般操作降到建模对象及底层数据 |
| [简化重复结构](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/AdditiveClosuresForCAP/gap/CategoryOfRows_as_AdditiveClosure_RingAsCategory_CompilerLogic.gi#L45-L78) | 把长度、重复和求和等运算改写成可以直接使用的值运算 |
| [生成的直和](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/LinearAlgebraForCAP/gap/precompiled_categories/MatrixCategory_precompiled.gi#L2297-L2305)、[生成的复合](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/LinearAlgebraForCAP/gap/precompiled_categories/MatrixCategory_precompiled.gi#L8368-L8376) | 直和成为整数维数求和，复合成为矩阵乘法并保留源靶 |
| [安装入口](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/LinearAlgebraForCAP/gap/LinearAlgebraForCAP.gi#L69-L83) | 将预编译产物接入具体范畴。这一层支撑了“程序确实生成并可被使用”的判断 |

在 V21 里与它相对应的有三层。第一层用全部公开格点与关系给出容易核验的效果。第二层把查询降为时间连接、局部邻接、分组和冲突检查。第三层才生成对变格的稀疏散布或对目标的反向查找。若只保留变格而丢掉未变域，就不能声称上述严格互逆成立。

[第 6.5 节](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=155)还展示自动生成对偶算法。[今天的生成脚本](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/tst/generate_opposite_derivations.tst#L313-L407)会检查目标、前件和范畴条件能否对偶化，排除不合适的规则。对于动作，反向查找前像可以返回多个候选，未必存在把游戏恢复原状的物理逆动作。

## 四　逐段对读编译器

| 源码和行号 | 当前逻辑 | V21 需要加的约束 |
| --- | --- | --- |
| [EnhancedSyntaxTree.gi 698–819](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/EnhancedSyntaxTree.gi#L698-L819)、[绑定依赖](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/EnhancedSyntaxTree.gi#L1084-L1097) | 对赋值、参数和控制流有严格限制，绑定依赖需要可排序 | 生成程序只写局部不可变值。循环必须有结构下降、有限域不动点或显式等待条件。派发与收取真实观测不进入纯表达式 |
| [InferDataTypes.gi 100–178](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/InferDataTypes.gi#L100-L178) | 从运算记录、参数类型与所属范畴推断返回类型，无法推断可返回失败 | 类型还须包含事前或事后、相位、坐标系、完整域和证据权限。未知不能隐式转成假 |
| [求解调用](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L280-L356)、[定向改写](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L358-L430) | 两个阶段各重复至语法树不再变化。前段解析运算及全局绑定，后段做逻辑规则、内联、移除无用绑定和外提 | 给每条规则声明方向，检查循环、重叠和前提。遇到等价变体只接受外部核验过的代表 |
| [规则声明](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/LogicTemplates.gi#L77-L129)、[重复变量检查](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/LogicTemplates.gi#L712-L781)、[匹配](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/LogicTemplates.gi#L985-L1000) | 按过滤条件与语法结构匹配，重复出现的变量不能随意匹配不同子树，允许无固定次数限制 | 用带类型的子图匹配并保留共享边。候选由失败和成功对照提炼，不能直接把两次同答写成全局等式 |
| [后处理](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L538-L628) | 普通编译可提取昂贵操作、外提表达式、去重、清理。证明模式跳过这里的部分步骤 | 引理通过后仍须核最终发布体。优化后要重新核对读集、输出和失效行为 |
| [两种编译表示](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/PrecompileCategory.gi#L144-L177)、[保存再编译所需表示](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/PrecompileCategory.gi#L278-L315)、[生成文件比较](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/PrecompileCategory.gi#L371-L405) | 保存最终版，并在不同时保留适合继续编译的中间结果。文件相同可免重复写入 | 保存规范规格与执行内核，绑定生成器、改写步骤和依赖版本。文件相同不能独立证明定义正确 |
| [对合法输入作出担保](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/ProofAssistant.gi#L834-L998)、[引理结束](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/ProofAssistant.gi#L1148-L1183) | 将某些输入合法性当作已知，最后检查返回式是否化为真 | 把每项担保登记为外部义务。数据缺失、证据撤回、授权过期都必须恢复为待定 |

[备注 6.1.4，印刷页 124 至 125](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=136) 明确区分终止、合流和正确。一般规则集不保证前两项。对自动发明的重写，先检查是否严格减小已声明的良序度量，再检查同一子图可用两条规则时结果能否会合。没有这些保证时，重复状态只能报告当前分支未解。两个程序各自达到不动点不能证明二者等价，值相同也不能证明全部依赖都被保留。

### 对 V21 最有启发的两处限制

**第一处，联合状态。** [迭代拆箱的进入条件](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/Logic.gi#L813-L926)和 [改写循环体](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/Logic.gi#L985-L1100)会检查累积对象如何被读取。第 836–840 行专门说明一般多属性情形缺少独立性依据。动作影响多个属性时，不能分别优化颜色、位置、时钟再假设它们相互独立。更通用的做法是先从读写依赖求联合状态。

```text
过程 最小可递推状态（请求读数，原始转移，允许后续）
    候选读数 ← 请求读数和合法动作所需条件
    重复
        将每项输出、拒答、可用性和下一步守卫的直接依赖并入
        将彼此依赖的读数组合为一个强连通分量
    直到依赖闭合
    找两段候选读数同值、合法后续相同但结果分歧的历史
    若存在，加入能分离它们的事前读数，重新求闭包
    每次尝试删除一项，检查声明范围内是否仍保持全部后续
    返回候选状态、不可删项的反例、尚未覆盖的后续
```

在有限已知转移系上，投影后再转移与转移后再投影必须相同，拒答、可用命令和时间边界也相同。确定性时可按后继分区迭代细化，非确定性时需对比可行后继集合，概率模型还要对比分区概率。有限采样只支持已观测等价。所得删减在所选语言中至多声称局部极小。

**第二处，融合会增加工作。** [作者写明的嵌套反例](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L641-L669)、[比较迭代域](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L724-L775)、[逐项索引融合](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L786-L841)与 [对照测试](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/tst/generalized_loop_fusion.tst#L7-L52)说明只计算当前项有时会在外层循环重复生成昂贵结果。当前实现依赖显式的昂贵函数标注，处理有限的外层域情形。

教学手算。某节点有 100 个可能的绑定，12 次请求只涉及 3 个不同绑定。忽略固定开销，全算需要 100 次，逐次求值需要 12 次，按需共享只需 3 次。若每个绑定读取的证据版本均已改变，3 次这一估计会失效。V21 要学习的是请求重复度、失效概率和实际构造成本，见[四类构造的代价式](02-范畴塔拓扑斯惰性计算与生成程序.md)。

## 五　论文实验怎样读

| 原文实验 | 结果 | 有效解释 |
| --- | --- | --- |
| [例 6.2.1](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=138)，ZX 图示中的复合恒等检查 | 两端中等规模例子里，规模 125 原始 2680 毫秒、已编译 65 毫秒。规模 250 原始 4619、已编译 240。论文先从未编译端扣去 2269 毫秒固定量，规模 125 到 2000 的表内倍数为 6.3 至 9.8 | 先统一是否计入固定成本。原表是三次运行平均，不能拿原始时间相除冒充归一化表 |
| [例 6.2.2](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=139)，外代数上有限展示右模中的提升 | 规模 5 由 584488 降为 119 毫秒，约 4912 倍。规模 10 只有已编译的 345 毫秒 | 该例是沿自身提升恒等态射，展示深层构造开销。缺失对照不能推算倍数 |
| [第 6.3.3 节](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=150)，只需要拼接后的长度 | 两个序列各一亿个位置时，显式构造 2801 毫秒，整数法计时记录为零 | 低于测量精度。计算长度与保留逐项见证是不同任务 |

[附录基准条件](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=203)列出 Intel Core i5-7500T、Arch Linux、GAP 4.12.2 等。没有将论文数值外推为当前软件或我们的性能。

## 六　证明发现的真实错误和自举边界

[例 7.4.1](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=179) 发现，按一个扁平列表构造直和，与按行先做若干直和再做总直和，一般只自然同构。某个严格结合的具体实现曾把差别隐藏掉，换到一般表示，态射的源靶就可能不匹配。当前 [对象计算](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/AdditiveClosuresForCAP/gap/AdditiveClosure.gi#L1084-L1093)、[态射源靶](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/AdditiveClosuresForCAP/gap/AdditiveClosure.gi#L1170-L1182)保留嵌套分组。[证明脚本](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/tst/300_proof_AdditiveClosure_hom_structure.tst#L90-L151)可看实际所需的验证义务。

在动作学习里，“两个对象各写一个格”和“一个对象写两个格”的末帧像素恰好相同，依赖、撤回、下一次角色绑定却可能不同。分别检验发生位置、分组身份和后续用途，才能避免相同问题。

[论文结尾](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=181)提出以带装饰箭图、余跨度和双推出改写表达编译器，使它也可被自己的技术处理。V21 应把这个设想拆成三项独立实验。

- 自举能否重建同一个编译器，并保持输出与失败语义。
- 优化能否让生成同一程序的工作更少。
- 发明能否让生成器对新证据提出原来不产生的正确构造，并继续改进其生成过程。

只有最后一项触及本轮所说的生成器能力生长。具体对照见[从程序修补到方法生成器的跨代改进](05-从程序修补到方法生成器的跨代改进.md)。
