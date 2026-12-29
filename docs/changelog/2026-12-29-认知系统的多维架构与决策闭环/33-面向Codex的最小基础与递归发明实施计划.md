# 面向 Codex 的最小基础与递归发明实施计划

台北时间 2026 年 12 月 29 日，星期二。代码基准为 `impl/2026-12-26-v22-cap-gap-cognition` 的 [50cef03e7fe0](https://github.com/zdx3578/TddESCat/tree/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。本篇在[上一版两个里程碑](27-面向Codex的构造语言与对象能力实施计划.md)内继续细化。保留既有公开交互驱动、原生工作进程、证据依赖、授权与撤销机制。禁止为研究实验另起一条生产主循环。

**交付主线**　先让一个现有消费者只凭发生、合法输入和独立答复产生自己的要求，再让它的失败修订记录成为下一层生成方法的输入。整条链能从空高层词表启动，能在新例上拒绝错误发明，能保留旧证书允许的新用途，能在新的失败族上复算。不得从本次日志抄出四状态、十六颜色、两个鉴别问题、三条读线或某个固定深度当成生成规则。

## 一、针对实现快照的源码审查

| 具体问题与代码位置 | 当前逻辑 | 后果与耦合 | 直接改法 |
|---|---|---|---|
| 消费要求写在源头。[CardinalityRequests.jl 54–73](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CardinalityRequests.jl#L54-L73)、[CardinalityRequests.jl 85–114](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CardinalityRequests.jl#L85-L114) | cardinality_pair 直接计算非空、与锚点同数。下一步按头两份证明和既定撤销形成要求 | 即使后面自动求参数和签名，任务种类仍由人给 | 先截取真实调用的有类型输入与冻结后继。旧判断在隔离的纯重放中充当读者，不把谓词、命中数或中间答案交给合成器 |
| 可复用的需求承载。[ComputationRequests.jl 93–147](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputationRequests.jl#L93-L147)、[CardinalityLearning.jl 201–251](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CardinalityLearning.jl#L201-L251) | 已包含目的、阶段、剩余能力、实例边界、输入绑定、来源和前缀复核 | 重新设计第二份请求对象会造成权限旁路和双份撤证 | 沿原请求补充可替换输入位置、原输出等价判据、被阻塞的实际读者与证据水位，沿现有快照重放 |
| 参数与状态识别。[HandlerSynthesis.jl 24–108](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/HandlerSynthesis.jl#L24-L108)、[HandlerSynthesis.jl 144–179](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/HandlerSynthesis.jl#L144-L179) | 可删列验证签名，原词头仍是计数区间，状态挑战主要撤去一个来源并回到原冻结根 | 只测单次撤销会漏掉两次变化后才能显出的区别 | 接入真实连续变化的后继。先求同答商，再按合法后缀分裂。共同不可观测与未试分支分开 |
| 处理器的语法及裁判。[HandlerPrograms.jl 4–43](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/HandlerPrograms.jl#L4-L43)、[HandlerPrograms.jl 191–196](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/HandlerPrograms.jl#L191-L196)、[HandlerPrograms.jl 262–291](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/HandlerPrograms.jl#L262-L291)、[HandlerPrograms.jl 333–364](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/HandlerPrograms.jl#L333-L364) | 七项测试、四种调度、区间裁判、预列插入移除关闭测量选项 | 从给定菜单选出一个解释，若验收也只生成菜单内样例，无法发现共同遗漏 | 从实际子消费合成部分表，有冲突先补区分问题。原有人工合同作为破坏性测试和显式用途。本轮主动查表路径不读取旧菜单 |
| 受限搜索被误判为语言无解。[ReadSynthesis.jl 3–81](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ReadSynthesis.jl#L3-L81) | 已能从结果类型逆求需要的输入，按同型外延去重、记首反例，之后按算子表与深度做笛卡尔积 | 在给定深度无匹配与手头信息不可能区分不是同一结论 | 保存每个被合并项的反向前驱，先查同输入异答的证明。资源中断标记未完成，只有穷尽或归纳证明才允许宣称该语言无解 |
| 上下文与必要读线。[RecursiveDiscovery.jl 114–216](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RecursiveDiscovery.jl#L114-L216)、[RecursiveDiscovery.jl 239–295](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RecursiveDiscovery.jl#L239-L295) | 已有最小读数覆盖、求截面、无解冲突和上下文闭包，读线与上下文要外部送入 | 无现成语法名称时仍可能没有候选 | 由真实续体、缺失映射、可执行后继和观测差异生成上下文。共享相同证据的计算只收一次新增代价，保留各读者自己的证明 |
| 新问题的消费归属。[CircuitLearning.jl 4275–4377](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CircuitLearning.jl#L4275-L4377)、[CircuitLearning.jl 4393–4411](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CircuitLearning.jl#L4393-L4411)、[CircuitLearning.jl 4751–4767](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CircuitLearning.jl#L4751-L4767) | 已能从未知历史问题、闭合失败与独立反例产生后续协议要求。局部按范围、前缀与步骤判断重复 | 物理实验相同、用途不同的后加入要求可能在该处被跳过 | 实验身份不变，消费身份另按目的、待证结论、版本和来源区分。同一实发只记一次，每项消费分别核销和失效 |
| 修改生成器的语法很窄。[CoverModifiers.jl 7–25](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CoverModifiers.jl#L7-L25)、[CoverModifiers.jl 119–218](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CoverModifiers.jl#L119-L218) | modifier_syntax 限至三步，当前版本有十二个语法项，干预与拟合以给定改动为主 | 新内部拓扑和多点共享参数无法由多试同一名单得到 | 把真实修订前后图及共同边界作为普通输入。先生成可恢复实例的小规则，再把那次生成记录引用为更高一层的样例 |
| 元规则发布和复原。[ModifierPublication.jl 69–106](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ModifierPublication.jl#L69-L106)、[ModifierPublication.jl 128–175](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ModifierPublication.jl#L128-L175)、[CoverModifiers.jl 231–238](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CoverModifiers.jl#L231-L238) | 父代、独立目标、纯计算重放和恢复已有机制。供给项与求解次数的降低可影响采纳 | 只比较工作项不能证明墙钟或净成本下降 | 将生成器、产生它的规则、采用方法及编译证书分别版本化。恢复父代后核给定读者答案和来源，性能单独测 |
| 自省只留局部见证。[SelfForecast.jl 71–162](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/SelfForecast.jl#L71-L162)、[SelfWitnesses.jl 4–50](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/SelfWitnesses.jl#L4-L50) | 当前结算已知诊断类型，部分见证沿首个错误写点生成 | 首例足以否决，不能说明完整遗漏范围和多方依赖 | 按差异纤维保存可回溯索引。先交最小见证，必要时再读同类其余成员。保留未结算、无机会和未知原因 |
| 收益归因。[InformationRoutes.jl 108–153](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InformationRoutes.jl#L108-L153)、[CountPlan.jl 202–219](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/CountPlan.jl#L202-L219) | 可对内部选择做有限组合消融，已有输入、读者、答案、来源、撤销和维护代价的比较 | 从发明到采用到真实后果之间若合成一次总分，会误授控制 | 复用纯比较，消融单位由真实依赖反算。未实发的另一条命令不能记作真实收益。维护成本缺失时仅报可核查的工作量 |

## 二、里程碑一　消去手写的消费谓词与局部更新表

### 第一笔可合入的改动

1. 对现有计算请求封存调用之前的原始发生、实际输入、允许替换的端口、来源、原续体、时间权限与独立输出。原续体指读者取得答案以后原本会做的纯计算。它可以给合法子请求一个答复，不能实发、改写环境或训练自己。原消费器本身随版本锁定。
2. 建立事实与义务之间的映射。针对相同事实，逐个读者记录输出是否改变。两个候选在所有已试使用中一致时保留同答类。适用域差异也看作可区分输出。未执行的组合不补为失败。
3. 抽下原来的非空与同数分类，令合成器只看已许可的输入投影和消费者答复。对已观察的单对象作局部读数，对同一合法输入内可组合的两项请求读者复算。组名由实际读数组成。出现全新类别立即扩域。已填表格再次出现不同答复时不能覆盖，转入最小上下文查找。
4. 原生验证联合像、映射因子、可合成性和真实读者结果。只对确已证明的代数律使用等价归约。单项或双项不可合法重放时保留未知，退回该问题的未识别状态，不直接取旧分类答案作为新证据。
5. 让同一公共事实承载多项消费，例如完整动作目标、末端画面、逐窗重建、读法扩容和计算复算。分别验收后再形成共享读取计划。一项消费没有权限不能阻塞其他已获许可的纯计算。

### 义务是怎样被发现的

```text
提取使用要求(冻结消费, 原始事实, 候选解释)
    取出确实发生过的合法输入与结果
    只在同一时间边界比较同类型响应
    若撤去一份输入使原先相同的摘要对应不同结果
        保留最小输入对与造成差异的读者
    若所有旧证据都无法区分几个解释
        对原有成员的合法子请求，分别求每个解释的输出
        将候选按输出形成商，消除无法缩小候选的询问
        求能将仍需区分的候选对全部分开的最小联合读数
        冻结询问后重放独立消费器，只撤掉被否决的解释
    若所有合法内部询问都不能区分
        反查是否有可由后续真实动作区分的机制与公开后果
        若没有，输出本用途下暂时等价，不擅自确立唯一解释
```

对每个未分开的候选对，取能区分它的询问集。没有询问能分开时保留该对，不能强求全体唯一。对其余集合求极小命中集，先按是否解除真实阻塞，再比较额外调用和共同前提成本。当有可校准的旧频率时，可按询问前后候选类别分布的期望熵下降估计信息量。没有可用先验时，报告最坏情况下仍存活的最大类大小。若不同类别不影响任何真实用途，除必要的证明义务外不主动推进。

### 由依赖关系推导调度

首先保留物理先后和原始证据。再为每个读取时点求所需的最小作用域。对一份作用做“删去、重排、重绑定”纯重放，保留会改变结果或权限的关系。对不相交且验证交换的作用，允许共享或重新排序。对同一地址合并有序自映射，求其在剩余读者上的因子。投影到末端已相等但中间读者不同，必须先在中间切开。若公用结果被撤销，按实际读者版本重新求替代证明。禁止拿末端证书声明全过程相同。

在原生工作进程中，以 `MapOfFinSets` 承载有限读数，以 `CoastrictionToImage` 与 `IsColiftable` 定位是否丢失区别，以 `UniversalMorphismIntoDirectProduct` 和 `Colift` 计算联合修订并以 `PreCompose` 核验。一般商沿[先前四点反例的验收办法](23-从结构反例合成划分运算与递归程序.md)独立生成全部等同并复核，不能只比较类数。文档实验中的本地有限表脚本不得直接成为生产协议。

### 从合法结果反求执行决定

第 32 篇第九节应作为独立的删除试验。移除“首次不同就停止”的执行器、首差标签和由该标签提取的教学补丁。冻结五款中的时间和行方向原件。只给验收器完整引用，允许它接受任一合法分离位置。行动程序只能看到当前公开端口及自己已经取得的局部记忆。

```text
从后继构造执行决定(发生图, 允许的局部观察, 独立验收器)
    把每个可验收的终端结果连向原来的使用请求
    从末端逆向求每个位置上尚有成功路径的合法操作
    将起点设为第一批实际需要计算决定的位置
    对到达位置按局部可见输入分组，求组内允许集的交
    若某组交集为空
        取使交集为空的最小发生子集，追回被投影的共同信息
        在实际可用端口中求能使各组恢复可选操作的投影
        若现有端口都不够，将已访问前缀的可区别后继转为记忆问题
    若新组只有唯一可继续的操作，展开其真实后继并再分组
    若多解持续存在，分开保留待询问的策略及其代价
    解释所得程序，逐条核验实际所到结果，无候选则按未知处理
```

发生图为有限无环图时可逆序处理。有环且所有选择由内部程序控制时，从有效终端求可达最小不动点，给每次继续提供严格下降的到达层数。若同一操作可能产生多个外部结果，要求保证时必须每个已允许的后继都满足，未知分支不能填为成功。逆向可达只排除连某条成功路径都没有的操作。部分可见时，同一局部决策可能在不同隐藏状态下要求不同后继。必须另查是否存在统一可执行策略，必要时按仍可能的状态集合展开。不能直接把“有一条成功路径”当成可控。

验收先证明在起点只看边界可行，在实际后继中单读边界和单读是否同值都失效。再验证两者共同可行。复算应在 5,676 条留出请求上得到 51,390 次位置访问。换任务为允许回退或需要全部见证，必须重新求证而不能沿用停止规律。在现有处理器合成和原生有限映射测试中各加一处，分别检查执行策略与独立证书。

### 第一个里程碑的验收

| 现有测试入口 | 必须增加的操作和断言 |
|---|---|
| [v21_computation_requests.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_computation_requests.jl)、[v21_cardinality_requests.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_cardinality_requests.jl) | 从学习器输入剔除终态语义、命中数和旧判词，冻结消费者保持不变。换名、交换输入、重复发生及不同读者分别复算。改变未来帧不得改变已冻结要求 |
| [v21_handler_synthesis.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_handler_synthesis.jl)、[v21_handler_replay.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/bench/v21_handler_replay.jl) | 让不同的候选在整批档案上全部答对。系统仍需发现合法子询问和最小性证书。给一个不能分解为二元规则的读者，必须返回冲突或未知 |
| [v19_recursive_discovery.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v19_recursive_discovery.jl)、[v22_fibre_synthesis.g](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/bench/v22_fibre_synthesis.g) | 原生端覆盖只读旧值、只读写口、联合读数、多对一身份、缺失分支和换名。删除后继时禁止用原根填补 |
| [v21_cardinality_gates.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_cardinality_gates.jl)、[v21_cardinality_learning.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_cardinality_learning.jl) | 一份证明撤销而另一份独立证明仍在，原结论可重算。撤完后失效，出现新证据后重新验证。两个用途共享同一次外部动作而分别结算 |

复算[第 34 篇](34-消费义务与状态构造的原生复算程序.md)，第一条路线保留四个同答解释，主动识别后剩一个。第二条路线独立合成运算，缺一个有序对时不允许直接猜。局部重建给出 13 与 16 状态的相对下界及 4,078 窗重建。最后要有一个实际消费者在下一步利用自动产生的要求，原读者仍能独立核验。实现分支在此节点提交并推送。

## 三、里程碑二　从修订轨迹中生成新方法，并在同一账本上递归改进

### 先保留怎样发明，再让它成为普通输入

每一次替换都要能解释四个问题。触发证据说明原来哪两个发生被误作相同。改动边界说明新增接口可以读取什么，不能获得哪些权限。修订内容保留修改前后可执行图、保持不变的端口和真实新引用。后续结果分别说明原冲突是否消失、旧证书是否保留、独立用途是否改善及代价怎样变化。这四项来自原事务记录，按引用取得，不重复写整份画面。

同一个生成器的权限依次按用途分开。能产生可解析表达式，只能参加结构复核。通过结构检查可以在限定域内作答。用于预测还需事前签发，实际使用另需比较。能产生子生成器不能自动把任何资格传给子代。调用外部动作只能沿现有控制授权路径。

```mermaid
flowchart TD
  Prior["冻结原生成器与原使用"] --> Trial["重放同一批失败及其真实修补"]
  Trial --> Bind{"输出参数能否从输入绑定"}
  Bind -->|不能| Need["追回缺失操作的实际来源"]
  Need --> Trial
  Bind -->|能| Generalize["抽取可逆实例化的规则"]
  Generalize --> Check["在另一失败族重新生成"]
  Check --> Kind{"实际差异是什么"}
  Kind -->|旧证书失效| Withdraw["拒绝新作用域并撤证"]
  Kind -->|结果相同但省计算| Speed["限制为优化权限"]
  Kind -->|带来新能力| Later["冻结后续真实检验"]
  Later --> Logs["登记新一轮修订痕迹"]
  Speed --> Logs
  Withdraw --> Logs
  Logs -->|仍有可区分的未决问题| Prior
  classDef origin fill:#dbeafe,stroke:#1d4ed8,color:#172554
  classDef choice fill:#fef3c7,stroke:#b45309,color:#422006
  classDef rule fill:#ede9fe,stroke:#7c3aed,color:#2e1065
  classDef applied fill:#dcfce7,stroke:#15803d,color:#052e16
  classDef stop fill:#fee2e2,stroke:#b91c1c,color:#450a0a
  class Prior,Trial,Logs origin
  class Bind,Kind choice
  class Need,Generalize,Check rule
  class Speed,Later applied
  class Withdraw stop
```

### 通用算法，不能只复刻三条实验读线

1. 从目前无法恢复的真实结果沿数据依赖反查。对两次失败的原始输入先比对时间可见边界、事实身份、未被投影的成员和原程序实际访问过的算子。将仅存在于回执后的量列为验收条件，禁止成为事前输入。
2. 从历史修补中按有序类型端口、允许效应、共享成员及必须交付的外部读者对齐。保留相等子图，把不同子图组成实例向量。按多列联合像识别变量，分层绑定。碰到图结构不同，先找可以共同恢复的外边界。不能保持共享、次序或权限就拒绝这种推广。
3. 从输出中减去已绑定的参数得到缺失前提。对每个未绑定参数，回查哪条原始读取能在所有实例中恢复它。已存在一一对应时检查投影及类型相同。只有联合才足够时，使用第一阶段相同的集合求解法。任何依赖修订完成后才能得到的答案都不合格。
4. 逐实例还原原输入输出、旧程序与修订程序。原始行为有分歧且目标还未定时，保留多种程序和下一项可区分请求。对递归程序至少要给有限域单调闭包、严格下降量、无重复的有限前沿或可中止的未决续体之一。没有终止证据不得宣布所有输入都能得到答案。
5. 以另一个失败族检验生成方法。由新任务自身合法的最少示范实例化规则。任务的正确答案、发生编号、程序名字和来源文件不能参与决策。换名并打乱输入表的物理行号，保留原有因果次序，要求输出仍有对应。给出双分支、不可交换、权限不同或同型却不同角色的破坏样例，验证系统会拒绝过度泛化。
6. 把“由证据产生该生成器”的计算也作为普通可重放程序。重新进入前五步时，输入由世界发生改为生成活动。每次递归都必须带来一个新反例、尚未覆盖的消费、可验证的成本差异或新可用证据。相同输入水位、作用域、问题和规则版本再次出现时立即共享未决结果，禁止自证循环。

```text
修订方法(失败, 当前生成器, 可信执行边界)
    冻结父代、前缀与实际读者
    见证 = 在该读者的可见域求最早不可替换对
    若读者要求并不唯一，先提出能分开活跃解释的合法子询问
    若所有合法证据相同，登记不可辨识与唤醒条件
    取两份来源独立且类型边界可对齐的成功修订
    若没有足够来源，保留字面补丁和所欠证据，不推广
    规则 = 从输入和输出的成对改动抽取参数及共享引用
    对每个无来源的输出参数
        映回真实改动时得到该值的操作
        只保留允许在将来的调用时点读到的最小前提
        用新前提重建规则并反向还原每个实例
    解释新规则，重跑原触发例、原有约束和一份独立未见失败
    对结果、成本、证据撤回和适用域分别判定
    若子代改变预测或动作，只登记待结算的比较方案
    记录本次产生规则的活动，交由同一个修订入口处理新的失败
```

这段算法仍要有一份可执行的最初解释器。用原生成器生成新生成器时，只允许输出纯程序和可检查的证书。不得执行任意外来代码、放宽公开边界或把后见输入塞回旧定义。尤其禁止让被评分的生成器同时改变评分目标、选取只对自身有利的分母或删除失败记录。

### 新语法怎样进入并离开方法库

在生成规则的原发布路径追加可逆登记。首先从成功修订的输入类型、引用共享关系和可见范围生成形成规则，再把改动的有类型表达式作为定义展开。对内层与外层的参数分别改名，逐次代入，遇到引用捕获立即拒绝。向使用方公布的每一种操作都要能回答“如何取得实参、怎样展开、谁消费结果、撤销后如何恢复原图”四个问题。

首次发布只开放经核验的纯计算。新语法参与下一次生成时，保存直接用原语构造与使用新语法构造的可比轨迹。撤去该新词，展开定义，再从同一输入重做。若结果相同，分别核算搜索、解释、存储和维护成本。若无法展开，要求给出新的信息来源或执行能力以及相对旧语言的分离证据。若连解释都没有，只登记为待解的语义要求。将验证器本身纳入修订时，冻结旧验证器与独立公开原件，由第三方可重放检查器比较新旧接受集，对首次新增的接受与拒绝分别提取最小见证。禁止通过放宽评分扩大自身成功率。

### 递归改进怎样选方向

| 最小可复核证据 | 该改动的地方 | 再次使用前的核验 |
|---|---|---|
| 原件中确有不同，当前允许读取的列全相同 | 生成新读线或新作用域 | 同一失败对可分，旧正例与未定义情况保持 |
| 新程序能读出差异，却只有原作者能填某个参数 | 上一层生成器的前提绑定 | 删除新前提重现无来源，换操作能从真实示范恢复 |
| 新程序总消除训练冲突，后续独立预测退化 | 采用条件、样本可复用性和比较方法 | 下一批相同机会先冻结旧新输出，覆盖、损失、逐游戏与按机会加权全部报告 |
| 同一答案反复重走相同前缀 | 执行与物化策略 | 纯程序、无失效、相同输入版本。撤销缓存后答案及来源不变，另测总成本 |
| 切掉所有已知读数都不影响最终决策 | 当前问题的价值或需求有效期 | 证明决定不变且无独立学习义务，允许不执行。目的改变时可重开 |
| 新读者、验证器和生成器互为唯一支持 | 证据根与权限 | 回到独立原件或另一条真实干预，不能沿环授予新资格 |

**第 32 篇的真实退化必须留作回归。** 一帧参照和新增深度都固定到相同命令、位置、原色和片段。每次新发明必须同时记录条件化前后支持量、首个矛盾以外能独立检验的样本、既有触发对是否又被合并、下一次适用结果和新增代价。把这些生成活动当样本，学习“在什么条件下需要保留原方案”。禁止直接用一组人工阈值吸收所有退化。上一轮探索过的候选不得在相同数据上重新声明为独立成功。

### 必须接入和新增的测试

| 测试入口 | 具体断言 |
|---|---|
| [v21_cover_modifiers.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_cover_modifiers.jl)、[v21_modifier_publication.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_modifier_publication.jl) | 空高层词表下生成新的规则形状，不能借用原十二项名称。缺前提时拒绝发布，同输入异输出必须再提问。父代失效、同名重绑、撤销后恢复均复算 |
| [v21_synthesis.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_synthesis.jl)、[v19_branch_synthesis.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v19_branch_synthesis.jl) | 新增问题接入真实分支。搜索中断不能改成无解。重复变量不可拆散，内部变量不得被外层捕获。新算子未提供的读取权不能由程序自发增加 |
| [v22_self_forecast.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_self_forecast.jl)、[v22_information_routes.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_information_routes.jl) | 对同一个消费者逐个屏蔽新程序、生成规则、修订程序。分别记录可见答案、决定、命令和真实回执。预测错、识别不了、没有真实作用机会必须分开 |
| [v21_modifier_queue.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/bench/v21_modifier_queue.jl)、[v21_generator_lineage.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_generator_lineage.jl) | 两次不同修订可归纳出生成器。对生成器的构造过程再归纳，必须有新的未绑定参数反例、修订及独立迁移；原来源的改名复制无资格充当新证据 |
| [test_v22_feedback_effects.py 159–201](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_feedback_effects.py#L159-L201)、[v21_dependency_reproof.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_dependency_reproof.jl) | 实验步骤去重不吞掉消费者，替代证明可接管，所有独立证明失效后撤证。若只优化工作量，必须走原方案、候选、恢复原方案三次比较 |

## 四、主路验收与不应夸大的结论

沿用 [v22_public25.toml](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml) 与 [v22_acceptance.py 322–376](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_acceptance.py#L322-L376)，不增加环境变量，不更换运行参数来取得表面收益。先按[消费及状态复算](34-消费义务与状态构造的原生复算程序.md)、[方法复算](35-生成器提取与方法改进的完整复算程序.md)固化结构回归，接入原生进程后逐条核对。新公开实发沿原计划先 25 款各 50 步，再 25 款各 300 步。相同初始条件下对齐分叉前的每次判断，分叉后分别跟踪各自轨迹。仅使用正式公开回执。ACTION6 保留真实横纵坐标、网格到屏幕变换和回显。ACTION7 单独隔离。动作对对象、最小共同因果支持、目标绑定、完整结果和非目标副作用必须分别有证据。

每五步和每个片段结束时输出以下可复算内容。新出现而旧目录没有的问题由哪一个消费区分，旧程序在哪一步不能表达，新增前提从哪里取得，生成规则有没有改变，新增方法何时首次被调用，哪个后续反例令其退回，哪些原生证明被重算，哪些逻辑工作实际减少，包含维护和通信后的净耗时如何。没有独立比较时明确写未验证。

最重要的退出证明是一笔可从头重放的两层修订。拿掉人为指定的高层谓词，系统自己发现一次必要消费；拿掉相应术语，系统由反例形成可执行程序；拿掉该生成器，系统从生成过程的失败和独立示例重造它；在另一批未见失败上再运行生成程序。最后至少给出一次不应采纳或应撤销的真实例子。结构成立、预测有效、节省总成本、控制有效和发明方法改善独立报告。每个已验收节点向实现分支提交推送，持续开发约每二十分钟留存一次，中文记录放在实际实施日期的独立目录。
