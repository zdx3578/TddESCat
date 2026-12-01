# V15｜Codex实施总入口与提交级闭环计划

台北时间：2026-12-01，星期二；本会话复核开始于20:51。**这是实现前的施工计划，V15代码和正式验收尚未完成。**

本文件把下午V14的实际修复、V15必须新增的功能、真实验收及提交先后关系连接起来。数学与接口合同继续由[01 架构](01-V15多层惊奇与统一代数认知演化架构.md)、[02 生产规格](02-V15生产实现与逐动作闭合实施规格.md)定义；本文件负责告诉Codex先改哪里、必须一并接通什么、何时可以提交以及凭什么完成。旧报告的缺口描述不能覆盖较新的实际源码。

## 1. 先认清今天已经做到哪里

本次通过GitHub connector回读：

| 项目 | 固定基线及用途 |
|---|---|
| 仓库 | zdx3578/TddESCat |
| 实现分支 | impl/2026-11-30-v14-integration |
| 实现提交 | [791ab830fb9b491d3310d6ef868b2fccaa7880d8](https://github.com/zdx3578/TddESCat/commit/791ab830fb9b491d3310d6ef868b2fccaa7880d8) |
| 文档分支 | docs/2026-11-26-v13-integration-plan |
| 本轮修改前文档 | [a7af9ffecf0bcb55b60e64992716644aa9dfb87a](https://github.com/zdx3578/TddESCat/commit/a7af9ffecf0bcb55b60e64992716644aa9dfb87a) |
| 原验收 | [M1配置](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/config/acceptance/v14_m1.toml)、[M2配置](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/config/acceptance/v14_m2.toml)；P01–P46、I01–I16完整保留 |
| 本轮边界 | 静态源码、提交、文档与一手论文核对；只修改中文Markdown，不运行生产代码、测试、游戏、后台计算或虚拟化 |

### 1.1 下午十次提交带来的真实变化

以下时间来自GitHub提交记录并换算为台北时间。源码接线已读取；原生运行数字仍是[作者当日记录](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/docs/changelog/2026-12-01-V14生产闭环实现/changelog.md)报告，本轮没有重新运行。

| 台北时间／提交 | 源码已经加入的能力 | V15应如何继承；仍不能据此签什么 |
|---|---|---|
| 12:23 [0fbfca96](https://github.com/zdx3578/TddESCat/commit/0fbfca9692f540131ecba097f2fd284b3c292b65) | 程序预测后态中的帧、历史、后继动作域进入目标回归 | 继续核验同一投影合同；不能把入口动作域当未来域，也不能由几份回放宣称完整规划通过 |
| 12:31 [d55d33ac](https://github.com/zdx3578/TddESCat/commit/d55d33ac1357130f6bf01aa7603a8b4d97dde9bb) | 端点按观察变量、窗口、相位逐问题反馈；目标检查必要端口 | 原P21接线已有改进；统一事件语义须复用真实读值，不重建预测值充当变量身份 |
| 12:43 [e3557015](https://github.com/zdx3578/TddESCat/commit/e35570157c98af7f977bed49f9295d16c9167982) | 固定事前条件、随机证据、联合响应及逐成员后验资格明确 | 直接事件质量保留这套归一化；不能重新引入整组点估计或按固定输入错误重加权 |
| 12:46 [727848d8](https://github.com/zdx3578/TddESCat/commit/727848d8dfc4cb92316b6fd41977063bcec70a8e) | 已确认程序/关系策略从原响应补读；稳定定义接口可跨发布复用 | 已确认动作不重发；V15新增事件内认知续算须在此基础扩展，不声称旧尾部恢复不存在 |
| 12:53 [d554106c](https://github.com/zdx3578/TddESCat/commit/d554106cfbc00f1575932761b3c01146930fdf82) | 实际表达式读集、零值与未知、资源续算、槽位重绑定；P41沿真实库依赖关联 | 保留局部缓存与替代证明，不能为统一惊奇退回全库版本失效；完整P41自然链仍需取证 |
| 13:03 [49f70a3e](https://github.com/zdx3578/TddESCat/commit/49f70a3ef7977ca283a724fae9548a4f94f46cca) | 公开推进/动作可用性按原回执逐问题结算 | 继续保留同动作多问题真/假/未知；服务问题结算不自动等于整事件L/R |
| 13:09 [ac3d3a02](https://github.com/zdx3578/TddESCat/commit/ac3d3a0269f12d902fe184c866b754e36b3a3483) | 程序、规划、条件响应已经接入公开历史 | 后续检验同一历史资格的实际消费；不能继续写成“全部历史消费者未接” |
| 13:12 [89471624](https://github.com/zdx3578/TddESCat/commit/8947162434d978af09d71c0de76445f9b9b44dd3) | 支持域逐事件三值条件、合取续搜、熟悉对象的新验证义务 | 访问完成只结束访问义务；新模型/角色/条件继续产生真实问题 |
| 13:14 [38607e42](https://github.com/zdx3578/TddESCat/commit/38607e4209bbb44b80f52ed8d487a0cc60e86ce1) | 实际选中的前瞻历史票据接入受控响应/移位矩阵 | 协议输入已存在；P31仍需真实被选多步测试的完整过程，矩阵缺失仍为未知 |
| 13:19 [791ab830](https://github.com/zdx3578/TddESCat/commit/791ab830fb9b491d3310d6ef868b2fccaa7880d8) | 计数主体/成员关系、已读空集合、深关系路径持续搜索 | 不能重复修“浅候选阻断所有深搜”；继续检验新定义是否被预测、实验与控制实际使用 |

作者记录最后报告合并构建通过798条Julia断言和18项Python测试，同时明确当前构建正式原版过程、Public25及82动作间隔待验收。本轮只确认这份报告及对应源码，不把作者专项结果写成本轮重验或M1/M2通过。

### 1.2 从下午迭代得到的实施教训

下午主要修复的是**模块之间的语义接线**：定义有了但消费者未使用；观测值与被观察变量混淆；已确认步骤与待补观察混淆；正确计算的读依赖没有进入恢复/撤回；已访问对象压掉新问题。这些都说明，新增函数、候选数量、库条数、专项通过数不能独立证明能力成立。

V15每个功能提交必须同时交付一段可执行因果链：原始来源→明确数学/语义操作→新结论或真实未知→现有消费者→反馈或可续责任。涉及可靠控制的功能还须取得以后真实公开干预及反例修订证据。文档和代码要分别写明已经接通与仍待自然过程取证。

## 2. 本轮补清的施工阻断点

下表中的“缺口”包括源码尚无的新V15责任和原实施规格歧义；不把它们统称为旧代码错误。链接均固定在791ab830。

| 具体问题 | 代码位置 | 当前逻辑 | 后果 | 明确施工方案 |
|---|---|---|---|---|
| 空effects和非既有作用形态未必成为共同语料 | [LocalEffects:505–521、599起](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/LocalEffects.jl#L599)、[SequenceCorpus:510起](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/SequenceCorpus.jl#L510) | 五类作用分派；空效果跳过或切段；原始证据仍可在档案中 | 留下帧不等于留下可召回模式；未知/保持/新形态无法持续抽象 | 每窗Δ/J/未知/边界编入同一有类型语义；确证恒等可作步骤，未明接口仍保留分段和续位 |
| 闭合循环若重跑整个settle会重复入账 | [OnlineSession:1672–2149](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/OnlineSession.jl#L1672) | 末尾无条件增长attempts/history/pairs/count；部分子模块独立去重 | 同一动作变成多次干预，后验/序列/覆盖均可能污染 | 原owner内拆一次入账与原票据评分、可续必要计算、一次裁决；不能在外层while整段重调 |
| V15事件内部中断没有现成恢复阶段 | [CognitiveStore:468–480、544–603](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/CognitiveStore.jl#L544) | ticket有无决定dispatch/settled；恢复至多一条未入账确认尾部 | 保存同一已确认事件的计算中间态后，remaining为空可能不继续 | 公开确认水位＋必要认知完成的连续前缀＋其后各事件未完根；没有新回执也恢复原事件计算 |
| 已完成事件不能简单再次排入原学习批 | [AssociationScheduler:38–59](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/AssociationScheduler.jl#L38) | 以event_ref合并，previous.complete时再排入报错 | 新词汇唤醒旧模式的要求与现有身份冲突 | 事件唯一性不变；解释工作绑定真实语义读集/版本和工作种类，同版本幂等、新依赖可重解释 |
| L若要求下一实际动作先使用会形成循环 | [原派发链:3030–3066](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/OnlineSession.jl#L3030)；02原§4.6措辞 | 上一步闭合应先于下一命令，但“实际消费者”未区分计算与未来行动 | 首个新模式可能永远不能签L，或跳过闭合强行派发 | 当前L检查已经执行的查询/召回/构造消费者及新知识；未来原版行动另证泛化/控制，终局无需伪造下一步 |
| 新概率接口可能破坏已修好的归一化 | [circuit_adapter:352–392](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/python/compute/src/tddesc_compute/circuit_adapter.py#L352)、[CircuitLearning:986–998](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/CircuitLearning.jl#L986) | 现代码按成员条件化，并只对声明随机证据重加权；新总Z公式边界未写透 | 直接合并不同Z会改变冻结权重，重复使用e会重复学习 | 按02§6.2逐参数/成员条件化、合格积分和混合；复杂事件须有合法编译；事后O只评分原模型 |
| 信息损失范围容易漏掉参数或换域 | [CircuitLearning:844–852、1011–1038](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/CircuitLearning.jl#L1011)、[QueryAbstraction:3–73](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/QueryAbstraction.jl#L3) | 当前有限向量已有结构/参数信息；新增双向损失需更多共同合同 | 同宽向量可能不同语义；只算结构却报告全部抽象损失 | 冻结M或(M,Φ)、x/μ/动作/输出域/映射；参数项按相同联合分布条件化；不可比不报下降 |
| 秩诊断既无现成命令，也可能混入非法编码 | [Rust main:169–180、251](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/rust/factor-kernel/src/main.rs#L169) | 现有布尔/有理操作；describe只给variables；合法域未必直积 | 裸rank或张量宽度会被误当残差机制数 | 完整有限块以精确M=CB和独立性证明验秩；一般域注明合法性因子与零扩展；大ATDD算子另验真实能力 |
| 开放定义仍可能只完成回代而未能预测 | [OnlineSession:1394–1442](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/OnlineSession.jl#L1394)、[RelationTasks:233–246](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/julia/TddESCat/src/RelationTasks.jl#L233) | 非数值自由输出跳过激活；空effects/advanced不生成普通producer | 因子和反统一有成果但不会改变真实实验、规划 | 同一语言分来源回代与事前推断权限；将受前态约束的关系输出接入普通producer、查询、必要目标和程序 |
| P46服务账本不证明V15整步闭合 | [v14_public_validation:890–973、1276](https://github.com/zdx3578/TddESCat/blob/791ab830fb9b491d3310d6ef868b2fccaa7880d8/scripts/v14_public_validation.py#L1276) | 已独立读部分问题结果；总门检查事件ledger和未核验问题 | 新增status/计数就可能假称每步有效学习 | 在原检查器独立重建模式、原评分、知识/用途、必要完成证书、未完水位与恢复；原断言保留 |

当前Library已有真实读集验证、作业幂等、发布前消费者校验和无关追加合并；概率成员也有冻结工件与原票据校验。V15需要扩展其**实际读依赖**和接收时刻，不重写第二套发布协议。P21/P41旧接线已经有对应修复，旧文档保留历史定位即可。

## 3. 开工前先确定三个身份和两个执行边界

不要求先创建一个大结构。只在现有所有者中表达以下不同事实，字段能复用就复用。

**原事件身份**说明真实环境到底执行了哪条命令，绑定原始命令、前态、回执与序号。全帧、多层查询、多项证明、重新解释都指向这一个事件，不能增加独立干预次数。

**语义查询身份**说明读什么：定义版本、角色/绑定、类型和合法域、相位、事前条件及证据截止。被测变量身份不能包含候选预测答案；来源查表也不能成为事前预测函数。

**解释工作身份**说明这次用哪些已知词汇和证据重新处理哪个原事件：工作种类、相关定义/绑定版本、真正正/负读集及域完整性。同一身份复跑幂等；新词汇改变真实读取时允许再解释；无关库新增不重跑全部历史。

两个执行边界必须同时成立：

- 原事实入账和原冻结预测评分只发生一次。新模型重新拟合或解释旧样本不能伪装成旧模型当时的预测。
- 来源回代允许读指定before/after；事前推断仅读before、动作、合法历史、当前绑定和已发布定义。该权限沿嵌套调用检查，不只检查顶层函数名。

### 3.1 必须沿用的所有者与调用方向

| 已有所有者 | V15新增责任落点 | 不能移交给谁 |
|---|---|---|
| Recorder／RunStore | 唯一公开动作、原始帧与真实确认 | 数学worker不能自行派发游戏动作 |
| Grounding／LocalEffects／原observations | 全窗最小模式、连续性、保持/未知、角色歧义 | 不能由概率结果反写原始事实 |
| RelationAgenda／TransitionMemory／ServiceRound | 竞争解释、具体问题、未决实验、当前任务 | 不能用全局惊奇分数替代问题身份 |
| ConceptConstruction／GuardRepair／原语料索引 | 条件、成员、关系、残差因子、反统一与可续工作 | 不建第二套按游戏分类的学习器 |
| Library／RelationQueries／AssociationIndex | 共同可执行定义、类型/阶段约束、真实依赖与召回 | 不另建只供报告使用的概念库 |
| ResponseLearning／CircuitLearning | 冻结成员/参数、直接事件质量、合格后验、历史工件 | 不把无资格概率回退为点估计或伪均匀分布 |
| OnlineSession／CognitiveStore | 唯一结算、必要计算、裁决、双水位和原子继续 | 不设独立“惊奇总控”绕过原主循环 |

## 4. M1：先把每个真实动作变成完整、可续、能影响后续学习的认知事件

这里分三个提交单元，仍然只有一个M1。提交单元完成不代表M1签收；每个提交都保存中文changelog、固定基线、接通的消费者和仍未运行的真实验收。只有已完成闭环的功能才作为可用成果，不能在生产加兼容开关或旁路来伪装完成。

### M1-A：一次入账＋所有动作的最小语义＋原事件内续位

首笔生产改动从`settle_confirmed_intervention!`的职责拆分着手，**不要从新增SurpriseManager或18个指标入口着手**。

1. 先定位原函数中会改变事实计数、history、pairs、archive、程序已确认游标、后验评分和问题账本的写入；标明只入账一次的部分，保留当前已经正确的子模块去重。
2. 在原run及认知图中保存事件的处理阶段、原票据引用及完成证书。提交阶段与对应知识变化必须原子一致；没有新确认回执也能恢复本事件未完工作。
3. 扩展`Grounding.receipt_regions/query_window`和`LocalEffects.observed_effects`：每个真实可对齐窗口生成Δ（改变事实及旧/新值）、J（已读保持的域）、未知/未对齐与公开边界。Δ/J的原子必须能回代全部已读事实，不能只保存变化像素数量。
4. 将精确关系、已知恒等和开放残差编译到原有类型语言。没有既有family也必须可查询；无法对齐的跨关/RESET不虚构旧对象对应。最终恢复不抹掉中途变化。
5. 在原observations/试验索引中登记来源，真正调用现有关系查询读出一个新增语义结果；形成当前学习材料的消费者证明。单事件不伪造两个独立来源，也不自动注册为合格跨实例控制定义。

施工文件以`OnlineSession.jl、CognitiveStore.jl、Grounding.jl、LocalEffects.jl、RelationQueries.jl`为主，必要类型签名沿`Schemas/ConceptTerms`扩展。不要移除原相位隔离；跨相位转移关系显式绑定输入侧和输出侧。

```text
for each original confirmed event with an unfinished cognitive phase:
    verify command, before_ref, receipt bytes and frozen ticket
    if not yet ingested:
        ingest once using the original ticket and before/history context
    resume only its unfinished semantic phase
    for each actual ordered window not yet committed:
        determine readable aligned domain and continuity
        construct changed / unchanged / unknown / boundary witnesses
        reconstruct all observed facts under that window
    expose these witnesses through the existing typed relation reader
    commit original event, phase, consumer result and continuation together
```

这一提交的核验直接读取原版回执。自然出现的无变化、多帧、零值、空集合、边界逐项记实；没有出现就保持未覆盖。检查恢复前后真实动作数、来源集合与已确认游标完全一致。**若仍有未表达的已读变化，不能只因原帧存在就宣布M1-A完成。**

### M1-B：当前必要拟合、局部修订、重解释及合法概率真正消费

有了原事件语义后，把02§4.2–4.5及§6.2接到原反馈链，而非另建离线报告。

- 用原冻结查询、必要用途与所有已读新变化构造影响范围；同域实际/预测关系求差、连接、蕴含与支持。单端口相容不代替联合相容，充分规则之外的新变化不直接反驳原规则。
- 先撤回真实反例涉及的资格，再按真正读依赖重验程序、目标、投影和抽象；独立端口及替代证明保持。
- 由当前真实正/负/未知外延推进既有条件、数值、成员、深关系、角色与历史前沿。改变语义后重验受影响候选；未生成部分保留前沿，不能把固定工作次数当穷尽。
- 改`AssociationScheduler.learning_dispositions`及调用方，让解释任务按真实语义版本再入队。事件计数及原评分不重做，已完成源项可以被新词汇重新读取。重解释产生新定义后，立即使用原查询/候选/实验消费者检验新增结果。
- 扩展原`query_circuit`及后验查询到部分已读事件质量，沿现有参数/结构权重计算；全部正权重责任未合格就保留未知或严格合法界。完整目标分布仍在确实需要时计算，不截断目标换速度。

具体修改围绕`RelationTasks、TransitionExperiments、EffectConditions、GuardRepair、ConceptConstruction、AssociationIndex、AssociationScheduler、CircuitLearning、circuit_adapter.py、posterior.py`，所有新增计算结果必须返回原作用/条件/问题消费者。Rust已有精确布尔/有理运算直接复用；新增大域秩接口不成为处理真反例的前提。

```text
roots = original frozen claims + adopted uses + actual semantic witnesses
for each affected owner:
    compare actual facts with original semantics on the same readable domain
    revoke only witnessed invalid scopes and recheck actual dependants
    advance existing condition/structure/role/history work
    if language or binding meaning changed:
        reopen only affected event interpretations, without re-ingestion
    if a qualified probabilistic model applies:
        query event mass under its original conditional contract
    run the existing query / candidate / experiment consumer on the new result
    persist certificates, actual reads and remaining work
```

本提交必须出现“一个真实首例留下未抽象材料，后来真实证据或新词汇自动重新召回它”的完整计算链。该链不要求立刻获得高层稳定机制，但要证明源项被用到、回代正确、新定义没有读取来源after冒充事前预测。后续源外控制仍属于其原正式责任。

### M1-C：逐动作裁决、真实续算、唯一派发和独立检查器闭合

在M1-A/B实际完成的基础上，将02§4.6的可续工作接到唯一正常/恢复入口，不能重复跑整个settle。

**必要工作判停依据**是每项责任的完成证书、实际可执行前沿、具体缺少的公开事实或真实失败。后台正在计算但暂无新结果，保持未完成O并续接原任务，不是F；真实截止才T；实现失败就是F，不能用其他局部收益覆盖。缺未来证据时提出合法区别/准备；当前不可达或不可观察则保留阻塞原因及原前沿，不制造动作或假完成。

当前L要求新知识已被实际计算消费者使用；当前R要求原票据已采用的合格用途与全部必要输出真实成立。未来真实动作用于独立泛化/控制验证，不成为允许未来动作发生的循环前提。真实终局也可结算当时的L/R。

认知完成水位是**必要工作已完成的连续前缀**。若旧事件T后按原合同允许独立继续，新事件的完成不能覆盖旧事件的未完洞；原所有者保留每个未完事件的票据、阶段和工作根。没有新回执时恢复这些根，不重发已确认命令，不再次增加后验、支持、程序步或普通动作数。

独立检查器沿`scripts/v14_public_validation.py`及原`tests/bench/v14_*`添加事实重建和状态断言。生产写了“L”不能证明L；检查器须从原来源、语义变化、消费者、实际依赖以及下一派发票据核验。

```text
while a necessary item has executable current-evidence work:
    continue the original owner and request
    publish only if actual dependencies still hold
    re-evaluate affected qualifications and current consumers
    commit progress and continuation together
    on running backend: retain O and resume, without re-dispatch
    on real deadline: commit T and exact remaining roots
    on implementation failure:
        commit F, unfinished responsibilities and invalid scopes
        stop this event's normal completion path; never fall through to L/R
when no current necessary computation remains
     and no necessary implementation responsibility has failed:
    check actual new knowledge / original adopted use
    commit L, R, or honest F with its evidence
before next dispatch:
    verify committed cognitive state and all actual read dependencies
    if relevant versions changed, recompute the affected proposal and freeze again
```

**M1签收仍是原门：P01–P24、I01–I07、I15、I11.constraint_protocol。** 旧P24真实采用→反例→下一确认命令改变等欠项不能转给M2。代码提交不代替这些原生正式过程证据。

## 5. M2：让多层信息与代数结构真正产生更强的世界模型和控制

M2在同一M1链上扩展，下面三个提交单元可以按实际依赖交错，但不能独立建三套状态或各自派发动作。

### M2-A：同源跨层计算、双向信息损失与动态状态精化

先完成共同查询合同，再增加高级数值。每个查询明确：当前x、输出Y、映射Z、角色/相位、原模型及权重、真实合法域、比较分布μ、不确定性目标和实际消费者。

1. 将抽象观察编成具体域的逆像，证明子事件蕴含父事件；父子质量来自同一个冻结混合模型。交叉抽象先做共同细化；独立高层模型与细模型推出的高层分布比较。
2. 计算输出侧丢失的模型区分信息；结构M和完整(M,Φ)分开。参数项条件于相同M/Z/x，不能用结构信息代签全部损失。
3. 在固定μ、相同动作细化及模型上计算输入状态充分性损失。精化前后域不能偷换；新词汇读不回的旧范围保留不可比。低权重真实必要反例仍直接撤回控制。
4. 从真实类内区别、残差、角色关系和历史产生候选事前谓词，再调用原`factor_query/refine_partition/verify_control_map`检查必要查询、动作细化及后继保持。
5. 将新谓词/状态交给原条件、概率、程序与规划读取；用同源真实区别问题进一步验证。公开历史消费者下午已接入，重点是当前资格和新增定义进入全部必要路径。

```text
freeze comparison domain, model, uncertainty target, input distribution and maps
prove actual query alignment and nesting / common refinement
compute qualified event masses and declared information losses
find concrete same-class distinctions that matter to a needed query or experiment
construct executable before-state predicates from existing relations/history
verify the refined map against existing required actions and successors
submit a reachable distinction to the original arbiter
activate only the semantics and qualifications actually established
```

惊奇不是唯一物理原因定位。细模型不完整、粗模型错误、抽象丢信息可以竞争；同图异响应也不能直接断言隐状态已识别。Predictive State Representations（预测状态表示，PSR）继续使用真实前瞻协议、已选动作与移位块；未执行和缺失保持未知。P30/P31必须证明新状态被控制消费者使用，不能以谱秩或矩阵可分解代签。

### M2-B：实际残差因子→内涵→反统一→开放作用定义→普通消费者

按02§5.5实现同一条语义链，不再停留在“算一个rank，再调用反统一”。

**第一步，构造有真实语义的比较关系。** 行是可追溯的事前实例/角色上下文；列是同一可比域下的输出关系。列的明确负例只能来自已读且适用的合同，没执行/角色未知/未声明输出不能填false。保留正残差、预测落空、保持和未知，事件ID只作为来源。

**第二步，获得两种不同的共享结构。** Boolean Matrix Factorization（布尔矩阵分解，BMF）及Formal Concept Analysis（形式概念分析，FCA）直接复用`relational_factors`的正/负/可能外延、闭包和残差。有理切分诊断在完整有限块上返回M=CB及独立性见证；一般合法域另带合法性因子和零扩展约定。它们共享实际数据，但线性秩、矩形因子数和因果机制数不相等。物理压缩不划算的小作用/单例仍是学习材料。

**第三步，把外延变成可执行内涵。** 因子列还原共同输出项，因子行用真实事前属性、成员、关系路径和历史解释；条件仍共现时保留竞争。现有词汇不足则在原类型语法增加一般关系/集合/路径算子，并重读旧源；不能用事件号、样本索引或事后答案当守卫。

**第四步，Anti-Unification（反统一）保存共享变量与全部来源替换。** 多于两个实例的推广也逐一回代；类型、角色、阶段和重复变量相关性不丢。一个自由输出万能变量没有区分力。关系模型可以保留多后继/充分合同，只有总/保证合同实际成立才给对应资格。

**第五步，接普通预测和控制。** 扩展`activate_constructed_schemas!`及`observed_producer!`使新的非数值关系作用可从前态求约束输出，再进入原冻结查询、区别实验、GoalRegression、ProgramSemantics及反馈。不只给Library增加条目，也不通过新增family绕开一般关系解释。

```text
for each comparable collection of real source patterns:
    build typed positive / negative / unknown relations
    derive witnessed Boolean concepts and retain singleton/residual facts
    derive rational cut witnesses only in their declared legal domain
    for each useful shared relation:
        synthesize executable before-state conditions
        anti-unify typed effects with shared bindings
        replay every declared source; check known counterexamples
        evaluate output constraints without reading source after-values
        register a candidate through the existing library/type system
        exercise ordinary prediction and experiment consumers
    preserve unresolved alternatives and source provenance
on future real evidence:
    validate or refute the original frozen claim
    update local control qualification and real dependent uses
```

源回代证明表达忠实；以后冻结预测证明泛化；实际采用和必要输出证明控制。三者分别保存，不能相互代签。新内核算子必须由原compute能力声明、明确输入/输出/资格和真消费者；不根据论文摘要承诺任意域都能精确快速算秩、熵或KL。

### M2-C：熟悉对象继续实验、程序组合、反例修订与源外实际控制

这一提交将M2-A/B结果接到真实持续过程，保留下午已修过的公开历史、程序恢复、端口资格和后继动作域。

对每个对象/角色，访问记录只说明曾访问；新定义、新条件、新历史或新残差形成新的科学问题。原`RelationTasks.task_arbitration`统一接收区别、必要准备、重复确认、目标与程序候选，同一个公开命令可服务多个问题，但每个问题按其冻结范围独立结算。

程序语料只能来自实际连续且接口有证的轨迹；跨不连续来源可以学习共同作用，不能拼成虚构执行。Sequential Composition（顺序组合）、Choice（条件分支）、Repeat（重复）均由真实轨迹和类型接口产生，不能手写通关模板。组合中共享角色与多后继共同连接；未知、失败分支、合法后继动作域和资源/历史前提不能删除。

当采用的必要输出遭反驳，沿真实读依赖撤回作用/程序/目标接口，保留独立端口，构造新条件或替代定义，冻结下一次真实实验/控制。源外对象和关卡先重绑定、再验适用域；旧证据用于召回与解释，不能自动提供新域控制资格。

该提交必须取得实际链：

> 首次模式保留 → 后来新词汇/实例重解释 → 有类型新作用 → 事前区别预测 → 真实反馈 → 普通producer/程序实际采用 → 源外反例 → 局部修订 → 再次真实控制。

各子链在其真实发生范围签收；没有自然出现的机制或失败位置继续标未覆盖，不能拼接日志、改检查点或手造环境。上述各原验收责任均有自己的证据，不用这一总链代替全部原断言。

## 6. 认知压力怎样准确交给负责的模块

“准确”指能指出哪个真实查询/依赖/抽象关系需要处理，不意味着仅凭一个分数确定唯一物理原因。

| 真实发现 | 优先执行的计算及修订 | 实际消费者/结束依据 |
|---|---|---|
| 必要输出与原总合同冲突 | 同域支持/蕴含反例；沿真实读集撤回该资格 | 原作用、程序、目标及下一实际用途重验；独立端口保留 |
| 作用之外出现新的已读变化 | 最小模式、关系残差、角色/条件/效果构造 | 新源项实际被索引/查询/构造使用，开放解释进入原实验 |
| 结构支持内数值/概率不合 | 原条件模型的参数/权重计算及合格后验 | 原未来预测和校准；不能用梯度抹平逻辑结构零 |
| 同粗类的必要查询或后继不一致 | 原类内见证、共同细化、候选事前谓词 | QueryAbstraction重验动作/后继，条件与规划读取新映射 |
| 同图但真实历史/未来测试不同 | 原PSR协议、真实核心测试和状态定义 | 共同历史查询进入条件/程序/规划；未执行测试不当反例 |
| 候选在当前证据相容、未来可区分 | 同域支持划分或合格Expected Information Gain（期望信息增益，EIG） | 原仲裁选择合法区别/准备；结果未区分则重验设计，不把“尝试过”签L |
| 独立高低层模型不同 | 对齐粗域；保留模型或映射的竞争修订 | 真实可达实验区分；不能按差异大小任意指定一层负责 |
| 仅物理表示变小、语义未变 | 等价证明、读依赖与全成本测量 | 同一查询/惊奇/控制语义保持；不增加环境知识或独立样本 |

同一事件只更新一次实际证据；多层、多个证明和多个消费者分别保存用途，但不增加贝叶斯权重或独立验证次数。不同单位的像素数、模型数、秩、nats、目标失败不任意相加；同域可比的排序仍由现有仲裁实现。不要通过固定探索比例或压低运行参数实现“压力调度”。

## 7. 独立验收必须怎样接入原62项

### 7.1 原责任全集保留

下表只是导航，编号并集覆盖P01–P46和I01–I16；I11按原两阶段责任出现，交叉引用不构成重复签收。原逐项断言见[既有62项文档](../2026-12-01-V14世界模型闭环复核与落实/06-旧问题处置与62项当前验收责任.md)，其中历史缺口状态必须按本次源码复核更新理解。

| 责任组 | 原编号 | 当前取证主体 |
|---|---|---|
| 原版事实、协议、来源与恢复 | P01–P09；I01、I02、I04、I07、I15 | Recorder/Grounding/ComputeBridge/CognitiveStore；原public、evidence和构建协议检查器 |
| 关系、索引、精确代数 | P10–P17；I03、I05、I06 | RelationQueries/AssociationIndex/RelationSemantics/FactorRankAdapter及真实Galley/Rust运算 |
| 动作—对象最小因果单元、实验与反馈 | P18–P24；I11.constraint_protocol | LocalEffects/TransitionExperiments/RelationTasks/OnlineSession；原数字、程序及public检查器 |
| 开放定义、概率、条件与状态 | P25–P33；I08、I09、I10、I16 | ConceptConstruction/ConceptTerms/CircuitLearning/QueryAbstraction；原construction/computation检查器 |
| 程序、抽象控制、重开与压缩 | P34–P42；I11、I12、I13、I14 | SequenceCorpus/ProgramSemantics/RelationPolicies/GoalRegression/Library/Compression及原过程检查器 |
| 同版成本、完整运行和最终覆盖 | P43–P46 | 原public_replay、public25_win、v14_public_validation与原版完整账本 |

M1配置实际登记P01–P24、I01–I07、I15及I11.constraint_protocol，统一归official_public_learning。M2登记P25–P46、I08–I14、I16，P43归public_replay，其余归public25_win，并保留M1前置。**I15首次完成责任仍在M1**，不能因为M2有恢复需求而整体后移。I11的M2责任是真实语料合成与回验，不能拿M1约束协议通过代替。

### 7.2 V15新增责任如何从原记录独立判断

| 必须核验的闭环 | 独立检查实际读取什么 | 不能采用的替代证据 |
|---|---|---|
| 每事件所有已读事实都进入语义 | 原始有序帧、公开结果、连续性和读取掩码；逐窗重建Δ/J/未知及源项 | 存档文件存在、effects数量、末帧相同 |
| 旧模式真的被重新学习 | 原事件及语言/绑定读集变化，解释工作身份、真实召回、源回代和新增消费者结果 | 重复event、复制来源当多样本、只新增pending |
| 本事件L/R真实成立 | 原票据、学习前后语义/资格变化、已经执行的消费者或真实采用用途与必要输出 | 大惊奇、大KL、压缩率、库条数、自报status |
| 当前必要工作没有被隐藏 | 具体责任/读依赖、完成证书、原前沿、真实后端状态、缺事实及阻塞 | 固定8轮、队列为空、已发作业、低计算预算结束 |
| 同一已确认事件内正确恢复 | 原认知根及阶段、真实中断、无新回执情况下续算、事件/后验/游标与下一派发 | 仅旧“0或1尾回执”恢复记录、人工改manifest |
| 概率没有换分布或漏权重 | 冻结工件、c/e/O、成员和参数权重、合法支持；对真实有限目标独立合计 | 可用成员重归一化、固定c重加权、0乘未定义、下溢当结构零 |
| 抽象信息与秩有真实计算域 | 相同x/μ/输出/动作/映射、目标M或(M,Φ)、合法域与完整块证书 | 同宽数组、换域后数值下降、缺失填0、张量宽度当最小秩 |
| 学到的概念确实控制 | 来源→定义→普通producer→原票据→真实动作→实际输出→反例修订 | 训练回代、离线建议、只有候选顺序或程序名称 |

独立检查器可以使用同一原始公共数据和公开语义定义，但不能直接信任生产的证明结论或完成标志。有限关系/概率工件的独立枚举仅核验**实际生产输入**；不制造人工回执、假游戏、随机棋盘、假工作器响应或编辑检查点填正式门。

### 7.3 当前未签收项目和实时分母

当前原始已确认普通动作总数N必须满足：

\[
N=L+R+T+F+O.
\]

L是有效学习，R是可靠应用，T是真实优化超时，F是其他不达标，O是已确认但尚无裁决的进行中事件。O不是通过类别；原始分母始终包含它。普通实验无新增收益可以F，软件必要功能失败也必须F并保留未完范围；两者是否有未完成责任由证书区别，不能只看字母移动认知水位。恢复T后的新裁决版本不能删除原超时事实或历史审查快照。

本轮没有新运行证据，M1/M2均未正式签收。当前需重点取得的自然链包括P24/P45采用反例后的真实控制、P31被实际选择的多步前瞻协议、P36数值参数泛化、P41真实反例后的搜索重开和恢复，以及全部V15事件内部续算/消费者。P44原25/25 qualified WIN门不修改；过程缺口与普通得分波动分别分析，不用单局涨跌证明模块有效。

## 8. 性能、恢复和提交如何同时落实

每个提交单元使用同一原版已确认前缀、同一冻结知识/查询域比较前后计算，记录真实wall-clock、CPU/内存、分配和保存/恢复成本；另测真实在线完整动作间隔及实际学习/控制过程。排序局部更快不等于端到端更快；恢复、发布和全窗分析都进入成本。语义新增导致输出变化时逐项解释新增责任，不能为了数量一致删掉新功能。

运行配置写已有配置文件；不设置环境变量迁移，不降低默认或当前正常参数，不以删历史、少候选、缩动作/输出域、固定低工作数或固定探索比例换速度。高于默认的实际运行配置及差异在原生执行时记录，本轮不擅改运行参数或开启测试。查询共享、规范语义去重、稀疏关系、实际读集缓存和局部失效是首选性能路径。

后台工件接收须检查四个位置：提交工作时冻结真实依赖；返回时重验其依赖；激活前通过原消费者校验；下一排序/冻结前再次确认实际使用的版本。新反例先撤回后，旧后台工件不能复活已撤资格；无关库追加则按现有机制重基准，不全局清空。旧票据继续对原模型评分，新工件只影响新的合法预测。

Codex每个完成的功能节点提交并push到明确的实施分支；活跃修改期间至少每20分钟保存并推送已完成、可审查的进展，标明尚未闭合部分，不能把WIP写成签收。文档和中文changelog写入当日既有日期目录。GitHub访问使用connector，不使用SSH；更新分支采用真实父提交和expected head校验，不覆盖并行提交。若远端已前进，先读新增内容并重新核对实际函数，不能照旧行号盲改。

当前文档在docs/2026-11-26-v13-integration-plan；后续生产默认接续已授权impl/2026-11-30-v14-integration并每次报告真实分支和提交。本轮未创建或推进生产分支，未将文档分支整包覆盖实现分支。原始历史回执可重新解释，旧构建认知工件不能未经明示语义核对冒充新构建状态；不加隐式兼容fallback。

## 9. 网页研究给本轮计划增加了哪些约束

本轮仅对必要的一手材料复核，不再把已有七篇综述机械复制一遍。

- [Algebraic Model Counting（代数模型计数）](https://arxiv.org/abs/1211.4475)及[作者论文](https://web.cs.ucla.edu/~guyvdb/papers/KimmigJAL16.pdf)支持在满足结构条件的电路上共享合法半环计算；不保证任意关系、概率、熵、梯度可混用同一原始数值。
- [The Gradient of Algebraic Model Counting](https://arxiv.org/html/2502.18406v1)正文核对了文字条件量、参数梯度及无除法反向计算的区别。已有参数优化可共享计算，缺失角色/谓词仍需结构构造；复杂度不能忽略编译、位长或工件成本。
- [A Compositional Atlas of Tractable Circuit Operations](https://arxiv.org/abs/2102.06137)及[NeurIPS原论文](https://proceedings.neurips.cc/paper_files/paper/2021/file/6e01383fd96a17ae51cc3e15447e7533-Paper.pdf)强调具体运算的结构条件。新增事件约束、混合、投影后重新核验资格，不能据“已有概率电路”宣称任意KL/熵便宜可算。
- [The Information Bottleneck Method（信息瓶颈方法）](https://arxiv.org/abs/physics/0004057)提供保留相关预测信息的出发点。V15双向条件互信息、冻结μ/目标与控制保持合同是本项目明确推导/设计，不声称论文已经给出了ARC3实现。
- [Anti-Unification and Generalization: A Survey（反统一与泛化综述）](https://ijcai.org/proceedings/2023/736)说明共同结构推广的系统方法；V15仍需有类型、共享变量、来源回代及实际预测消费者，语法推广本身不能给因果资格。
- [Factor Rank原始摘要](https://arxiv.org/abs/2611.10842)本轮成功读取，摘要明确是固定函数/变量树下有理ATDD规范性和切分秩。原PDF/HTML及补充材料仍未成功取得，未逐定理/证明核验。新增大ATDD秩算子在实施前仍须核对作者原文和真实库能力；本轮有限块精确消元、已实现布尔闭包与M1事件闭环不依赖未取得的复杂度定理。

新的概率顺序、相关区间、合法域秩和事件恢复规则是本轮根据源码与数学合同作出的具体实施设计。它们不是论文直接证明“V15已能通关”，也不代替原生真实过程验收。

## 10. Codex实际开始时的最短执行路径

先读取本文件第1–4节及02§4.1/§4.6/§6.2，回读实施头及未提交差异；按第1.1节保留下午十次改进。随后实施M1-A，把全窗最小语义、一次入账、原事件内续位和当前关系消费者一并接通，再实施M1-B的实际修订/再解释/概率和M1-C的正常派发/恢复/独立验收。完整M1责任先签收，M2再在同一链上推进信息精化、因子语义及源外程序控制。

每次交付必须能回答：这一改动使用哪份原始公开事实；改变了哪个真实语义结果；谁实际读取它；失败如何撤回、重开或继续；哪条原验收责任提供独立证据。没有回答清楚的部分继续列未完成，不能用“架构已统一”“增加了新指标”或“文档很完整”替代实现。

**本轮完成：** 下午提交与具体源码复核、01/02关键施工合同纠正、这份Codex提交级计划和中文changelog。**本轮未完成且未宣称完成：** V15生产实现、正式原生运行、M1/M2签收、Factor Rank全文定理核验及当前构建端到端性能测量。
