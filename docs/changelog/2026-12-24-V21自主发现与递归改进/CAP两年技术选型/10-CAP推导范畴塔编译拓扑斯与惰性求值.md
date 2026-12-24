# CAP 推导、范畴塔、编译、拓扑斯与惰性求值

台北时间 2026 年 12 月 24 日，星期四　·　[专题总览](00-CAP的生态地位与两年核心选型.md)　·　[原生 GAP](09-原生GAP的数学算法与运行机制.md)　·　[里程碑](11-V21两套四里程碑与生产源码逐项核验.md)　·　[四层构造](12-世界认知方法与生成器的可计算构造.md)　·　[选型裁决](13-两年选型与同题验证方案.md)

本篇逐条追原生 GAP 上的 Categories, Algorithms, Programming（范畴、算法与编程，CAP）。第六方向 GAP 本身另见第 09 篇。下列结论来自源码、上游示例及测试文本。未用示例输出代替本地运行。

## CAP 核心如何把声明转成可执行方法

| 环节 | 源码行为 | V21 对应工作 |
|---|---|---|
| 声明 | [创建规则](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L29-L96)核对目标登记、函数参数、前件格式，拒绝直接以自身为前件。前件可指定另一范畴的取得方式 | 先给运算一个确定含义。用途、作用范围、时间和读权限不能只写在注释里 |
| 核查 | [原生版本的静态扫描](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L98-L115)从函数中寻找运算符号，与声明不符时输出警告。[适用条件](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L120-L151)若是性质，先检查该性质是否已知 | 保留声明、静态发现和实跑读取三份记录。静态扫描可能漏掉间接调用，也可能包含未走分支 |
| 普通推导 | [默认额外权重为 1](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L303-L328)。[候选总权重](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L384-L426)为规则额外权重加各前件权重乘登记次数之和。必要前件缺失时此候选不可用 | 可直接用来回答已登记原语能推出什么。重复前件若运行时共享，只按这条公式会多计成本 |
| 更新 | [比较当前实现和新推导](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L435-L474)，同价派生规则考虑登记顺序，权重变化触发下游 | GAP 方法等级、CAP 静态权重和真实控制收益是三个不同判断。不要互作置信度 |
| 定型 | [先传播普通规则，再查最终规则的正负前件](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L782-L858)。[最终规则组可能触发更便宜的普通规则，再安装普通结果](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L872-L924) | 负前件涉及当前可用方法集合。新增原语后需要重新求解受影响版本，不能只追加一个结论 |
| 版本边界 | [通用运算安装入口拒绝已定型范畴](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/InstallAdds.gi#L25-L44)。[定型前覆盖实现](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/InstallAdds.gi#L139-L160)清相应预编译缓存项 | 每个候选版本重新创建需要的范畴实例。在未通过验证的试验中，隔离全局注册表，避免学习污染对照 |

### 一个必须加入验收的反例

[CanCompute](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/CAP.gi#L658-L672)检查给定名称是否是 CAP 运算，并查该范畴的运算表是否绑定了这个名字。上游[线性范畴同态结构证明测试](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/tst/300_proof_hom_structure_for_linear_categories.tst#L36-L73)给两个底层原语放入一调用就报错的实现，定型后仍断言五个派生运算已登记。这样做服务于抽象证明，允许在原语处停止展开。它说明如下四个问题要分开回答。

1. 能否组成方法计划。检查前件、适用条件及是否有不依赖自身的起点。
2. 对当前输入是否能完成。执行并检查命令、类型、来源、输出及失败原因。
3. 结果是否符合数学契约。独立检查交换图、完整性和必要的逆向还原。
4. 对真实决策是否有用。检查正式消费者、不同选择、实际派发和后续效果。

### V21 为什么不能直接把方法表交给最低权重

[按位置分组的三种投影](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/EffectConstruction.jl#L93-L126)都产出同名的分组类型，却分别按全部位置、按列、按行分组。例如两个同行异列的像素，按行得一组，按列得两组。三者都能通过各自的完整性验证。[当前逐一重绑生产者](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/EffectConstruction.jl#L129-L150)恰好保留了这些选择。若用一个最低权重结果覆盖其他两个，将把待检验的科学假设当成等价实现删掉。

先按所问结果、用途和证据义务划分候选。只有同一问题中能相互替换的实现才比较运行代价。对非等价的投影，先保留它们对公开前态作出的不同预报，再用后续真实结果修订。

## CategoricalTowers（范畴塔）能重复利用哪些结构

| 问题 | 可以调用的构造 | 必须保留的限制 |
|---|---|---|
| 将形状解释成不同数据 | [FunctorCategory（函子范畴）](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/FunctorCategories.gi#L680-L701)在该入口对支持的有限对象源取反范畴，再建预层。[例子](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/PreSheavesOfPathCategories.g#L15-L65)给两个环加入交换关系后原模型不再良定义，改用同一个变换及其平方通过 | 需要显式提供形状、值域和关系。观测上两条路径一次同答，不能直接写入路径相等公理 |
| 找到所有相容绑定 | [有限极限路径](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/PreSheaves.gi#L1865-L1891)、[骨架有限集的直积与等化子](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/PreSheaves.gi#L2053-L2068)、[阿贝尔同态取值范畴的直和与求核](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/HomStructure.gi#L174-L282) | 检查相应前提和实际安装结果。一个绑定须同时满足所有相关箭的约束 |
| 让输出成为新构造的输入 | [有限箭图分类器成为装饰基图](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/DecoratedFinQuivers.g#L6-L60)，新范畴再求分类器。[切片中分类器与分类态射](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/SliceCategories/gap/SliceCategory.gi#L672-L722)需要不同前件 | 保留基图投影与来源。存在分类器对象不足以声明能还原每个子对象 |
| 多维偏序 | [薄范畴加骨架条件](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LocalesForCAP/gap/Poset.gi#L8-L19)给出偏序。[上游两个互逆对象的例子](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LocalesForCAP/examples/PosetOfCategory.g#L8-L37)取偏序后只剩一个对象 | 丢失不同对应、不同来源和不同路径的细节。只把偏序作为用途视图，保留原见证 |
| 对作用建模 | [LeftActionsCategory（左作用范畴）](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/ActionsForCAP/gap/ActionsCategory.gi#L29-L52)的此实现要求底层已定型、具幺半结构并且可加 | 有限公开动作及状态集合通常没有给定加法。不能把游戏动作直接送入这个构造器 |

另一条更深的上游路径是[自由范畴、整数线性化、关系商、加性闭包、Adelman 范畴、惰性封装](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/examples/SnakeInFreeAbelian.g#L6-L38)，然后[组合核、余核、广义态射和伪逆得到连接态射并导出计算图](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/examples/SnakeInFreeAbelian.g#L49-L117)。这能说明多层计算表达式真实存在。它未单独证明整张图在任意输入上已完成求值。

## CompilerForCAP（范畴算法编译器）的正确调用范围

- [整类预编译入口](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/PrecompileCategory.gi#L9-L44)要求常规函数构造器，每次创建新实例，支持暂缓定型和关闭已有预编译。[运算编译](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/CompileCAPOperation.gi#L6-L50)按范畴实例及运算名查缓存。
- [实际变换](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/CompilerForCAP.gi#L985-L1022)包括内联、外提、去重及类型推断。该处昂贵循环运算提取调用被注释，不能据函数存在就声称该优化在此生效。
- [官方使用约束](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/doc/Usage.autodoc#L34-L95)要求纯函数，解析可能绕过运算缓存与前置函数。原来空遍历不读的越界位置，外提后可能被读。递归调用没有通用环检测，参数范围需要另证。[相等属性值的来源选择](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/doc/Usage.autodoc#L140-L147)还可能改变追溯路径。
- [重新生成并比较](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/PrecompileCategory.gi#L371-L403)检查文件内容。还要核对同一输入下的值、边界错误、读取集合、必要见证与权限。[V21 现有纯调用规范化](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/CalculationMethods.jl#L75-L105)已经会按全部输出线复原读者顺序，迁移后同样要保留。

建议进入编译的首批任务为装饰图端点校验、给定绑定的交换条件、固定投影下的计数。发令、读下一帧、改变授权、时间采样、追加真实证据和提交生成器版本留在编译边界外。

## Toposes（初等拓扑斯）能做什么

**用一个关系回答一次具体查询。** [上游左纤维示例](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/examples/LeftFiberMorphism.g#L4-L17)取两个元素与三个元素的集合，普通结果的定义域大小为 128，余域大小为 8。[派生方法](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/gap/ToposDerivedMethods.gi#L1123-L1183)通过幂对象、积、求值和转置得到关系切片。若把两集合看成动作和效果，六个可能关联给出 64 份关系，每份又有两个动作可查，共 128 个输入。三个效果有 8 个子集。V21 若只问已知一份关系的一个动作，就可直接读取其有效边索引。通用态射的数学语义可作参照，无须物化所有可能关系。

**局部闭包与证据强弱分开。** [Lawvere–Tierney Topology（劳维尔–蒂尔尼拓扑）](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/gap/ToposDerivedMethods.gi#L1429-L1468)的此算法枚举分类器自态射，再查幂等、保真、保持合取。[有限集实例](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/examples/LawvereTierney.g#L8-L19)列出恒等与恒真两种。恒真满足这些公理仍会抹掉区别，故必须另测对预测、行动和反例的影响。未知、有冲突和已观察为假须由独立证据结构表达。局部闭包也不能从零生成观测。

**重写需要规则、匹配与见证。** [Double Pushout Rewriting（双推出重写）](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/gap/DPO.gi#L8-L33)先求推出补，再作推出并返回相关映射。[箭图示例](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/DPO_Quivers.g#L3-L25)预先给出匹配与规则。迁移对照须从原始编号重建保留部分、删除集合、新增集合和外部连接。比较结果图同构还不够，检查同一事件和每条保留箭的来源是否一致。匹配发现、删除合法性、候选规则的因果解释与撤销属于不同工作。

## LazyCategories（惰性范畴）的四类反例

| 常见假设 | 源码说明 | 对照时要检查什么 |
|---|---|---|
| 声明为惰性就不会提前计算 | [对象与态射可保存操作和参数](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L464-L548)，列表返回路径会触及底层。[良定义检查](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L824-L873)可能强制求值 | 区分创建、首次强制、复用和失败，分别计时 |
| 缓存选项打开就都能复用 | [默认 cache 为真](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L432-L444)，[该分支反而停用输入范畴和包装范畴的运算缓存](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L817-L820)。[设置函数](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/CAP.gi#L536-L580)确实改动实例。[EvaluatedCell](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gd#L53-L82)另属 GAP 属性 | 对照组不能共享底层实例。同一对象二次读取、重建等值表达式、只改一份来源分别测量 |
| 数学相等就是同一份事件 | [上游例子](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/examples/TerminalCategory.g#L58-L107)表示相等为假，同余为真，等号也为真。[相应判定](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L964-L1006)区分构造与底层值 | 事件身份、构造表达式相同、数学同余、当前用途下同答各自登记。合并计算时保留多份支持 |
| 计算图可充当完整日志 | [局部简化](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L652-L700)可消掉恒等、零复合等。[依赖图](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/ToolsUsingDigraphs.gi#L8-L65)会合并相等节点。[求值计数](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L11-L49)在实际计算完成前增长 | 在化简前保存尝试和来源，求值后另记成功、失败及消费者。不能以图节点数估算所有尝试 |

**惰性包装与整类预编译不能直接串接。** [该版本的惰性构造器无条件定型](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L1221-L1225)，与本篇所列整类预编译的延迟定型要求冲突。给它简单套一层函数仍不能通过构造器检查。先在支持该接口的底层范畴预编译纯运算，上层另建惰性表示。是否真的省时需在相同结果要求下检验。

## 把以上机制合成一个可检验的方法选择过程

```text
选择实现（问题，已经封存的数学结构，当前用途）
    将不同用途、不同分组语义和不同证据义务分开
    对每个语义确定的问题，枚举已声明原语与可满足的推导
    检查结构前提、参数范围、输入权利和失败条件
    将同一版本内纯且相同的必需子计算合并，保留所有来源
    在需用处强制求值，记录预期与实际的首次差异
    按同题的实际完整费用比较，未测量保持未定
    若答案或行动发生变化，转入新假设验证，禁止按优化直接发布
    若输入证据失效，撤销关联值和资格，重建受影响的推导
```

这段是建议的 V21 算法。CAP 原生已提供条件检查、方法推导、部分解释、惰性和专门化。自动产生未登记的规则、证明改写保留指定用途、处理真实世界反证和更换生成器，需要独立实现。
