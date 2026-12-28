# 原生 CAP 递归生成运算和验证方法的实施细则

台北时间 2026 年 12 月 28 日，星期一。项目 [50cef03e](https://github.com/zdx3578/TddESCat/commit/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。[自主立题](29-从原始差分和控制反例自主提出认知问题.md) · [范畴构造](30-六种范畴如何逐步构造并交付认知功能.md) · [独立试验](32-公开动作的自主提问、两轮修订与范畴映射复算.md)。沿用[原有两项实施和七十八项交付](26-由反例扩展结构与运算的两项实施验收.md)。本篇列出增量改动及可独立放入项目专项测试的 GAP 代码。已做源码核对，当前环境没有 GAP 可执行文件，以下原生代码待本地运行。Python 独立复算不替代原生验收。

## 一、具体应该改在什么地方

| 问题和代码位置 | 已有行为与后果 | 要改到什么程度 |
|---|---|---|
| 差分中有大量同读发生。[UnclaimedObservations.jl 64–135](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L64-L135)、[Discovery.gi 1019–1067](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L1019-L1067) | Julia 对取值特征和请求签名取首个，GAP 再按种类、旧色、属性和相位取代表，议程按命令与模式选代表。源码明确没有宣称其余位置等价 | 维持调度去重，构造时另保留代表到全部发生的可重算原像。按目标补查未选发生。新增读者后若同类异答，只拆受影响类。不能直接把代表数量当作分母 |
| 已问问题无后续。[UnclaimedObservations.jl 32–55](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L32-L55)、[UnclaimedObservations.jl 199–262](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L199-L262) | 恢复是指定相位达到属性且末帧回原色。异答时只取读数第 2 至 5 项。无法分离、当前键未见、并列解分歧均可返回空，外层继续 | 保留不发确定答案的行为。拆出冲突核、缺输入、新键、候选分歧、绑定失效五种理由及唤醒条件。需要问“任意时刻恢复后又离开”时构造新读者 |
| 真实异答在布尔判定中消失。[EffectConstruction.jl 219–275](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectConstruction.jl#L219-L275) | 按输入向量存首位置与每个答案的来源行，再把“唯一且为指定值”交给布尔分离。拒绝歧义输出是正确的，但分离过程可能不再见到原始矛盾 | 在第 239 行收齐来源之后、第 255 行布尔化之前，按多答案的输入向量发题。从原行重算全部坐标与相位。保持原布尔资格的安全约束 |
| 专项测试与在线裁决的先后。[ActionEffectTasks.jl 225–308](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionEffectTasks.jl#L225-L308)、[OnlineDriver.jl 1135–1168](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1135-L1168)、[OnlineDriver.jl 2224–2234](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2224-L2234) | 专项按旧色、邻列与答案共享，只存首个位置和来源行。`record_effect_task!` 位于当前裁决之后。真正有机会改变选择的是开启条件下的 `effect_menu` 与 `effect_offers` | 上一回执生成问题，下一次仲裁前进入原菜单。裁决后记录只能结算或影响未来。验收需证明候选或选择曾实际变化 |
| 部分角色反例没有交给上游。[Programs.gi 889–949](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L889-L949)、[Programs.gi 1072–1078](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L1072-L1078)、[serve.g 764–778](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/bin/serve.g#L764-L778)、[OperationalRoles.jl 149–167](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OperationalRoles.jl#L149-L167)、[RoleProposals.jl 125–148](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RoleProposals.jl#L125-L148)、[RoleProposals.jl 175–181](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RoleProposals.jl#L175-L181) | 普通路径可把全阻塞结果折为无计划。联合复查模式已能回传冲突对并记录受阻读数 | 让两条路径使用同一失败见证。把已有行号重绑到公开原件和具体定义后交给生成器。不能仅扩大日志或把所有分支说成无反例 |
| 单位置读法失效后如何组合。[Programs.gi 1–32](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L1-L32)、[Programs.gi 152–225](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L152-L225)、[TypedRelationConstruction.jl 55–149](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L55-L149)、[TypedRelationConstruction.jl 217–249](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L217-L249) | GAP 有七种值类型、十七个受限构造器和按观察划分共享的因子见证。Julia 已有类型化关系连接、投影、计数和续枚举 | 以 GAP 组织目标、端口、组合与数学验证。复用现有关系枚举器的合法项和游标，投到同一类型定义。让需要新增端口的冲突直接触发构造，不新建平行搜索器 |
| 已阻塞的方法是否能重生。[JointRoleMethods.jl 270–296](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/JointRoleMethods.jl#L270-L296)、[TypedRelationConstruction.jl 285–343](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L285-L343)、[TypedRelationConstruction.jl 358–390](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L358-L390) | 无程序且已有阻塞时可提前返回。部分生成路径在追踪启用时才会产生 | 新发生若命中挂起核，先登记其原件。新读法、范围、事实或负域变更都检查是否可重开。支持授权的必要依赖始终记录，详细诊断可分开 |
| 自主改进是改了什么。[GeneratorEdits.jl 439–555](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L439-L555)、[GeneratorEdits.jl 671–730](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L671-L730)、[ReadGenerationLearning.jl 144–196](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ReadGenerationLearning.jl#L144-L196) | 有基于反例的父本修改、独立支持和后续验证机制 | 扩展到读者签名、具体操作项、验证方块和产生验证方块的方法。分别标出改的是实例、算法还是生成器，验收器不允许自改 |

### 沿原主循环设置三个交接点

1. **回执入账后。** 在 [OnlineSession.jl 1341–1365](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1341-L1365)、[OnlineSession.jl 1383–1417](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1383-L1417)、[OnlineSession.jl 1504–1512](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1504-L1512) 与 [OnlineSession.jl 1612–1621](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1612-L1621) 取控制结论、遗漏、发现记录和已确认原件。原问题即使没有成功答案也须归因。触发重开的判断依据必须先于丢失具体答案的聚合。
2. **下一次候选构造与仲裁前。** 在 [OnlineDriver.jl 1034–1048](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1034-L1048)、[OnlineDriver.jl 1135–1168](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1135-L1168)、[ActionAgenda.jl 1772–1859](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionAgenda.jl#L1772-L1859) 将有权限的读法交给预测或实验，按 [ExperimentDesign.jl 80–161](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ExperimentDesign.jl#L80-L161) 比较联合可读性。只在有独立决定划分时增加行动分歧收益。未启用的分支分别报告。禁止用本次后帧生成本次命令。
3. **派发前和实际派发。** 在 [QuestionContracts.jl 145–186](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/QuestionContracts.jl#L145-L186) 封存读者和期限。在 [OnlineDriver.jl 2156–2185](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2156-L2185)、[ActionAuthority.jl 127–173](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionAuthority.jl#L127-L173) 与 [OnlineSession.jl 2222–2248](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L2222-L2248) 重验依赖、撤回、重选及唯一派发。生成器只提出方案。新方案不能自行取得强许可或直接向环境试验。

## 二、如何在原生端构造新的认知程序

### 一次请求需要怎样的输入

沿用现有协议整数载荷和确认原件。下面是语义分工，实施时优先扩充已有调用与回执。不能让两个运行时分别给同一个发生重新编号后直接按数值连接。

| 内容 | 谁产生 | 具体含义及必要检查 |
|---|---|---|
| 冻结的发生域 | Julia 已确认事务 | 作用前可见前缀、确认组、命令、位置、相位和有效掩码。零基坐标与一基对象索引分开转换 |
| 有序类型端口 | 构建与使用双方 | 每个端口的类型、方向、角色、使用次数、相位和来源。两个端口可以读取同一对象 |
| 要回答的主张 | 当前读者 | 精确末值、全过程、允许答案集合或共同策略。指定哪些输出必须保持恒等，哪些允许重命名或取商 |
| 原因最小的失败材料 | 原生反例核 | 原始发生对或极小空交核、缺读、被删项及复现路径。极小表示删任一项可恢复，未证全局最小 |
| 已验证的构造 | GAP 及 CAP 真实实例 | 操作签名、输入范畴、公理前提、程序版本、见证与可用范围。未声明的操作名不能直接加入 CAP 推导 |
| 下一步结果 | 原生返回，Julia 绑定 | 生成的读法或作用、验证序列、适用域、反例或待补证据、根和失效条件。返回值不能夹带行动资格 |

### 原生路由和程序生成

```text
构造认知程序(问题):
    还原未过滤发生，以同一局部索引对齐所有列和读者
    若要求单值，求已知域的因子与失效发生对
    若要求共同允许解，求联合截面，失败取极小空交核
    判定需要新增的是输入、箭头、观察、签名，还是跨步状态
    取已有合法原语和范畴实例，先查能否直接构造
    从目标反向列产生该类型的操作，从已知输入正向闭合
    为每个候选匹配源靶、量词、范围、缺读语义、版本及读权
    对通过者建原生图式，求因子、相容分量或新作用
    由声明保持的生成箭头产生核验方块，重建缺项清单
    比较全部原始发生。若不合，保留首个反例及所有受影响类
    在签名或证据扩张后重分同观察类，再继续局部求解
    返回可执行的程序、可复算的见证、独立再用所需条件
```

- **已有有限集能力优先。** [FiniteActions.gi 330–378](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L330-L378) 以相邻生成边代表纤维，按读出和后继相同作等化与拉回。[FiniteActions.gi 395–478](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L395-L478) 的 `ACFiniteAction` 能分已知、冲突与缺读，并在稳定像上求 `Colift`。只有全已知且单值时才直接用 `ACFactor`，它填的是平凡后继，不能独自证明真实多步行为。
- **遇联合问题。** 先确认每行有明确的允许答案，已知空、未知及无效分别处理。[Discovery.gi 920–1017](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L920-L1017) 的 `ACJointCore` 将零读数作为未知留在各相容分组。`ACJointSearch` 保留极小解与删项见证，状态 3 表示现有列无法拆开该核。跨端口还有关系约束时走 [RecursiveDiscovery.jl 151–216](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RecursiveDiscovery.jl#L151-L216) 的联合截面。拆分后不可把原未知当作反例。
- **需要新项时。** 用 [Programs.gi 257–317](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L257-L317) 和 [Programs.gi 763–799](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L763-L799) 对同型成功或失败图做反统一。相同的有序子项对复用参数，类型和相位不同不得统一。对新读者从当前输出反查生产者，并从输入枚举有限合法组合。程序在旧记录上同像只共享计算，不删除定义。遇到反例先拆观察类，再生成新项。
- **需要新范畴时。** 先交付索引的对象、箭头、方程和每项来源。既有范畴上换实例可以解决就不扩签名。新签名另核实例合法性与退回旧签名的映射。开放路径保留生成表示，不枚举假想的全世界。
- **需要新实现时。** 项目生产者求解见 [ComputeCapabilities.jl 143–225](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L143-L225) 与 [Transactions.gi 820–859](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L820-L859)。CAP 的 `CanCompute`、`ListPrimitivelyInstalledOperationsOfCategory` 与 `MissingOperationsForConstructivenessOfCategory` 查具体范畴已安装的结构。只有已知属性才能查清单。对登记目标及已经构造出的函数在私图上运行 `AddDerivation` 和 `Saturate`，锁版参数见[原生私图探针](24-从原生CAP范畴塔和推导图构建认知程序.md)及 [Derivations.gi 251–328](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L251-L328)。未登记的新运算先做可复核的项目程序。推导权重只能比较合格实现，不能代替结构证明。
- **通信与依赖。** 复用 [protocol.tsv 1–78](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/protocol.tsv#L1-L78) 已有 `factor`、`finite`、`joint_search`、`unclaimed`、`squares`、`derive`、`consume`、`retire`。新增返回失败材料时按 [v22_protocol.py 103–127](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_protocol.py#L103-L127) 同步修改协议、处理器和双方解析，运行 `python3 scripts/v22_protocol.py --write` 及 `--check`，同步验证构建身份，旧版本拒收。不得把生成文本作为 GAP 源码直接执行。

## 三、原生专项代码，拿真实反例逐层测试

### 第一段　项目已有的有限集、因子与联合核

在实现仓库根目录、项目原生包路径已按配置就绪的 GAP 进程执行。数表来自[公开复算](32-公开动作的自主提问、两轮修订与范畴映射复算.md)。这里只检验“给定这些发生和候选能否正确拒绝与诱导”。测试提供的列绝不能放进生产搜索常量。

第一例有五行，对应编号 2、8、14、22、29。旧列的局部编号 1、2 对应实际颜色 5、9。新列和答案的局部编号 1、2 对应颜色 9、5。每列编号只在自己的域中有意义。第六次出现即编号 39，必须由事前取值预测。第二例是联合读法的七行，单删任一列须重新得到冲突。第三例没有可接受的全局共同值，任何两行却可相容。

```gap
SetPackagePath("ActionCognition","gap/ActionCognition/");
if LoadPackage("ActionCognition",false) <> true then Error("ActionCognition missing"); fi;
CallFuncList(function()
    local prior, revision, answers, rejected, accepted, columns, choices,
          rows, reduced, both, conflict, allowed;
    prior := [1,1,1,2,2];
    revision := [1,1,1,2,1];
    answers := [1,1,1,2,1];
    rejected := ACFactor(prior,answers);
    Assert(0, rejected{[2,3]}=[4,5]);
    accepted := ACFactor(revision,answers);
    Assert(0, accepted{[2,3]}=[0,0]);
    Assert(0, ForAll([1..5],row ->
        accepted[3+5+accepted[3+row]]=answers[row]));
    columns := [[1,2,1,1,1,2,1],[1,1,1,1,1,2,2]];
    choices := [[1],[1],[1],[1],[1],[2],[1]];
    rows := [1..7];
    both := ACJointCore(columns,choices,[1,2],rows,1);
    Assert(0, both=fail);
    for reduced in [[1],[2]] do
        conflict := ACJointCore(columns,choices,reduced,rows,1);
        Assert(0, conflict<>fail and Length(conflict)=2);
    od;
    allowed := [[1,2],[2,3],[1,3]];
    Assert(0, ACJointCore([],allowed,[],[1,2,3],1)=[1,2,3]);
    Assert(0, ForAll(Combinations([1..3],2),
        subset -> ACJointCore([],allowed,[],subset,1)=fail));
end,[]);
```

验收增加一条掩码为零的后继，调用 `ACFiniteAction` 时必须单列未知。再把两列的编码顺序交换且一并更新解码器，原答案必须不变。只换某条腿的绑定时应能查出首个不同输入。旧接口 `ACFactor` 的结果开头是类数、两个冲突下标，随后是逐原行类别，最后仅成功时才有每类答案。上面的索引正是从这些段恢复答案。

### 第二段　让原生 CAP 搜索抽象映射

使用锁版有限集实例。[SkeletalFinSets.gi 1285–1299](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/FinSetsForCAP/gap/SkeletalFinSets.gi#L1285-L1299) 以指数对象、全局元素和求值枚举映射。[SkeletalFinSets.gi 169–188](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/FinSetsForCAP/gap/SkeletalFinSets.gi#L169-L188) 使用零基像值。不要与项目一基 `FinSet1` 混用。四态是保留当前异色和曾恢复的状态，三态是只需回答曾恢复的状态。两种输入分别为同色、异色。每条变换表的第一个位置表示状态零的像。真值固定，不能为通过检查而修改它。

```gap
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP missing"); fi;
CallFuncList(function()
    local sets, fine, coarse, truth, fineSteps, coarseSteps, fineRead,
          coarseRead, maps, equalFor, compatible, qualified;
    sets := SkeletalFinSets;
    fine := FinSet(sets,4);
    coarse := FinSet(sets,3);
    truth := FinSet(sets,2);
    fineSteps := List([[0,2,2,2],[1,1,3,3]],
        values -> MapOfFinSets(sets,fine,values,fine));
    coarseSteps := List([[0,2,2],[1,1,2]],
        values -> MapOfFinSets(sets,coarse,values,coarse));
    fineRead := MapOfFinSets(sets,fine,[0,0,1,1],truth);
    coarseRead := MapOfFinSets(sets,coarse,[0,0,1],truth);
    Assert(0, CanCompute(sets,"MorphismsOfExternalHom"));
    maps := MorphismsOfExternalHom(sets,fine,coarse);
    Assert(0, Length(maps)=81 and ForAll(maps,item->IsWellDefined(item)));
    equalFor := function(projection,ordinal)
        return PreCompose(fineSteps[ordinal],projection)
             = PreCompose(projection,coarseSteps[ordinal]);
    end;
    Assert(0, Number(maps,item->equalFor(item,1))=10);
    Assert(0, Number(maps,item->equalFor(item,2))=9);
    compatible := Filtered(maps,item -> ForAll([1,2],ordinal->equalFor(item,ordinal)));
    Assert(0, Length(compatible)=2);
    qualified := Filtered(compatible,item->PreCompose(item,coarseRead)=fineRead);
    Assert(0, Length(qualified)=1);
    Assert(0, qualified[1]=MapOfFinSets(sets,fine,[0,1,2,2],coarse));
end,[]);
```

上例故意穷举以便独立核对。实际大实例在每个对象的候选分量上施加源靶、固定读者和已知反例约束，经共享分量连接，再求所有生成箭头自然性方程的等化子。生产不能默认枚举所有函数。若需要唯一性而有未搜索部分，只能报告未决。具体图式构造可对照 [PreSheaves.gi 2113–2165](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L2113-L2165)。

### 第三段　真正把变化当对象，构造箭头范畴

与第一段分进程执行。[FiniteActions.gi 505–515](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L505-L515) 当前按需加载四个扩展包。[v22_cap_extensions.json 1–62](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_cap_extensions.json#L1-L62) 未包含下段所需全部依赖。需要先按 [PackageInfo.g 86–107](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/PackageInfo.g#L86-L107) 将 FunctorCategories、FpCategories、PresheafCategories、FiniteCocompletions 等及其依赖闭包按项目原流程锁定并重验。缺包时符号与有限表专项仍可独立报告，不能称箭头范畴专项通过。

```gap
if LoadPackage("FunctorCategories",false) <> true then Error("FunctorCategories missing"); fi;
CallFuncList(function()
    local shape, arrows, sets, fine, coarse, fineStep, coarseStep,
          concrete, abstract, projection, wrong, square, broken;
    shape := PathCategory(FinQuiver("shape(before,after)[step:before->after]"));
    sets := SkeletalFinSets;
    arrows := FunctorCategory(shape,sets);
    fine := FinSet(sets,4);
    coarse := FinSet(sets,3);
    fineStep := MapOfFinSets(sets,fine,[0,2,2,2],fine);
    coarseStep := MapOfFinSets(sets,coarse,[0,2,2],coarse);
    concrete := AsObjectInFunctorCategoryByValues(arrows,[fine,fine],[fineStep]);
    abstract := AsObjectInFunctorCategoryByValues(arrows,[coarse,coarse],[coarseStep]);
    projection := MapOfFinSets(sets,fine,[0,1,2,2],coarse);
    wrong := MapOfFinSets(sets,fine,[0,0,2,2],coarse);
    square := AsMorphismInFunctorCategoryByValues(arrows,concrete,
                                                    [projection,projection],abstract);
    broken := AsMorphismInFunctorCategoryByValues(arrows,concrete,
                                                    [wrong,wrong],abstract);
    Assert(0, IsWellDefined(concrete) and IsWellDefined(abstract));
    Assert(0, IsWellDefined(square));
    Assert(0, PreCompose(fineStep,projection)=PreCompose(projection,coarseStep));
    Assert(0, PreCompose(fineStep,wrong)<>PreCompose(wrong,coarseStep));
    Assert(0, not IsWellDefined(broken));
end,[]);
```

这个形状只有一个步骤，故意只验证一道方块。误映射将状态 1 送到 0。具体先见原色再投影得 2，先错误投影再见原色得 0。必须交回这个反例。多个生成元须共享分量。原生构造位置见 [FunctorCategories.gi 363–372](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/FunctorCategories.gi#L363-L372)、[FunctorCategories.gi 517–525](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/FunctorCategories.gi#L517-L525)、[FunctorCategories.gi 678–708](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/FunctorCategories.gi#L678-L708)。本例形状为协变函子，不能用任意相似包名代替。签名顺序见[官方函子手册](https://homalg-project.github.io/CategoricalTowers/FunctorCategories/doc/chap1_mj.html)。

### 第四段　直接从有序差分产生更新表，再求出新的验证任务

[公开复算第四节](32-公开动作的自主提问、两轮修订与范畴映射复算.md)不提供任何状态机，独立程序发现两个四态读法共同需要五态。在这个联合用途下，当前三个布尔读数的组合已经足以区分五态。可用更短的原生路径复核。把前组自动找到的十条公开前缀作为覆盖每条转移的最短例子，加入所有更短的前缀。只提供原始符号和三个独立问题。程序从每一笔前后读数反求两张转移表，并在全体给定前缀回代。这个较小的输入用于验收数学构造，在线必须从当前已确认前缀取数。

```gap
SetPackagePath("ActionCognition","gap/ActionCognition/");
if LoadPackage("ActionCognition",false) <> true then Error("ActionCognition missing"); fi;
CallFuncList(function()
    local samples, prefixes, word, size, observe, values, identify, symbol,
          rows, before, after, reference, conflict, action, states, quotient,
          result, extracted, current, repeated, domain, source, target, prior;
    samples:=["0","1","10","11","100","101","01010","1011","01101100","1110001110001"];
    prefixes:=[""];
    for word in samples do
        for size in [1..Length(word)] do
            Add(prefixes,word{[1..size]});
        od;
    od;
    prefixes:=Set(prefixes);
    observe:=function(sequence)
        local changes, now, again;
        changes:=Filtered([2..Length(sequence)],
            index -> sequence[index-1]='1' and sequence[index]='0');
        now:=Length(sequence)>0 and sequence[Length(sequence)]='1';
        again:=Length(changes)>0 and
            ForAny([changes[1]+1..Length(sequence)],index -> sequence[index]='1');
        return [Length(changes)>0,now,again];
    end;
    values:=Set(List(prefixes,observe));
    identify:=sequence -> Position(values,observe(sequence));
    states:=Length(values);
    Assert(0,states=5);
    domain:=FinSet1(states);
    for symbol in "01" do
        rows:=Filtered(prefixes,sequence -> Length(sequence)>0 and
            sequence[Length(sequence)]=symbol);
        prior:=List(rows,sequence -> sequence{[1..Length(sequence)-1]});
        before:=List(prior,identify);
        after:=List(rows,identify);
        Assert(0,Set(before)=[1..states]);
        result:=ACFiniteAction(before,after,after,List(rows,sequence -> 1));
        Assert(0,result[1]=1 and result[2]=Length(rows));
        source:=FinSet1(Length(rows));
        quotient:=MapOfFinSets(source,before,domain);
        target:=MapOfFinSets(source,after,domain);
        Assert(0,IsColiftable(quotient,target));
        action:=Colift(quotient,target);
        Assert(0,PreCompose(quotient,action)=target);
        extracted:=List([1..states],state -> after[Position(before,state)]);
        Assert(0,MapOfFinSets(domain,extracted,domain)=action);
        Print(symbol,"  ",values," -> ",List(extracted,state -> values[state]),"\n");
    od;
    current:=List(values,answer->answer{[1,2]});
    reference:=Set(current);
    repeated:=List(values,answer->answer[3]);
    conflict:=ACFactor(List(current,item->Position(reference,item)),
                       List(repeated,item->Position([false,true],item)));
    Assert(0,conflict[2]<>0 and conflict[3]<>0);
    Assert(0,current[conflict[2]]=current[conflict[3]]);
    Assert(0,repeated[conflict[2]]<>repeated[conflict[3]]);
end,[]);
```

`observe` 只回答曾恢复、当前偏离、恢复后又偏离过。三个字段依此排列。`values` 按 GAP 集合顺序编号，必须比较解码后的内容。每条已见边的起点和终点被分送到 `before` 和 `after`，分别提供向当前状态和后继状态的映射。这里下一步读出就是后继状态自身，故在 `ACFiniteAction` 中两列相同。每个符号单独求从当前状态到后继的唯一诱导映射。缺起点时禁止把这个测试的满射前提照搬到生产。应只在实际像上构造，并明确受限域。

最后一段让当前两项读数回答第三项。必须返回同读异答，再沿两个下标取回真实前缀，自动生成旧读法不能覆盖的检查。读者只要“曾恢复”时，布尔输出自身不够维护下一次读数，应走第 32 篇的共同后缀分离。五态例的快捷路径不能把状态等同于当前答案推广到所有任务。

**原生验收。** 先用前组十条最短例复现，随后对前组全部前缀重求，向后组仅交付冻结程序。将每一条转移分别改到另一个靶，自动选择有真实来源的测试，要求四十个单处错误全部被捕捉。隐藏一个来源后，另查是否还有实例支持同一转移。最后一个支持消失时停止经验授权，保存仍有独立代数证明的部分。对照[跨格过程的拉回及内部范畴检查](34-跨格过程的原生CAP检验与闭环对接.md)，确保同一程序也能识别投影会丢失的另一种用途。

## 四、怎样从一个失效的验证器产生新验证方法

### 从反例生成检查项

以[81 个候选映射实验](32-公开动作的自主提问、两轮修订与范畴映射复算.md)为例，两种输入全部相容仍有两个抽象映射。一个是有用的三态投影，一个把所有状态都映成“曾恢复”。把这两个整体解释的分歧作为一条新的证据，不允许直接增加“禁止常量函数”这一规则。有些用途本就容许常量商。

1. 从仍相容但导致不同决定的两个候选中取一个最小分歧，取所有可能的具体入口。提取当前读者实际用到而原签名没有列入的输出箭头，逐个还原其原件。若所有声明输出都不会分开两个解释，保留歧义。若下游真实决定仍分歧，沿决定的计算路径寻找漏列的输入。
2. 对每个待保持的生成箭头，取具体和抽象实现，形成“具体操作后运输”与“先运输再抽象操作”两条路径。对固定颜色、真值、命令或公开进度等不可更名的端口使用恒等或经独立批准的解释。本案例需新增“曾恢复”读数，两条状态转移已无法继续排除常量。
3. 在同一个合法输入域中求等化子。对确定可判的域计算补集，其他地方报告缺证。反例记录两个实际输出及其输入来源。若新增的核验箭头根本没送来，须从消费者独立构造的应验清单发现，而不是让空方块列表通过。
4. 该读者需求加入索引后，分别重新求解两名候选。真值固定时，常量在入口 0、1 被否决。允许真值也映成恒真则它又会通过。由这个反例生成下一层检查“哪些输出类型必须锚定，锚定能否由已授权的公开读法还原”。保留有明确改名授权的正例。
5. 把图的源靶映射、机制的状态转移、撤证后的剩余资格、增量更新的结果都交给同一检查程序。改变的是签名及其解释。若某一类型的操作只要求包含或模拟，改用相应关系判定，不能硬套等式。

```text
生成验证程序(失败候选, 合格对照, 原读者, 原始输入):
    还原原读者会实际使用的类型、箭头和不可变解释
    从具体输入、候选输出追到首次决定不同的两条执行路径
    若发生域不一致，生成原始覆盖与缺读判定，保留逐项差集
    对每个声明应保持且可对齐的生成箭头:
        从源端和靶端取同一族分量
        求两条复合的定义域，再根据等式、包含或可逆要求验证
        产出具体反例及可区分的候选对
    候选验证程序必须拒绝已知错误、保留合格对照
    从验证程序中提取与游戏、坐标、颜色无关的共享操作
    在不同来源的失败图中替换同型端口，重做独立验证
    若只有重放命中，没有新读者受益，留为建议，不计作方法改进
```

### 接到真实原生验证核

[Constructions.gi 28–82](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Constructions.gi#L28-L82) 的 `ACSquareBatch` 已经能走直接、惰性和编译路径。把每个已配对的生成箭头降成一个方块。四个对象按具体输入、具体输出、抽象输入、抽象输出排列，四个映射按具体作用、输入运输、输出运输、抽象作用排列。传送前检查各映射在声明域上是否总定义。按一基编码两路像，解码反例时还原原始发生。第一处反例后的方块不可统计为全验完成。批次失败时只对尚欠的独立用途重开。

[serve.g 381–390](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/bin/serve.g#L381-L390) 当前拒绝大小为零的对象。已知空域可按有限集定律直接证明指定等式在空域成立，但存在性或控制许可仍不能由此得到。需要表达真实空对象时修改协议和后端的空映射构造并加试验。未知域绝不补成空集或假造一个占位元素。

### 发现新运算与发明新生成方法的分界

- **操作实例。** 用新的证据求出新的映射表。例如下三格读法诱导的预测函数。发布需要原像、读域、回代和首次后续独立使用。
- **新操作程序。** 从两个问题中反统一“取两端的共同输入、联立读数、按同纤维同答取商”的项。能自动产生“双位置联合读法”和“两端口依赖共同读法”。若旧语言已能生成，归到新组合。若需要新增原语，给出旧表示不可分而新用途异答的见证。
- **新检查方法。** 两个独立失败图都出现共享输入遗漏，从其共同部分生成“原件对差加运输方块”的组合检查程序。不能硬编码哪一个位置必须不同。要求未参加生成的对照出现真实新增拒绝，且旧正例无误伤。
- **生成方法的改进。** 若上述方法在“构造器和验收器共用同一错误筛选器”时又漏检，向上修订选取对照来源的生成规则。对每个待验端口回溯生产与验证两条来源，在错误可发生的位置之前取得独立原件并重新解释。共享同一公开根是允许的，共享被检的有损变换不能充当独立核验。改动要能够自动生成之前没有的检查项。

做四路冻结对照。旧方法原样运行、旧生成器在等量可见材料上重新求解、新生成器运行、删除本次关键修改后重跑。对每一路保存最早新增或消失的反例、实际改变的候选和后续读者。父本和验证来源按 [ReadGenerationLearning.jl 144–196](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ReadGenerationLearning.jl#L144-L196) 分离。对同根回放只记可复现。若旧生成器也能产生同一程序，只报告搜索或复用收益。修改器不能修改独立验收真值、放宽公开权限或把检查目标换成恒真。

## 五、原有两个里程碑中的具体交付

| 里程碑 | 先接什么 | 独立反例与必须交回的证据 |
|---|---|---|
| 第一项，44 项中的证据、对象、控制路径 | 从真实发生到分离失败，接合现有因子、极小核、受阻角色对和生成项。把结果在下一次裁决前实际消费 | [真实单点修订、双读、同画面异答](32-公开动作的自主提问、两轮修订与范畴映射复算.md)。只给原件与任务，不能把答案列和坐标交给被测生成器。验证新读法产生的首笔预测、哪条候选被改变、何时重开。删一项须重现具体冲突 |
| 第二项，34 项中的原生接管、迁移和发明 | 原生搜索整族分量与签名扩张，统一编译检查项。复用于角色、控制、资格、缓存。父代和后代分开验证 | 81 个候选的两阶段过滤，篡改真值、漏生成箭头、双方漏边、共享错误过滤、更新后同值异效。须有跨域新检查、实际消费者、独立验证和撤祖根后冷算复原 |

沿用[七十八项逐项责任](17-七十八项能力的上游依赖与下游影响逐项验收.md)和[持续结算](19-持续监控如何进入认知底层与准确率准入.md)。本轮新增要求如下。

1. 每一次实际提问按触发方式统计，记录未决原因和何种事实能唤醒。分开求解次数、物理调用次数、实际消费次数和独立再用次数。每五步及尾窗输出未闭问题。每次签发前立即核资格。
2. 相同的历史前缀、配置与实现身份固定。若实现显式复刻[受限实验](32-公开动作的自主提问、两轮修订与范畴映射复算.md)，计数应完全一致。生产若采用更强的语言，须逐问题对照，解释首处分歧，不强迫生产选中示例偏移。已知过程不相同却只用净差证明全程、未读后继授强权、被撤旧证复活和反例误放均为零。
3. 同一问题先后产生的读法必须在共同机会集上对照。旧错新对、旧对新错、旧对新未知、旧未知新对单列，再按完整动作、对象、联合目标和后续独立事件汇总。真实因果和控制仍按合法可比干预、保持及完整后继复核。确定性证明要求逐项 100%，经验准确率另报分母、覆盖和置信范围。
4. 保留配置原值与原有实验，严格公开接口。按[两阶段批次及动作覆盖](26-由反例扩展结构与运算的两项实施验收.md)执行 25 款每款 50 步和后续每款 300 步。应有独立的原生失效注入。同一用途若失去唯一数学证明，许可必须停止。有效替代路径必须有独立见证。按里程碑推送实现分支，并给同日中文记录。

## 六、研究取舍与可复核来源

| 研究及上游 | 直接借用的思想 | 本项目不能直接假定的前提 |
|---|---|---|
| [Categorical Automata Learning Framework（范畴自动机学习框架）](https://arxiv.org/abs/1704.05676) 和 [Active Automata Learning Based on Apartness（根据可区分性主动学习）](https://arxiv.org/abs/2107.05419) | 观察结构、学习与最小化的公共构造，优先积累能证明两个状态不同的后缀 | 真实环境不能任意回到每个前缀，未发现反例不等于等价 |
| [Compositional Active Learning（自动细化输入字母的组合学习）](https://arxiv.org/abs/2504.16624) 与 [Compositional Learning of Mealy Machines with Projections（用投影学习组合输入输出机，2026）](https://proceedings.mlr.press/v355/koenders26a.html) | 分解也作为学习对象。由全局预测失败回头改部件边界和共享输入 | 不能先假定可分解、局部互不干扰或动作确定 |
| [Compositional Behavioral Semantics for State Abstraction in Reinforcement Learning（状态抽象的组合行为语义，2026）](https://proceedings.mlr.press/v306/zhang26dy.html) | 先声明要保存的行为，再由局部动力学检查抽象与具体之间的运输 | 保某种输出和保持所有后继性质强度不同 |
| [Discovering What You Can Control（干预边界发现，2026 预印本）](https://arxiv.org/abs/2603.18257) | 区分和动作同时变化的信号与能由动作改变的信号 | 本次公开被动回放不满足通用因果识别条件 |
| [Synthesis with Counterexample Guided Observational Equivalence Graphs（反例引导的观察等价图合成）](https://steuwer.info/files/publications/2026/FMCAD-2026.pdf)、[Enumo（可编程的等式探索）](https://arxiv.org/abs/2609.14527) | 保留同观察程序族，把规则探索过程也变成可修改的程序 | 同样本同值不能提升成永久可替换的重写定律 |
| [CAP 推导引擎手册](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html)、[函子范畴](https://homalg-project.github.io/CategoricalTowers/FunctorCategories/doc/chap1_mj.html)、[预层和内部范畴](https://homalg-project.github.io/CategoricalTowers/FunctorCategories/doc/chap2_mj.html) | 目标操作推导、分量与自然性、候选范畴本身的结构核验 | 软件能核已声明图式。哪些观察不可省需要上层用途、原始发生和反例来决定 |
