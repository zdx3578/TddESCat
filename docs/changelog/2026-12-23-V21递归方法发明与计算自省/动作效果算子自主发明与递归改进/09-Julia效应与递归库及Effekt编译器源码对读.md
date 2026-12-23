# Julia 的效应、递归模式与 Effekt 编译器，哪些能用于 V21

[返回统一实施计划](08-从动作差分到算子发明与生成器递归改进的Codex统一实施计划.md) · [递归模式与算子合成](04-九种递归模式与展折算子合成.md) · [Effekt 原文与空答反例](07-Effekt效应递归与可检验的计算自省.md)

2026 年 12 月 23 日，星期三，台北。本文是里程碑 3 的源码证据与选型附录。实施次序只看第 08 篇。实现以 [29d83103](https://github.com/zdx3578/TddESCat/commit/29d83103b894f10623ea7d70664db305b7dee3e2) 为准。下列“可调用”指已经定位到可复用的公开接口。本次没有安装包、改变锁文件、运行 Julia 或 Effekt、重放记录或测试游戏。

**结论。** 主求解器保留 Julia。用现有类型化程序生成方法，把“需要询问什么”和“怎样求出答案”分开。优先验证 ChuiCore 的有限递归，拿 Effekt 的作用域与恢复语义做设计约束。真实动作、证据有效性、用途授权、独立验证和成本结算仍由现有宿主掌握。没有查到一套同时原生覆盖九种模式、词法效应检查、可撤证续算和生成器改进的 Julia 库。

## 一　先分清四件常被混称为效应的事

1. **Action Effect（动作效果）**是外部世界真的变了什么。证据来自公开观测和实际回执。处理器不能通过重复执行内部程序制造新实收。
2. **Algebraic Effect（代数效应）**是程序向上下文提出的一项有类型的操作请求。**Effect Handler（效应处理器）**解释操作，决定交回什么以及如何继续。**Delimited Continuation（有界续延）**只包含请求点到所属处理边界之间的剩余计算。
3. **Effect Analysis（效应分析）**是编译器为优化分析可观察副作用、异常和终止性等性质。Julia 的 [Effects 记录](https://github.com/JuliaLang/julia/blob/15346901f0039751c5488744f1f62de7d87510a8/Compiler/src/effects.jl#L119-L147) 与 [@assume_effects 宏](https://github.com/JuliaLang/julia/blob/15346901f0039751c5488744f1f62de7d87510a8/base/expr.jl#L764-L792) 不能捕获续延，更不能授权读取证据。不能用纯度承诺隐藏有状态的测量。
4. **Recursion Scheme（递归模式）**规定怎样处理递归子位置。相同模式可以解释成求值、依赖分析或程序改写。单子版本可以顺序组合计算，仍要单独规定哪个处理器响应、是否允许暂停，以及以后怎么撤销旧答案。

本次检索覆盖 Julia General 注册表、作者注册表、GitHub 公开仓库、Julia 与 Effekt 官方资料、JuliaCon 资料及相关论文。以公开符号、实际函数体、上游测试和项目依赖交叉确认。按名称搜索会漏掉仅在内部文件实现的模式，也会命中同名的统计包。以下是截至本次核对找到的项目，不能据此断言其他实现不存在。

## 二　最接近目标的 Julia 实现是 ChuiCore.jl

[ChuiCore 源码快照](https://github.com/bonmac/ChuiCore.jl/tree/a4f86e79fae93a07b113bae650c5b7d77c33e224) 为 2026 年 10 月 27 日的公开提交，[版本 0.0.1](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/Project.toml#L1-L30)，[MIT 许可](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/LICENSE#L1-L21)。[模块入口](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/ChuiCore.jl#L18-L35)实际装入递归和自由单子文件。[公开名称表](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/names.jl#L43-L49)标为 public，建议限定模块名称调用，不依赖默认导出。

### 九种递归模式逐项核对

| 递归模式 | 具体计算 | 接入 V21 时还缺什么 |
| --- | --- | --- |
| [Catamorphism（折叠）](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L190-L221) | `cata` 把一层子位置替换成递归结果，交给合并函数 | 由我们定义带完整性、读域和证明的摘要，不把空表当否定 |
| [Anamorphism（展开）](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L223-L253) | `ana` 把种子拆成一层，递归生成子项，支持自定义装配 | 子题下降、角色绑定和缺证等待 |
| [Hylomorphism（展折复合）](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L255-L281) | `hylo` 对生成层映射子问题，再直接合并 | 可先比较纯有限树。效应顺序与图共享另核 |
| [Paramorphism（保留原结构折叠）](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L283-L319) | `para` 同时交付原孩子和处理后的孩子 | 原引用可能继续变化，冻结输入版本和证明后才能用于修订 |
| [Apomorphism（复用展开）](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L321-L356) | `apo` 用 `Done` 接旧子树，用 `More` 继续展开 | 已有子树的授权、读域和撤证复查 |
| [Histomorphism（历史折叠）](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L358-L392) | `histo` 回传含更深注释的层，最后取根值 | 结构历史不自动对应真实时序，明确截止时刻，禁止未来读 |
| [Futumorphism（多层预展开）](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L394-L424) | `futu` 递归解开 `Emit` 的预制层，遇 `More` 才求下一个种子 | 可以预组装程序，不预填未来动作回执 |
| Zygomorphism（辅助折叠） | 所查公开接口未见专用函数。先用 `cata` 返回辅助与主结果的配对 | 辅助量只读子辅助，主量可读两者。双向依赖另求不动点 |
| Chronomorphism（历史折叠与预展开复合） | 未见专用函数。以 `futu` 物化再 `histo` 复核，另构造融合版 | 融合版递归处理预制层并回传后代注释。比较两条路径的答案、顺序、保留量和栈深 |

**七种有独立函数，另三种单子变体不增加这个计数。** [cataM、anaM、hyloM](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L426-L544) 要求能遍历一层结构，利用单子串联计算。以 `hyloM` 为例，先运行产生一层的计算，对孩子执行 `traverse`，再把已组合的子结果送入合并计算。它比直接使用回调更接近我们的实验目标。

### 三个会改变技术选择的源码事实

**首个失败不会自动省去所有兄弟。** [数组遍历](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/classes/instances.jl#L30-L48)循环中仍构造各子的计算。[上游单元测试](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/test/schemes_unit_tests.jl#L156-L185)规定左边除零失败时仍调用四次，包含右侧叶，只省掉父级加法。构造计算与执行其中的外部请求也要分开计量。数组候选的组合可能产生笛卡尔积，逐个追加还会复制累计前缀。需要按用途提前停止时，[顺序 foldxl 的停止标记](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/transducers/folds.jl#L30-L43)适用于线性流，树和共享图仍需能在请求下一子项之前作决定的游标。

**循环解释器和递归解释器有不同边界。** [Pure 与 Impure](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/free.jl#L231-L285) 表达完成值或一项指令和余下计算。[liftF、chain 与续延队列](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/free.jl#L331-L376)可把原始请求组成程序。[interpret 与 cohandler](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/free.jl#L379-L425)在循环中每次取得一项答复并继续，能按操作族选择解释器。[foldfree](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/free.jl#L459-L502)可解释到会失败或分支的目标单子，严格目标的深链有栈风险。队列装有可调用对象，不能直接作为公开证据版本可重验的跨进程恢复记录。循环解释一串指令也不保证递归构树时栈深恒定。

**先接一种自有层。** [project 与 Fix](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L39-L76)允许自有节点暴露一层。[上游自定义层](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/test/schemes_fixtures.jl#L97-L114)及[过滤下推测试](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/test/schemes_unit_tests.jl#L189-L215)用普通折叠求值，保原折叠改写，再用普通折叠复核。原孩子逐层决定改写，两层下推要跑两遍。[性质测试](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/test/schemes_laws_tests.jl#L5-L83)还比较了展开后折叠与直接展折。V21 的 `Call.children` 元素是 `ConceptTerm`，不能直接填入布尔值、来源集或待求子题。拟在验证端做一层视图，只替换递归子位置，操作名、端口次序、重复出现位置、作用域和版本固定。不要全局改写 Julia 数组的映射语义。

### 一次能落到函数签名的对照

按[单子展折复合的调用顺序](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/schemes.jl#L515-L544)、[自由程序的构造样式](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/free.jl#L331-L348)及[解释循环](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/src/schemes/free.jl#L412-L418)设计下列连接。它是拟议的调用伪代码。`提出展开`、`提出合并`、`只读解释` 由验证端提供，本次未运行，不能当作已经互操作。

```text
例程 提出展开（待解范围）＝ ChuiCore.liftF（请求一层结构（待解范围））
例程 提出合并（含子答的一层）＝ ChuiCore.liftF（请求用途合并（含子答的一层））
待解释程序 ＝ ChuiCore.hyloM（ChuiCore.FreeTag()，提出合并，提出展开，冻结的根范围）
核验结果 ＝ ChuiCore.interpret（只读解释，待解释程序）
```

`FreeTag` 指定展开和合并都返回尚待解释的程序。`liftF` 提出一条操作。展开请求的答复是一层可遍历结构，须为叶、单子项和多个有序子项定义 `traverse`，不将常量或元数据误当孩子。合并请求的答复是声明用途下的摘要。`interpret` 把操作交给处理函数，只把其返回值送入续延。因此单纯把“等待”作为处理函数的普通返回值，可能让余下程序把等待当成答案继续运行。需要跨证据版本暂停时，仍由 V21 显式解释状态和继续位置。

**一条必须保留的顺序反例。** 根有左叶和右叶，每次展开和合并各写一条有顺序的观察。完整展开再折叠时，右叶的展开先于左叶的合并。按上述自由程序的从左到右串联，直接展折先合并左叶，再展开右叶。即使根的数值完全一致，有序日志也不同。若合并修改了右叶将读取的状态，数值也可能不同。必须先证明两步可交换，或将次序纳入新程序的声明和验收。该例是按源码推演的检验条件。

### 注册表与依赖核对

- [README 的预发布说明](https://github.com/bonmac/ChuiCore.jl/blob/a4f86e79fae93a07b113bae650c5b7d77c33e224/README.md#L6-L18)与作者注册表不同步。[ChuiRegistry](https://github.com/bonmac/ChuiRegistry/blob/c81dc0c164adc64ad6cec6f077561a02f3f55610/Registry.toml#L1-L7)已登记 ChuiCore，[版本表](https://github.com/bonmac/ChuiRegistry/blob/c81dc0c164adc64ad6cec6f077561a02f3f55610/C/ChuiCore/Versions.toml#L1-L2)给出 0.0.1 的源码树标识。树标识与提交标识不能互换。General 在本次固定快照的标准包路径未查到它，不能假设默认项目可直接安装。隔离对照固定本篇的提交，记录解析出的源码树。
- V21 的 [项目约束](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/Project.toml#L23-L42) 与 [锁文件](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/Manifest.toml#L1-L5)均指向 Julia 1.12.6。ChuiCore 的四个必需依赖与锁文件逐项静态相容，分别是 [Compat 4.18.1](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/Manifest.toml#L192-L196)、[CompositionsBase 0.1.2](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/Manifest.toml#L215-L219)、[ConstructionBase 1.6.1](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/Manifest.toml#L224-L228) 和 [PrecompileTools 1.4.0](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/Manifest.toml#L689-L693)。这不构成已解析、能导入或运行更快的证据。先在独立原生项目复核，生产环境本轮不新增依赖。
- [ChuiTypes 的上游适配](https://github.com/bonmac/ChuiTypes.jl/blob/71a7fdd14c0df17ed043768941882ef0f2b70b0b/src/upstream.jl#L1-L20)仍使用本地占位泛型。[操作与类型](https://github.com/bonmac/ChuiTypes.jl/blob/71a7fdd14c0df17ed043768941882ef0f2b70b0b/src/effect/types.jl#L7-L55)、[解释循环](https://github.com/bonmac/ChuiTypes.jl/blob/71a7fdd14c0df17ed043768941882ef0f2b70b0b/src/effect/interpreter.jl#L63-L190)和[失败与清理](https://github.com/bonmac/ChuiTypes.jl/blob/71a7fdd14c0df17ed043768941882ef0f2b70b0b/src/effect/interpreter.jl#L242-L310)值得参照，不能据同一作者就断言可与 ChuiCore 互通。[ChuiFrames 局部优化器](https://github.com/bonmac/ChuiFrames.jl/blob/75e10b7c58b1aab53c79866ea37b4f10d9438ec4/src/lazy/optimizer.jl#L8-L46)也有记录改写和不收敛的做法，[其折叠适配](https://github.com/bonmac/ChuiFrames.jl/blob/75e10b7c58b1aab53c79866ea37b4f10d9438ec4/src/engine/upstream.jl#L356-L399)仍是局部实现。

## 三　处理器与相邻工具的复用边界

**Freer Monad（更自由单子）**将一次未解释操作与答复后要继续的计算分开存储。**Continuation-Passing Style（续延传递风格）**显式传递剩余计算。**One-Shot Resumption（单次恢复）**把同一个恢复点的消费限制为至多一次。下面几种实现各自提供其中一部分能力。

| 项目及源码 | 实际执行逻辑 | 采用范围与排除原因 |
| --- | --- | --- |
| JuliaFunctional/ExtensibleEffects.jl 1.1.1，[核心](https://github.com/JuliaFunctional/ExtensibleEffects.jl/blob/2fed97070d00c5c83709814d88787ea2d6cb107b/src/core.jl#L13-L82)、[处理器](https://github.com/JuliaFunctional/ExtensibleEffects.jl/blob/2fed97070d00c5c83709814d88787ea2d6cb107b/src/effecthandler.jl#L7-L79)、[状态实例](https://github.com/JuliaFunctional/ExtensibleEffects.jl/blob/2fed97070d00c5c83709814d88787ea2d6cb107b/src/instances.jl#L298-L316) | 计算保存操作和续延序列。先解释内层，当前层不匹配时把操作传给外层，并在恢复处重新装入当前处理器。状态处理器以新状态继续。未完全解释的请求可能作为值返回 | 适合独立核验嵌套、转交和重新安装。V21 外层必须拒绝未解释请求直接成为答案。[项目](https://github.com/JuliaFunctional/ExtensibleEffects.jl/blob/2fed97070d00c5c83709814d88787ea2d6cb107b/Project.toml#L15-L22)与[General 登记](https://github.com/JuliaRegistries/General/blob/a0f43c866381ee8b5a4317370461ac9366d2f590/E/ExtensibleEffects/Compat.toml#L1-L7)均限制 Compat 为 2.1 至 3 系，和当前锁定的 4.18.1 以及 ChuiCore 的 4.10 起要求不相交。不要为实验改生产依赖 |
| MikeInnes/Effects.jl 0.1.0，[捕获和恢复](https://github.com/MikeInnes/Effects.jl/blob/06415fbb0e0ce0180247780a4f0292df7d700059/src/handler.jl#L3-L28)、[候选分支](https://github.com/MikeInnes/Effects.jl/blob/06415fbb0e0ce0180247780a4f0292df7d700059/src/list.jl#L12-L27)、[中间表示改写](https://github.com/MikeInnes/Effects.jl/blob/06415fbb0e0ce0180247780a4f0292df7d700059/src/cps.jl#L77-L95) | 将请求与续延封装，按匹配类型循环处理，恢复时递归重装。借助 IRTools 改写特定调用 | 读其控制语义，避免对整个求解器隐式改写。General 的 [Effects](https://github.com/JuliaRegistries/General/blob/a0f43c866381ee8b5a4317370461ac9366d2f590/E/Effects/Package.toml#L1-L3) 指向 beacon-biosignals 的同名统计包 |
| kirawasielewska/OneShotEffects.jl，[共享栈](https://github.com/kirawasielewska/OneShotEffects.jl/blob/35318098d69c41025e867a07f73d45d5be8659d5/src/effects.jl#L23-L24)、[转交与恢复](https://github.com/kirawasielewska/OneShotEffects.jl/blob/35318098d69c41025e867a07f73d45d5be8659d5/src/effects.jl#L61-L123)、[任务驱动](https://github.com/kirawasielewska/OneShotEffects.jl/blob/35318098d69c41025e867a07f73d45d5be8659d5/src/effects.jl#L134-L194) | 使用 Julia 任务、父任务表和显式切换 | 可对照单次恢复。所查实现的栈和父表为模块级可变对象，不能承担多局隔离、持久恢复或唯一消费证明 |
| [Minijyro.jl 采样点回放](https://github.com/treigerm/Minijyro.jl/blob/f34a24b57006dd224bb733af54f6a12dcc35080e/src/handlers.jl#L62-L79) 与 [枚举](https://github.com/treigerm/Minijyro.jl/blob/f34a24b57006dd224bb733af54f6a12dcc35080e/src/handlers.jl#L206-L220) | 概率程序按采样点重放并探索多种可能 | 可借鉴事件地址和探索队列。缺少实收不能改为再次采样 |
| [ResumableFunctions.jl 1.0.8 状态结构](https://github.com/JuliaDynamics/ResumableFunctions.jl/blob/60268086ff9e5bf338c126bcbd7220a865c5e27e/src/macro.jl#L117-L158)、[代码生成](https://github.com/JuliaDynamics/ResumableFunctions.jl/blob/60268086ff9e5bf338c126bcbd7220a865c5e27e/src/macro.jl#L222-L238) | 通过宏把生成器局部变量与程序位置放入有限状态机 | 可用于独立的只读迭代器。正式续算要记录域版本、权限、已结算位置及恢复资格 |
| [Libtask.jl 0.9.19 暂停限制](https://github.com/TuringLang/Libtask.jl/blob/891b39a3dc5a3a31572fe65295f7aa548cbf8395/src/copyable_task.jl#L366-L381)、[复制和消费](https://github.com/TuringLang/Libtask.jl/blob/891b39a3dc5a3a31572fe65295f7aa548cbf8395/src/copyable_task.jl#L499-L518) | 可复制任务。活动异常处理或动态作用域内不能到达特定暂停操作，复制涉及深拷贝 | 不复制真实执行上下文。复制内存不撤销提交，亦不构成世界回滚 |
| [Julia 作用域值](https://github.com/JuliaLang/julia/blob/15346901f0039751c5488744f1f62de7d87510a8/base/scopedvalues.jl#L11-L21)、[绑定](https://github.com/JuliaLang/julia/blob/15346901f0039751c5488744f1f62de7d87510a8/base/scopedvalues.jl#L214-L229) | 动态作用域沿调用和任务传播。V21 已用 [ScopedValue](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptConstruction.jl#L1598-L1600) | 直接复用只读诊断关联标识。能力实例、单次票据和可变证据不可通过隐式继承授权 |

### 递归遍历、重写及元编程

| 项目 | 可复用部分 | 为什么不能包办整个问题 |
| --- | --- | --- |
| [AbstractTrees.jl 0.4.5 顺序遍历](https://github.com/JuliaCollections/AbstractTrees.jl/blob/27e2832638b116c26a20691822c9ed9bdf07cbc1/src/iteration.jl#L107-L213)、[映射树](https://github.com/JuliaCollections/AbstractTrees.jl/blob/27e2832638b116c26a20691822c9ed9bdf07cbc1/src/iteration.jl#L433-L503) | 已在 [锁文件](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/Manifest.toml#L23-L26)，验证端可按前后序导出独立遍历和节点计数 | 树上出现次数不同于共享图实际求值次数。直接导入须在相应项目声明依赖 |
| [Functors.jl 结构映射](https://github.com/FluxML/Functors.jl/blob/27b808854fa60920ee1f774d63b56e988b2572de/src/maps.jl#L3-L24)、[路径缓存](https://github.com/FluxML/Functors.jl/blob/27b808854fa60920ee1f774d63b56e988b2572de/src/walks.jl#L164-L205) | 结构分解与重建，适合与上下文无关的只读变换 | 路径版仍按对象查缓存，递归返回后才写入。不能以对象身份合并不同角色、用途和时点的调用 |
| [Transducers.jl 的 ReduceIf](https://github.com/JuliaFolds2/Transducers.jl/blob/d1d9747025389956a325e33541dc21b19a8a7df6/src/library.jl#L1720-L1731) | 当前输入送入下游后按谓词发出归约结束信号，适合顺序流基准 | 谓词读单条输入。累计充分性要显式维护。归约完成不保证证据域完整 |
| [Pollen.jl 的 cata 与 catafold](https://github.com/lorenzoh/Pollen.jl/blob/ba3dde89c5e3ee66d547fe282a4562da53273404/src/xtree/xtree.jl#L125-L150)、[Vizagrams.jl 的场景折叠](https://github.com/davibarreira/Vizagrams.jl/blob/1d9923a5aa87376acb82924ecd361f023f6dc919/src/trees/freemonad.jl#L16-L66) | 领域树中的后序改写、传递状态与解释 | 分别耦合文档树、图形结构，借算法，不引入应用层 |
| [TermInterface.jl 的参数顺序](https://github.com/JuliaSymbolics/TermInterface.jl/blob/894ab15c489c3cbd581b4028a8274e7cf0a8c977/src/TermInterface.jl#L84-L119)、[节点重建](https://github.com/JuliaSymbolics/TermInterface.jl/blob/894ab15c489c3cbd581b4028a8274e7cf0a8c977/src/TermInterface.jl#L134-L170) | 适配项检查工具 | 参数可能无序。重建后要核对返回类型、端口、出现次数与权限。[Rewriters 0.1.2](https://github.com/JuliaSymbolics/Rewriters.jl/blob/10c502c942e8502b80afe70934e3b7a273b5fe48/Project.toml#L8-L14)要求旧版接口。[SymbolicUtils 的 Walk](https://github.com/JuliaSymbolics/SymbolicUtils.jl/blob/f0c12a5595953f27edf16213b71558dfa216b61c/src/rewriters.jl#L393-L424)相应方法专门匹配自身符号类型，其余可能原样返回 |
| [GATlab 0.2.4 的 functor](https://github.com/AlgebraicJulia/GATlab.jl/blob/0944af7765b404c97f92b9909a56bb2535146caf/src/models/SymbolicModels.jl#L565-L591) | Generalized Algebraic Theory（广义代数理论）可给纯项定义多种解释。匹配自定义项时收到整个表达式，通用分支才先递归子项 | 自定义解释必须决定怎样遍历，不能假定拿到的是折叠值。不能把未检查的效应与纯项一起归一化 |
| [Catlab 0.17.6 编译](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/programs/GenerateJuliaPrograms.jl#L47-L90)、[生成元绑定](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/programs/GenerateJuliaPrograms.jl#L167-L176)、[直接解释](https://github.com/AlgebraicJulia/Catlab.jl/blob/ca2b685bdc5fb7507460a42e8dc4aa3b5d202a32/src/programs/GenerateJuliaPrograms.jl#L213-L235) | 已有依赖可比较纯态射的字典解释和表达式生成。先导出已验纯构造 | 未绑定头可生成裸符号调用，显式绑定也要核验实际模块及函数。用白名单全覆盖，检查生成表达式。生成程序无权提交、读任意文件或调用任意函数 |
| [RuntimeGeneratedFunctions 0.5.27 函数体](https://github.com/SciML/RuntimeGeneratedFunctions.jl/blob/e071c71c52a27cd6ba7ae7f64ccadd08e0cb087f/src/RuntimeGeneratedFunctions.jl#L65-L76)、[模块初始化](https://github.com/SciML/RuntimeGeneratedFunctions.jl/blob/e071c71c52a27cd6ba7ae7f64ccadd08e0cb087f/src/RuntimeGeneratedFunctions.jl#L382-L415) | 现有 Catlab 采用的生成函数后端。仅当重复执行节省覆盖编译成本时，编译封闭的纯子图 | 函数体缓存不能当作某次世界答案仍有效的证明。不可把动态历史或撤证信息嵌成编译期常量。直接依赖和已间接安装须分清 |
| [AlgebraicRewriting 0.5.0 双推出](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/rewrite/DPO.jl#L22-L29)、[调度解释](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/schedules/Eval.jl#L31-L76) | 复用候选图编辑与结构验证。V21 的 [自然性与接口检查](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/CategoryBackend.jl#L200-L230)保留 | 双推出底层检查参数默认关闭，须显式检查。调度记录可能深拷贝，超步可只警告并返回轨迹。不能按“有轨迹”认定完成。结构合法还要核验读写顺序和撤证 |

**先复用现有依赖，再按证据加包。** 当验证器需要 ChuiCore 时，固定到隔离的 Julia 项目。不要同时解决旧效果栈的依赖。若确需第二实现对照，ExtensibleEffects 放在不同项目，交换冻结输入及规范化输出。所有生产判断在 Julia 现有项目内部完成。上游示例与论文不提供 V21 的性能结论。

## 四　Effekt 的数学和编译器究竟给了什么

### 先学会用同一种接口算两件事

Marvin Borner 在 2026 年 4 月 20 日的 [Effectful Recursion Schemes（带效应的递归模式）](https://effekt-lang.org/blog/recursion-schemes/) 演示了折叠、保原折叠、展开、展折复合。[原文源码](https://github.com/effekt-lang/effekt-website/blob/ee3d04df9481c47539c8ed49c551a247f35d1cc0/_posts/2026-04-20-recursion-schemes.md#L307-L378) 的两个处理层分工值得照着推一遍。生成器发出“一层结构”，里面的孩子还只是种子。内层处理器分别求解这些种子，再把装有孩子答案的那一层交给外层。外层选用不同代数，可以得到结果、解释或其他结构。历史折叠和预展开留作练习。文章没有示范自主发现接口、反例修订或计算自省。

用共享来源计数推一遍。**Coalgebra（余代数）**把待查范围分成子范围。**Algebra（代数）**把子结果按用途合并。只有一个来源同时被两处引用时，子计数都是一，与两个不同来源各被引用一次的情况完全相同。父层若需去重，必须让子结果能辨别交叠，例如带来源身份的集合，先并再取大小。若只问存在，两个布尔值取或就足够。若证得两个范围按来源互斥，可用加法。集合比计数强，但维护集合可能更贵。由此得到三份独立检验义务。

- **保真。** 对任一允许的父上下文，用摘要替换子结构后，答案、待证义务和必要来源仍可恢复。上下文包括以后可能被撤去的来源。只比较当前整数不足以证明保真。
- **可组合。** 等价子项放进同一合法构造后仍等价，才可在该用途取商。若子项等价、组合后不等价，拿父上下文作为反例细分。开放样本只给出观测等价。
- **可调度。** 集合并可以交换，不代表收集集合途中发出的“取下一个”“写日志”“提交动作”也能交换。先有可核对的展开再折叠，后验证融合。效应顺序影响结果时，纯展折定律不足以证明安全。

### 从操作解释到可检查的高阶展开

用 **Free Monad（自由单子）**的请求树作教学模型。一个程序或者交付值，或者提出一个带参数的问题，并说明每种合法答复接下去算什么。给终值和每个操作指定解释，就能递归解释整棵有限树。带等式的代数理论还要验证解释保持这些等式。这是受限语义模型，不能据此推断 Effekt 编译器实际构造了整棵树。

```text
解释（完成值，当前解释器）＝当前解释器的返回规则（完成值）
解释（请求，当前解释器）＝当前解释器的操作规则（请求的参数，恢复函数）
恢复函数（合法答复）＝解释（余下程序接收该答复，当前解释器）
```

最后一行规定 Deep Handler（深层处理器）的恢复重新进入同一处理边界。处理条款本身可以调用外层已显式绑定的服务。程序可以被中止，或在纯分支中重复恢复。V21 将涉及外部资格的继续位置限制为单次使用。可复制的纯推演永远不能生成多张实收票据。

**Higher-Order Effect（高阶效应）**把一段受约束的子计算作为参数。例如“在给定证据版本内运行这段递归，并记录它实际读取了什么”。[Hefty Algebras（高阶效应的模块化展开）](https://doi.org/10.1017/S0956796825100142) 在线发表于 2026 年 2 月 2 日，期刊卷标为 2025 年第 35 卷，文章 e25。可借其先展开高阶构造、再解释基础操作的分工。以下展开规则是 V21 提案。

1. 检查子程序的自由绑定、允许请求及结果类型。建立带版本的只读作用域，绑定操作实例，禁止接收任意 Julia 闭包。
2. 把受限子程序化为基础请求和显式继续位置。每次实际读取生成依赖，未读完的范围生成未决义务。挂起时封存这些义务，不能把暂停当退出。
3. 正常结束时复核证据和出口类型，只交付结果与必要证明。撤证、中止或版本更换都取消未消费资格。已支付的读取和已发生的外部动作保留。
4. 将直接解释高阶操作与展开后的执行对齐，比较结果、未知、授权边界、按因果排序的可见操作、撤证后的变化。内部准备步骤可多可少，差额计费。展开不能增加新权限，也不能让局部继续位置逃出所属边界。

### 从源程序跟到机器栈

以 [Effekt 编译器固定提交](https://github.com/effekt-lang/effekt/commit/a2b5c55710cd746759ac7c6bbc31c40825437faf) 对读[实现导览](https://effekt-lang.org/docs/implementation)。下表给出建议精读顺序和每一步要交付的 Julia 约束。

| 编译器位置 | 实际工作 | 迁移到 V21 的约束 |
| --- | --- | --- |
| [阶段次序](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/Compiler.scala#L225-L267)、[词法查找](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/typer/CapabilityScope.scala#L23-L55) | 先类型和良构检查，再显式化能力、标捕获并降到核心。隐式查找由内向外，歧义报错，允许推断的范围才可引入新能力参数 | 解析后记录具体提供者。缺失能力在生成时形成待满足约束，进入执行前仍缺少就拒绝。推断不授予读权限 |
| [处理块类型](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/Typer.scala#L240-L312)、[恢复类型](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/Typer.scala#L508-L542) | 被处理程序用到的能力扣掉本层提供的实例，再并入处理条款自己用到的能力。恢复接收操作答复，结果类型取自被包围的计算 | 同一接口可以绑定不同数据源。按实例和区域消去效应。即使内部读数已处理，处理器自己的外部请求仍须检查。区分一页答复和整题答案 |
| [作用域退出](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/typer/Wellformedness.scala#L128-L162)、[操作显式化](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/source/ExplicitCapabilities.scala#L33-L67)、[捕获标注](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/source/AnnotateCaptures.scala#L58-L65) | 检查作用域，对请求补具体接收者并标注捕获信息 | 生成的程序显式携带所需绑定，拒绝把局部能力、未消费票据或随时可访问当前世界的函数当作永久值存入方法库 |
| [建立处理边界](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/core/Transformer.scala#L399-L417)、[处理条款与恢复](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/core/Transformer.scala#L535-L623) | 核心变换以 Reset 建边界，以 Shift 捕获到边界为止的上下文，Resume 恢复。双向调用还有额外参数处理 | 先支持基础请求和显式展开的受限子程序。把继续位置做成可验数据，未知捕获或未经展开的双向调用不能发布。源码中的待办说明也不能当作完备证明 |
| [禁止优化条件](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/core/optimizer/StaticResumptions.scala#L9-L48)、[静态恢复改写](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/core/optimizer/StaticResumptions.scala#L92-L131) | 可静态确定的尾部恢复能消去部分控制开销。继续位置可能逃逸、边界被另用或不确定时，需防止把相同边界再次装入栈 | 只在不逃逸、无额外退出义务且效果顺序已核时消去恢复帧。优化前后分别解释，比较同一来源在中途被撤的结果 |
| [机器指令](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/shared/src/main/scala/effekt/machine/Transformer.scala#L394-L415)、[边界冲突](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/libraries/llvm/rts.ll#L620-L668)、[栈复用](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/libraries/llvm/rts.ll#L677-L705)、[栈复制](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/libraries/llvm/rts.ll#L799-L840) | 机器和原生运行库显式管理栈段、重复边界和共享栈复制 | 复用语义和反例。Julia 无需移植整套栈。采用不可变局部绑定和由宿主单独保管的消费记录，显式计量复制与验证代价 |

[Multiple Resumptions and Local Mutable State, Directly（多次恢复与局部可变状态）](https://doi.org/10.1145/3747529) 讨论的局部状态与多次恢复也提示了一个边界。局部探索状态能否复原，和宿主是否已经向外界提交，是两个独立问题。不能从“续延可复制”推出“实收可复制”。

### 推荐的原生差分验证

- 固定编译器提交、库版本、原生编译工具、配置文件和实际输入。按[原生构建入口](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/jvm/src/main/scala/effekt/Runner.scala#L415-L463)及[测试开关](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/effekt/jvm/src/test/scala/effekt/EffektTests.scala#L80-L91)，分别使用 `--backend llvm` 和 `--backend llvm --no-optimize`。先以[保存并再次使用恢复点的上游例](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/examples/pos/issue1510.effekt#L1-L25)核对两次与[上游期望 42](https://github.com/effekt-lang/effekt/blob/a2b5c55710cd746759ac7c6bbc31c40825437faf/examples/pos/issue1510.check#L1-L1)一致。这里给出的是上游预期，本轮没有运行。
- 从真实公开前缀导出有限有序层，逐项保留子位置、同一来源重复引用、声明的用途、合法读域、发生的撤证和截断位置。不要输出事后正确答案给被测程序。先独立实现四个原文构造，再用 Julia 对照七个现成模式与两项组合。没有独立实现的格子明确标为未覆盖。
- 三方独立解释。第一方从冻结公开材料按定义直接重建，不能借用新索引、缓存或生成器。第二方采用 Julia 领域程序，适用处另用 ChuiCore 复核。第三方采用手写 Effekt 参照，只对共同支持的语义比较。两套编译选项仅验证优化差异，不算两份独立证据。
- 比较规范化结果、未知、必要来源、消费顺序、恢复次数、版本失效和重开。必要证明可能不唯一，分别验其有效性，撤去各自见证再核结论。物理读取次数、构造次数、编译、峰值保留量和时间另表，不强求相同。发现分歧时保留最短可复现前缀，不能按多数票选答案。
- 三方只读。无工具链时如实记作未执行，不能用其他解释结果冒充 Effekt 通过。正式控制与真实动作验收仍以宿主实收为准。跨语言验证无权访问正在运行的会话。

## 五　V21 已有的程序生成能力和具体改造点

**Domain-Specific Language（领域专用语言）**在这里指有端口、类型、读依赖和程序项的表示。**Metaprogramming（元编程）**包括生成和改写这些程序项、生成方法调用、编译执行图。所查路径已有这些能力。Julia 的 [宏与生成函数](https://docs.julialang.org/en/v1/manual/metaprogramming/) 可以减少固定接口的样板代码。会随公开证据变化的决策必须留在可重验的运行期程序中。已有 `compile` 命名也要按函数的实际返回值判断。

### 生成、检查与编译

| 具体问题及位置 | 当前逻辑 | 误用后果 | 实施接口 |
| --- | --- | --- | --- |
| 操作定义如何复用现有读数。[ConceptTerms.jl 3–39](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptTerms.jl#L3-L39) | `DimensionDefinition` 已定义角色、单位、版本、比较方式、程序、时钟、参考系、时相和许可用途，绑定与观测值属于调用 | 将现场值写入静态签名会记忆样本，把读权限当动作资格会越权 | 复用维度声明构造读操作。另查输入、答复、恢复责任和证据有效性。每次调用显式给出对象、截止与用途。读数不授予派发权 |
| 读集合能否还原请求次序。[ConceptTerms.jl 107–128](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptTerms.jl#L107-L128)、[OpenRelationPrograms.jl 1–49](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/OpenRelationPrograms.jl#L1-L49) | 类型推导去重读槽，开放程序保留同一槽位的多次出现，转回程序后再核对 | 读集合会丢失次数，出现两次也可能只计算一次 | 保留三份不同信息。静态授权看读集合，控制语义看有序出现及父子位置，计价看实际执行与消费。保留现有往返检查 |
| 反统一能否直接发明请求。[ConceptTerms.jl 225–262](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptTerms.jl#L225-L262)、[Library.jl 954–990](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/Library.jl#L954-L990) | 同形调用头必须同输入输出才能泛化。学习方法要求不同问题与不相交读取，复原两条原程序后比较描述字节 | 同型调用可能有不同的作用域、操作顺序或恢复次数。缩短表示不等于省时 | 原有纯调用继续直接用。对请求增加边界检查，找出最大可替换片段，保留来源和具体绑定，展开回两条原始有序轨迹。实耗另测 |
| 候选如何进入已有生成过程。[TypedRelationConstruction.jl 154–177](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/TypedRelationConstruction.jl#L154-L177)、[TypedRelationConstruction.jl 251–294](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/TypedRelationConstruction.jl#L251-L294)、[TypedRelationConstruction.jl 314–358](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/TypedRelationConstruction.jl#L314-L358) | 方法词表检查标量和方法调用，构造并记录程序来源，撤证后检查生成路径 | 把操作当普通标量会绕过权限，把构造来源当执行来源会漏撤 | 纯项接原生成器。操作、解释程序和已核展开规则作为有类型的候选，关联生成路径与运行依赖。分别拒绝非法词表与失效父本 |
| “编译”生成了什么。[ConceptConstruction.jl 14–32](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptConstruction.jl#L14-L32)、[RelationExecution.jl 69–110](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RelationExecution.jl#L69-L110) | 一处按已知族构建签名和可渲染查询。另一处把已准备的程序编成有输入引用的节点，按项文本与范围共享节点 | 前者不能证明自主发明。后者若套用于有状态请求会减少必须执行的操作 | 把效应边界保留为有序指令，纯段才沿用公共子表达式共享。不同用途和范围复用须先证明可替代 |
| 哪些优化已有证据。[CalculationMethods.jl 78–105](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/CalculationMethods.jl#L78-L105)、[StitchBridge.jl 261–325](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/StitchBridge.jl#L261-L325)、[ComputeCapabilities.jl 182–228](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ComputeCapabilities.jl#L182-L228) | 调用归一检查纯属性和输出位置。压缩桥检验原始位置及改写。能力执行只接纯函数 | 仅凭值相同就移动、复制或删去请求会破坏依赖和副作用 | 保留原纯执行器。复用压缩来源校验，额外核对操作先后、捕获、恢复和义务。优先解释，纯区才允许专门编译 |
| 现有生成器怎样复用。[DiscoveryMethods.jl 303–352](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/DiscoveryMethods.jl#L303-L352)、[GeneratorExtension.jl 10–59](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/GeneratorExtension.jl#L10-L59) | 搜索候选覆盖程序时可复用相同损失矩阵的解，每个程序仍独立检验。生成器延拓核查路径、撤证和复合 | 多个程序算出同一解不代表都满足有效性，也不能把有限表的缺口当全局不可能 | 共享约束求解，逐程序验证。把失败的最小前缀、原修改和采用后果交给第四项学编辑规则。候选不得改写独立检验器 |

### 从分歧、撤证到真实消费

| 具体问题及位置 | 当前逻辑 | 后果 | 解决方法 |
| --- | --- | --- | --- |
| 哪些差异可读。[RecursiveDiscovery.jl 73–155](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RecursiveDiscovery.jl#L73-L155) | `discover_section` 要求可读量是公开键上的全函数。相同公开键的等式不可被打破。默认键来自行索引，默认摘要等于公开键 | 默认输入可能让每个样本看似都能区分。只用画面作键又可能强制不同用途同答 | 显式传入冻结前缀中可用的语义输入、用途、时相、绑定及允许的状态，初始摘要另给。禁止行号或未来结果作区别。保留完整多端口约束 |
| 能不能采用最小状态。[QueryAbstraction.jl 78–132](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/QueryAbstraction.jl#L78-L132)、[RelationQueries.jl 1131–1164](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RelationQueries.jl#L1131-L1164)、[ReadRouting.jl 267–328](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ReadRouting.jl#L267-L328) | 按观测、合法性、转移输出及后继类细分。计数例枚举每个位置三种状态并测试给定读数。续读阈值要求独立、标量和完整 | 把计数例推广为全空间会导致组合爆炸。每增加一个位置，待枚举的状态数就变为原来的三倍。在有相关性的场景套阈值会误停 | 只扩展可达前缀，缺边保留未决。封闭有限域才称最粗稳定划分。联合约束走共同求解，只有验证独立时才用标量阈值 |
| 首个需求端在哪里。[ConceptConstruction.jl 1555–1572](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptConstruction.jl#L1555-L1572)、[ConceptConstruction.jl 2587–2595](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptConstruction.jl#L2587-L2595)、[ConceptConstruction.jl 1373–1402](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptConstruction.jl#L1373-L1402) | 普通与预编译守卫均先求表再问对象是否在表里，候选判断实际调用预编译版本。邻域统计另需确切数量 | 返回整表过强，返回第一行给精确统计又过弱 | 先给两条守卫路径传入同一个成员命题和对象绑定。保持原判定和证据要求。邻域精确计数保留独立验收。候选判断通过只证明学习端消费 |
| 为什么分页省不下准备工作。[RelationQueries.jl 106–140](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RelationQueries.jl#L106-L140)、[RelationQueries.jl 2482–2536](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RelationQueries.jl#L2482-L2536) | 冷索引可能先装全表并建列索引。范围缓存未命中会收集所有匹配、排序并算摘要，即使不保留行。分页要求物化后截片 | 页数下降但排序、全域摘要或建表已经支付。游标所绑名称、作用域、模式和摘要不足以定义处理权限 | 从生产者按需推进。单独核算原表准备、建索引、被查看的行、摘要、证明。增量游标另绑用途、实例、版本、授权和消费位置。无便宜版本证明就不声称免扫 |
| 压缩开关改变了什么。[ConceptConstruction.jl 188–218](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ConceptConstruction.jl#L188-L218)、[Compression.jl 328–336](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/Compression.jl#L328-L336) | 无压缩账本时提前给出原求值。有账本时选择前构造全部原子范围的摘要，分片路径也循环到完成 | 只在代价选择内实现语义会漏掉无账本路径。两条路可能都先付完准备费 | 在两处分流之前完成共同请求检查。代价比较只在已核等价实现间进行。原子版本证明只覆盖必要读域，并纳入自身成本 |
| 暂停时谁会被撤销。[RelationExecution.jl 256–303](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RelationExecution.jl#L256-L303)、[RelationExecution.jl 304–354](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RelationExecution.jl#L304-L354)、[RelationQueries.jl 236–304](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/RelationQueries.jl#L236-L304) | 执行会核对场景、绑定、读数及撤证。原子仍经范围读取。完成路径有生产者登记。影响传播筛选两类关系来源 | 做一个未登记的待续对象可能错过插入、撤证与恢复。部分读不能充当完整范围收据 | 开始读取即登记待续的读域和父依赖。扩展现有影响传播和清除路径，覆盖待续与已交付实例。验证替代证明，失效时从最小受影响节点重开 |
| 如何确认预测端真的采用。[MechanismLearning.jl 1851–1886](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/MechanismLearning.jl#L1851-L1886)、[MechanismPrediction.jl 1801–1824](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/MechanismPrediction.jl#L1801-L1824)、[OnlineDriver.jl 1009–1040](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/OnlineDriver.jl#L1009-L1040)、[OnlineDriver.jl 1537–1567](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/OnlineDriver.jl#L1537-L1567)、[OnlineSession.jl 2052–2140](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/OnlineSession.jl#L2052-L2140) | 当前相关输出路径仍取单行，事前提议、实收后学习及派发各有入口 | 第一条见证不能冒充全效果，更不能据守卫变快声称改善控制 | 第一、二项先完成多行契约。第三项把新处理器定义连到事前实际消费者及事后独立核验。真实派发只由原宿主完成，重复内部计算无权派发 |
| 何时能换处理器。[GeneratorPublication.jl 115–198](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/GeneratorPublication.jl#L115-L198)、[ExecutionTrace.jl 88–137](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ExecutionTrace.jl#L88-L137)、[ExecutionTrace.jl 173–216](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ExecutionTrace.jl#L173-L216) | 已有覆盖方法修订与事务入口，计量有分片、复用等记录 | 既有覆盖提交不自动发布处理器。观察者若能改自己的评分会自我确认 | 扩展同一事务，在下一边界采用经审核的操作、处理器与观察者版本。旧继续位置不得改绑新定义。原始计量与独立核验不开放给生成器改写 |

**源码读法的边界。** 表内“当前逻辑”指固定提交中的具体函数。后果包含将其直接用于效应计算时才会出现的风险。拟议方案尚未合并到实现分支。直接参照、学习端消费、预测端使用、动作实收、控制改善与跨任务迁移分别保留证据，不按表中接口数计完成率。

[返回第 08 篇，第四节给出里程碑 3 的实现与验收](08-从动作差分到算子发明与生成器递归改进的Codex统一实施计划.md)
