# 面向 Codex 的构造语言与对象能力实施计划

> **实施补充**　继续执行本文两个里程碑时，请同时使用[第 33 篇的源码接线与验收细则](33-面向Codex的最小基础与递归发明实施计划.md)。[第 29 篇](29-最小数学基础与可生长的认知语言.md)区分外部任务约定和可学习的构造，[第 32 篇](32-生成器如何发明及修订生成器.md)给出生成器迁移、计算复用及预测退化的独立检验。不得把离线修复直接登记成线上控制能力。

台北时间 2026 年 12 月 29 日，星期二。固定对照为 `impl/2026-12-26-v22-cap-gap-cognition` 的 [50cef03e7fe0](https://github.com/zdx3578/TddESCat/tree/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。本文补入[原两阶段实施计划](21-面向Codex的自动提问与两阶段接线验收.md)，沿用一条主循环、一个实际动作边界、一份证据账和两项里程碑。研究分支只交付文档和离线实测。以下接线、生产编译、线上闭环及新增官方动作均由实施分支完成。

**最高优先级**　先用一份真实回执贯通“分组失败、属性产生、事前调用、反例撤回、再次使用”，并在已出现反例的原生商接口前建立正确性保证。再把“怎样增加这种属性”提升为可生成、可核验、可撤销的程序。上一轮的 63 个维度、189 条依赖与 140 条反馈只用于独立覆盖审计。禁止把四种旧构造或本轮成功样例硬写成唯一生成规则。

## 一、具体问题、源码位置、后果和直接修改

| 具体问题与源码位置 | 当前实现逻辑 | 后果 | 直接修改和最小验收 |
|---|---|---|---|
| 差分原件的使用范围。[Grounding.jl 342–402](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/Grounding.jl#L342-L402)、[ReceiptDimensions.jl 5–35](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ReceiptDimensions.jl#L5-L35) | 已可保存逐窗编辑，另一入口计算约定读数 | 先合并为净差分会让局部往返消失，即使总画面仍有净变化 | 从同一逐窗发生索引派生净值、历史和关系。逐窗重建与逐位置往返试验都通过 |
| 进入成员学习的门槛。[MemberConcepts.jl 26–68](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/MemberConcepts.jl#L26-L68)、[MemberConcepts.jl 98–164](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/MemberConcepts.jl#L98-L164) | 从颜色连通块及末帧着手，跳过整块改变、多目标颜色，四个方向距离还要满足相邻阈值 | 没产生旧式正例就不会进入这条学习路径，跨块同步或过程中分歧易漏 | 在旧筛选之前登记发生与旧组的承诺。现有连通、距离都作为可复用读法。原始响应类无需通过其门槛 |
| 成员修订与发布绑定具体属性。[MemberRevisions.jl 47–85](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/MemberRevisions.jl#L47-L85)、[MemberMethods.jl 7–38](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/MemberMethods.jl#L7-L38) | 用其他颜色面积寻找可排除反例的列，发布要求独立支持并记录来源 | 证据纪律可复用，面积列无法容纳新生成的空间或历史程序 | 读数定义改为有类型程序和输入绑定，保留独立证据、反例及撤回入口。撤掉生成的读法要触发消费者重算 |
| 运动分组的失败出口。[EffectMotion.jl 82–114](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectMotion.jl#L82-L114)、[EffectMotion.jl 139–161](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectMotion.jl#L139-L161)、[EffectBoundary.jl 70–113](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectBoundary.jl#L70-L113) | 连通方案内依次读成员数和两轴取值数。组内混合会提前交给边界处理，与两个整组读数碰撞的路径不同 | 同一对象内部不同反应和两对象同读异动，产生不同形态的未决信息 | 两处都保存原始冲突端点、被合并依据、已尝试读线及正确输出。前者求成员属性，后者求组属性，禁止把坐标跨度当成成员身份 |
| 生成器仍有固定词表。[EffectConstruction.jl 35–90](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectConstruction.jl#L35-L90)、[EffectConstruction.jl 113–153](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectConstruction.jl#L113-L153) | 四种叶、五种合并、七个视图按类型组成折叠，分解投影也有预列目录 | 能找到旧构件的组合，无法用未登记的状态转移和读线 | 让合成的有限状态转移、图读法带着边界证明注册为新计算定义。旧算子只作合法候选和对照 |
| 生成与复核各有一份语言判断。[TypedRelationConstruction.jl 55–100](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L55-L100)、[ConceptConstruction.jl 3155–3235](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptConstruction.jl#L3155-L3235)、[ConceptConstruction.jl 3851–3857](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptConstruction.jl#L3851-L3857) | 关系目录识别指定描述种类，后续查询与预测入口还有额外限制 | 生成成功也可能不能复放，或验证者与生成者共同遗漏 | 共享类型、时间、端口定义。执行器和证书检查器使用独立计算。新增合法程序无需在两份枚举里各补一种特例 |
| 提升方法受树形约束。[ConceptTerms.jl 208–266](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptTerms.jl#L208-L266)、[Library.jl 974–1009](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/Library.jl#L974-L1009) | 可把不同调用头抽为有类型参数，保留重复绑定，并核查展开 | 若两次成功修订内部子图拓扑不同，换调用头无法表达 | 比较两个改动前后的图跨度，把带相同边界的不同内部图当参数。双向实例化恢复、保持共用身份和所有失败例 |
| 是否有可复用的方法修订机制。[DiscoveryMethods.jl 278–354](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/DiscoveryMethods.jl#L278-L354)、[GeneratorPublication.jl 105–151](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorPublication.jl#L105-L151) | 已有发现痕迹、以两个根产生删除规则、父代及提案重算，权限为比较 | 若只发布已解轨迹，就失去“为什么需要新语言”的训练材料 | 复用谱系和独立重放。把无解证书、修订差异和拒绝原因一起存入，不能衍生自动实发权限 |
| 路由和机会。[BlockedQueries.jl 28–37](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/BlockedQueries.jl#L28-L37)、[ComputeCapabilities.jl 143–224](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L143-L224)、[OnlineDriver.jl 1714–1751](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1714-L1751)、[OnlineSession.jl 1612–1635](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1612-L1635) | 有目标逆查、成员冻结及关闭。部分路线按原因字符串指定，被动观察有首项限制 | 新问题可能丢掉绑定或没有后续结算 | 缺失的映射、可读时点和消费者共同决定路由。对全部适用问题冻结基线、新答案或跳过依据，真实动作只发一次 |
| 控制目标被弱化的风险。[ControlComparisons.jl 51–90](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ControlComparisons.jl#L51-L90)、[ControlQualifications.jl 10–36](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ControlQualifications.jl#L10-L36)、[ControlQualifications.jl 242–269](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ControlQualifications.jl#L242-L269) | 原路坚持完整目标，复核授权、依赖和事前端口 | 本次局部格点平均分与完整覆盖要求不同，不能把新评分直接塞进选令点 | 将排序区间证书限制在同一评分定义的对照任务。完整目标仍逐项查缺失、相反和未知。检查签发和恢复后复核 |
| 原生任意图商及失效传播。[FiniteActions.gi 132–149](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L132-L149)、[KnowledgeDependencies.jl 387–428](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L387-L428) | 部分受约束图只核交换，依赖层已能监视读取和反证 | 不完整商或错误过并都会把失真传给后续读者 | 执行[任意图的完整等价生成和双向证书](23-从结构反例合成划分运算与递归程序.md)。把包版本、结构证明、否定范围和作用域接入依赖索引 |

## 二、里程碑一　由真实组内矛盾产生可再用的底层属性

### 先做一笔完整事务

```mermaid
flowchart TD
    Before["冻结公开前缀与可用命令"] --> Forecast["登记问题、旧预测和新预测"]
    Forecast --> Issue["唯一动作签发"]
    Issue --> Receipt["公开回执逐窗重建"]
    Receipt --> Boundary{"同段且可比吗"}
    Boundary -->|否| Close["记录无机会并切段"]
    Boundary -->|是| Score["按用途分别结算"]
    Score --> Factor{"能否从旧商读取新响应"}
    Factor -->|能| Maintain["保留证书与支持"]
    Factor -->|不能| Witness["还原相同输入和不同结果"]
    Witness --> Native["合成新读法并原生核验"]
    Native --> Pending["登记下一次可读时点"]
    Pending --> Before
    Score -->|反例| Revoke["撤证并重求替代路径"]
    Revoke --> Pending
    classDef input fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef test fill:#fef3c7,stroke:#a16207,color:#422006
    classDef output fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef fail fill:#fee2e2,stroke:#b91c1c,color:#450a0a
    class Before,Forecast,Issue,Receipt input
    class Boundary,Factor,Score test
    class Maintain,Pending,Native output
    class Close,Witness,Revoke fail
```

1. 保持现有公开回执和原始事件标识不变。从每次发生建立到相邻帧、原位置、角色及动作的可逆索引。单独标记动作前可读、回执后可读与不随动作改变三种时间权限。过去重建的属性可参与今后的训练，不能改写过去发过的票据。
2. 先在原生端新增有限表操作。传入发生身份与有序列、有效域及目标读法，返回旧商能否分解，若不能就交出旧像相同而真值不同的两个发生和首次失真投影。联合像要能复原全部输入列。未知、空集合、越界及无共同域分别记录。旧接口不满足前提就明确拒绝。
3. 再接入位置历史。按共同变化构造不依赖颜色块的组。组内冲突先检查已有列能否联合解释。若不能，从冻结时的公开投影找不同的受许可原件，合成空间重绑定及时间逆读。对多解保留不可互相替代的最小读法。不要将本轮实验的固定优先顺序写成通用准入条件。
4. 给每个候选记录定义和读者。定义说明怎样从输入算答案，作用域说明在哪种对象、哪种命令及哪段历史可用，读者说明哪个预测或控制判断要消费它，证据说明为什么允许这项结论，未决项说明哪些成员仍无答案，版本说明哪里变化会使它失效。相同程序的两次不同对象绑定要分开。
5. 接入发令前冻结和结算后修订。下次真实机会才给收益。新增读法输出不应改变本次已经签发的命令。在撤销时按读者反查，保留仍有其他有效证明的结果。无替代证明时让相应用途停用，再由新证据唤醒。

### 详细算法

```text
收到可比回执后
    逐窗核对并恢复真实发生
    对已冻结的消费者逐个结算，包括未答、预测改变和授权变化
    对每条曾经合并、遗忘、重绑定或缓存的承诺
        计算同一旧像下答案不等的发生对
        若没有，保留原承诺，仅更新独立出现次数
        否则沿构建图逆查到最早仍能恢复区别的原件
        对每个允许的事前端口，求它能分离的冲突对集合
        对每个冲突对，把所有能分开它的端口组成一个候选集合
        若每个集合都非空，求覆盖所有冲突的极小端口组
        否则对空集合对应的冲突发起语言改进或区分实验
        重新计算可读域与联合像，核验旧读法和新结果的因子
        保存覆盖范围、剩余冲突、反向投影、依赖和下一次机会
```

极小端口组按如下方式求。初始解族只含空集。每读一条冲突，对已命中其候选集合的解原样保留，对未命中的解分别加入每一个可区分端口。合并后删除所有有严格子集已入选的解。空候选集合无法通过加列解决，必须单列。每个解再逐项撤去并交付一对重新冲突的见证。只在端口有共同定义且当前目标是全域分离时这个算法精确。部分读法须同时记录不可读成员，禁止靠丢弃难例取得成功。相同代价时优先复用已物化的读法，结构极小和实际代价最低分列。

### 原生端先交付什么

| 交付 | 具体操作及拒绝条件 |
|---|---|
| 失真定位 | 对当前发生域同时取旧类和新答案。小域用核对、等化子和相对补集独立核验。大域按类保存第一个不同答案代表并返回原件。无矛盾时用 `IsColiftable` 和实际复合验结果 |
| 新商与共同读法 | 用直积的联合像实现保留两列，用全部生成边求真正等价类，构造有限集合满射。验证每边、每类生成树、覆盖、双向因子及恒等。四点桥与不连通两块均必须通过，常值过并必须被拒 |
| 传递和失效 | 原生输出按发生身份交付映射及定义域。删除或增加一项证据后检查旧商到新商是否还有因子。若分区发生交叉，回到共同发生域求联合细分，不凭类号搬迁。缓存键包含定义、绑定、证据版本、可见前缀及被证明的用途 |
| 生产协议 | 复用现有 Julia 与原生工作进程，只传有类型的有限表和操作标识。文中研究脚本的本地生成文件不能直接成为生产协议。不得执行由模型拼出的源代码，不维护第二套无证书算法 |

### 第一个里程碑怎样退出

在恢复后的同一事件账中，给出完整生命周期。原始回执能重建，冲突对可重取，新读法从未登记的程序生成，第一次事前使用可定位，负证据能撤销旧用途，后面出现独立的新机会时能重证和再用。逐一改动事后颜色、帧数、未来动作，先前冻结的定义与预测必须逐字不变。删去唯一证据后旧授权立即消失。存在两份独立证明时，撤一份仍可凭另一份重算。相同程序但不同对象绑定不能串用。

先以[固定历史](24-从逐窗差分到对象属性与历史维度.md)核对原生结构数字，再从事前选择一路核到逐次得失。对不同策略的精度改进不要求照抄离线方案，必须保留冻结旧版同口径的对照。可从 ar25 那一格沿真实事件逐步核对，但验收程序中禁止以游戏名、步号或坐标触发算法。此节点完成即向实现分支提交并推送，交出尚未授权的能力清单。

## 三、里程碑二　从表达能力失败发明新构造，并按实际价值选择

### 先明确怎样生成一个此前没有的范畴构造

**第一步，提取使用义务。** 从不能执行的实际消费逆读需要证明的等式。一个结果若要同时重建两个旧端口，要求两条投影均存在。若两个入口必须各自交出同一结果，要求两边都能降到共同读数。若一次读数要支持后续动作，要求同类输入接相同合法续读后仍然同类。若两种实现被允许互换，要求交换后每个下游读者的可观察输出不变。实现时记录真实消费图及缺失的箭头，不能靠识别中文原因去选择数学名词。

对一份失效消费轨迹，固定原始事实和欲交付的边界，再逐项删掉无关读线、约束与中间记录并复算。保留能重现同一失败且不能再删的子图。一个子图里如有多项独立失败，按最终需要确认的主张分开。如果删去某条等式仍能满足全部实际读者，它暂时不属于必要规格。对从未出现过的消费，使用独立原件的重建、候选机制对合法续读的分歧或重算结果与缓存分歧作为外部约束。

**第二步，证明旧语言究竟缺什么。** 对冻结作用域中每个可访问端口，保留完整输入签名。在有限数据上按实际结果表识别重复程序，但保留不同来源和成本。可证明的结论分三层。

| 观察到的事实 | 可以断言 | 下一步 |
|---|---|---|
| 两个实例全部准许的输入相同而目标不同，旧语言只有这些输入上的纯函数 | 结构归纳可证全部旧项都无法分开 | 回到被投影的原件寻找新增可读信息 |
| 有限类型载体和有限运算封闭，逐轮加入所有合法程序的外延直到无新表，仍无解 | 在当前有限域、指定类型和操作闭包内无解 | 增加端口、状态或见证关系，保存旧闭包作为排除证书 |
| 搜索中断、递归未收敛，或只试过若干项 | 尚未找到程序 | 保存待续前沿，允许新的证据触发继续搜索。不得据此宣布发明了新语言 |

**第三步，合成新方法。** 把旧反例中不同的可见原件映回它们的类型和前驱路径。反例两边保持同一读取边界。枚举合法来源到交付口之间的有类型图，按引入新发生槽数、保留状态数、不同读线数和可复用成本逐层扩展，等价外延仅留非支配实现。下列是由使用差异推导编辑候选的做法，不能预设出现某个故障就指定唯一构造。

```text
合成方法(受阻消费, 旧语言, 公开前缀)
    规格 = 保留实际读者所需的最小失败子图
    旧结论 = 在该作用域复算旧语言的可表达范围
    若旧程序已能交付，返回其证书并只优化计算路径
    对每对仍冲突的实例
        从失败边沿原投影反向取原件
        将两边原件按类型、角色和共享身份对齐
        找到可区分两边的最小新增读线集合，保留替代集合
        不能在当前时点访问的读线只登记为未来验证条件
    若无可用区别，返回未辨识及最早可做的区分实验
    用这些差异作为孔，生成仍满足有序边界和时间权限的候选图
    对每个候选图
        先跑造成失败的小图，再跑旧正例与旧反例
        对需要迭代的程序核验有限下降量或单调闭包
        对构造结果独立求原生图、诱导箭头与证明
        对换名、限制、扩域、组合与非法映射逐项测试
        在新历史的第一次消费前冻结程序和评分对照
    返回有独立证据的构造、未覆盖的冲突和再次求解条件
```

举例，端点问题已经穷尽时，从必须同答的原始链中删去无关发生，留下使两个端点的同答要求改变的第三项。对每个候选第三项允许把事件身份接到任一同型端口，以同一身份被读几次作为接线参数。若固定长度接线在更长路径上再次失败，比较前后两次解出的状态差异。把上次结果作为状态孔，寻找增加一个新发生时更新这张表的程序。只有在旧表无法回答而增加后的读线能重算所有既有证据时才放行。[已跑实验](23-从结构反例合成划分运算与递归程序.md)的扫描器由人提供。**实施的新增验收要求是由失败轨迹选择是否增加槽位、保留状态或扫描，不能把本次的三个端口及递推真值表硬编码。**

**第四步，从新程序得到新语言。** 区分一条可调用术语、一种参数化构造和一种改变生成器的规则。前者在给定输入上计算值。参数化构造从一张输入图产生输出对象，并能在输入态射上产出诱导映射。生成器规则接收一类旧表达失败并改写“接下来允许怎样形成程序”。三者使用同一证据目录，权限分开。

| 待保存的内容 | 如何得到，如何验收 |
|---|---|
| 输入对象与允许的箭头 | 从必要端口、角色和关系抽取输入图。候选映射必须逐个关系保持，给出合法恒等和复合。部分定义关系须保留定义域，不可把缺失当假 |
| 输出对象与诱导映射 | 从消费义务解出输出图。在每条输入映射上求原像分解，检查代表选择无关，恒等和两步合成相容。只有对象输出的程序只登记为读数 |
| 与旧读法的转接 | 给出新旧映射及自然性方块。只在共同域能转接就明确限制。若输入扩大使旧类合并，撤去旧的“互异”读者，不能继续按类号使用 |
| 可执行语义 | 由有类型端口生成有限调用图。保留解释、编译、原生证明三方的输入版本，编译前后对真实实例以及空输入、置换、重复发生核对 |
| 构造方法的提升 | 对两次成功修订分别提取旧子图、保留边界和新子图。按有序输入、输出及同一发生多次引用对齐，求共同部分，并把不同内部片段替换为有类型的孔。把各自实参放回必须恢复原图。若不能恢复则拆开方法 |
| 资格和撤销 | 分别授予结构、预测、计算优化、行动和再生成权限。新方法开始只有比较权。祖先反例、源数据、读法或适用域变化要沿实际读者重证，不得由子代反向证明自己父代正确 |

把版本变化作为可研究的对象。对每次语言修订保留旧语法能解释的片段、两版都能恢复的共同边界、新增的生成操作与旧程序的翻译。若旧权限在新版本中被扩大，原授权一律不能沿翻译自动传递。把多次图改写在相同边界上组合，逐步合成与直接重放必须一致。若另一任务只复用了旧程序展开结果，登记压缩。若旧生成器在同一可见域有完备无解证书，新生成器给出合法程序并能在另一类反例上再次生成，才登记为相对旧语言的表达扩展。

### 如何由失败自动产生依赖、反馈和计算次序

- 对每个实际读者记录所用列、版本、时间、绑定和证据。依次屏蔽来源并允许替代证明接管。得到多个极小充分来源集合，集合内部为联合依赖，集合之间可替代。未见某类反证的结论要监听该范围未来新增的记录。
- 反例沿仍有效的证明逆向传播，定位第一个不再交换的图。只有部分定义域失效时缩小授权。对全部路径都需要切断的问题，求与每个有效支持至少相交的极小集合。改变这些来源再正向复算，不能把责任默认交给提出问题的最后一层。
- 由缺失的结果类型与权限逆查能产出它的程序。没有程序时进入上一节的合成。已有程序而信息不足时向最能区分候选的公开续读或合法动作提出需求。对循环依赖从外部证据出发逐层闭包，只有互相引用且没有独立事实的环不构成证明。
- 预测、控制和计算三个读者分别结算。对已可读的候选先做因子去重和不改变决定的区间检查，再估计新增收益与实际成本。详见[问题价值的实测和公式](25-问题价值与同前缀双命令检验.md)。相同动作上的多项观察只签发一次。纯计算实验不能自行获取动作权。

### 接入控制前的硬条件

1. 继续沿现有完整目标、对象绑定、因果比较和资格交接检查。候选与在用方案共享公开前缀，命令和目标事前封存，点击必须经过坐标换算与公开回显。ACTION7 隔离。比较真正执行过的两条命令，其余保持未知。
2. 对每个目标格分别保存命中、矛盾和未知，单独计算副作用、后继可用性、目标完整满足及公开关卡进度。按动作与对象分层展示机会、配对差异、覆盖、退化及跨游戏不确定性。大量同一步相邻位置不能当成独立的因果证据。
3. [双命令实验](25-问题价值与同前缀双命令检验.md)中的区间只为“加一平滑的子集读法与期望格点命中和”作证。正式完整目标如果发现任一必要项已矛盾，可否决完整覆盖。欲证明完整覆盖，仍须所有项通过。需要输出详细证据时，不能只写排序。
4. 同时比较弱基线和当前生产策略。本轮在用策略仍胜新排序器。必须保留原授权，拒绝由新读法直接换令。只有新前缀、独立目标、完整后果与当前主路比较均支持，按已有授权机制限制到被证实的上下文。结构、覆盖、预测和实际控制四张结论分别报出。

## 四、交给本地 Codex 的回归和产物

| 验收到哪里 | 复用入口及要增加的断言 | 否决条件 |
|---|---|---|
| 相邻差分与成员 | [v21_member_concepts.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_member_concepts.jl)、[v21_member_revisions.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_member_revisions.jl)、[v21_effect_motion.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_effect_motion.jl)。封存逐窗输入，验证旧组分裂、不同颜色块共同变化、全变及部分定义域，撤一列后原冲突必须恢复 | 只在旧连通块成功后才触发，或把变化模式直接升级成物体 |
| 构造新词 | [typed_construction.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/typed_construction.jl)、[construction_methods.jl 42–83](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/construction_methods.jl#L42-L83)。从生成和解释两端同时撤去指定高层算子，保留低层权限及独立判据。置换局部类名、按类型重排行列并更换教学域，保留实际时间顺序 | 隐藏调用旧高层方法，或将输出标签和游戏编号作为输入 |
| 原生图及函子 | [test_v22_constructions.py](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_constructions.py)、[v22_quotient_paths.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/bench/v22_quotient_paths.jl)。复现四点桥、过并、空对象、置换、删边、嵌套包含，验合成与自然性 | 只比类数，生成器与复核器共享错误答案，漏验诱导映射 |
| 生长方法及撤证 | [v21_generator_edits.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/bench/v21_generator_edits.jl)、[v21_generator_lineage.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_generator_lineage.jl)、[v21_dependency_reproof.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_dependency_reproof.jl)。封存父代与子代，用无共同训练根的另一类失败重新生成。撤回父证后验证可替代路径 | 子代靠触发例自授，或只产生等价缩写却称语言扩张 |
| 机会与行动 | [test_v22_feedback_effects.py 159–201](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_feedback_effects.py#L159-L201)、[v21_capability_selection.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_capability_selection.jl)。逐次比较全读、按需读、删属性和生产策略的真实后果。错换动作和并列处理单列 | 用回执后变量决定本次提问、用单臂想象收益、放宽完整目标或没机会却报成功 |

**运行次序。** 使用 [v22_public25.toml](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml) 与 [v22_acceptance.py 322–376](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_acceptance.py#L322-L376) 的既有入口，先核公开协议、历史原件和原生运算，再做接线、方法重放和干预。用[构造脚本](26-构造方法的原生复算程序与证据索引.md)与[属性和控制脚本](28-对象属性和问题价值的完整复算程序.md)的固定档案作为回归。新实发使用独立前缀，保留现有配置，先做 25 款各 50 步的逐步检查，再对 25 款各 300 步同配置验证。不得把选型历史再次作为未见验证集。每五步及尾窗输出原始冲突、未读理由、读者、新旧预测、反证、复用、撤证、动作覆盖与重复计算来源。

**本次可以直接引用的离线验收基准。** 342 个教学图上端点无解，递推候选唯一。4,858 张完整留出图双向因子一致，直接余等化接口 41 次错误必须可复现或给出修复版本与重验。1,443 条包含路径的共同商出现合并。729 次成员组分裂中 536 次同色仍冲突，194 次在可读域完整分解。按需与全算的两类 1,014 次比较均同判。这些是原始研究复现锚点，新策略另按相同分母和新数据评价。不要把这些计数硬编码为生成条件。

每个可复验节点向实现分支提交并推送，持续开发中约每二十分钟保存一次。提交说明列出分支、完整命令、证据引用、失败项和实际权限。中文记录放实施当天的独立日期目录。最终应能拿出一条自动增加底层读数、一条自动产生构造方法、一条因不值得而停算、一条撤销旧读者并在新版本重证的真实完整链。没有证明的环节明确保留未验。
