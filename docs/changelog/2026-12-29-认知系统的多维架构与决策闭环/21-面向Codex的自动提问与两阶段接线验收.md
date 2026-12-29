# 给 Codex 的接线任务，从无题启动到可撤回的真实使用

> **本计划的下一步**　[构造语言与对象能力实施计划](27-面向Codex的构造语言与对象能力实施计划.md)沿用原有两个里程碑，把自主提问推进到从失败生成属性和构造方法，增加原生商、真实复用与控制收益的验收。

台北时间 2026 年 12 月 29 日，星期二。基于实现分支 `impl/2026-12-26-v22-cap-gap-cognition` 的 [50cef03e7fe0](https://github.com/zdx3578/TddESCat/tree/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。落实时若分支前进，先按下列函数复核入口。保留[第 15 篇的两项里程碑与原交付组](15-原生范畴计算接入与两阶段实施验收.md)，选择一条新路径先做通。**本次已交付文档及原生离线研究，以下生产改动均待实施。**

交付目标是在清空先验问题目录、保留合法观察和运算能力时，真实主循环能从一份新回执产生旧目录没有的输出问题，从后续反例产生新输入维度，构造带证据的答案程序，发现读者依赖，撤销错误的资格，再把结果送回提出需要的位置。旧的 63 项仅在独立验收阶段做覆盖分析。禁止把它们作为构造类型、必经阶段或反馈枚举。

## 一、先认清已有实现，防止两套系统并行

| 具体问题 | 位置与当前逻辑 | 后果 | 直接改动 |
|---|---|---|---|
| 什么时候开始发现 | [Grounding.jl 342–356](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/Grounding.jl#L342-L356) 逐窗保存横坐标、纵坐标、旧色、新色，[Grounding.jl 379–402](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/Grounding.jl#L379-L402) 检查训练边界。[OnlineSession.jl 602–626](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L602-L626) 已形成对应的回执模式 | 再从日志另建动作事实会产生重复的身份和时间线 | 直接索引已确认的 ReceiptPattern（回执模式），按事件、窗口、编辑次序反查原件。保留空窗口、末帧净变化和曾经变化的位置 |
| 空队列之外究竟能不能提问 | [UnclaimedObservations.jl 64–157](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L64-L157) 已能从剩余、预测误写、过程及身份等提出问题。[Discovery.gi 1022–1050](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L1022-L1050) 在九项输入上识别四类并按签名留代表。另有角色和身份分支 | 空队列不代表系统完全不会提问。现有限制在合并之前没有普遍检查这个合并丢了什么 | 在 `collect_image`、`request` 去重之前保留从代表到逐发生的逆索引。按同一事件的原始窗口直接做失真检验，不要求先命中某个旧类别 |
| 一切旧字段都通过仍有结构差异 | [ReceiptDimensions.jl 5–35](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ReceiptDimensions.jl#L5-L35) 计算十个约定量，其中返回要求整体净变化为零。[RelationQueries.jl 414–435](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RelationQueries.jl#L414-L435) 先校正相位和关系列，再合并同值行并存证明 | 单一成员曾复原、共同锚点、多重发生与整帧恢复不能互推 | 原有字段作为现成观察。给参与重数问题的关系保留发生列，精确说明投影前后按行、按成员还是按不同锚点计数 |
| 从观察走到预测时丢弃了失败原因 | [UnclaimedObservations.jl 199–225](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L199-L225) 同域异答后只尝试指定接触读数的第 2 至 5 列，缺解、未见和分歧返回空。[JointRefinements.jl 165–224](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/JointRefinements.jl#L165-L224) 已区分缺输出、未读、不可分和续算 | 使用方看不到究竟需要新输入、补证据还是等待，容易从头重试 | 让调用方接收原生结果、最小冲突和作用域。完整表不可分才进入新读法发现，未见新键寻找粗化或新观测，分歧保留各自证据 |
| 已有时序推导能否复用 | [ProcessConditions.jl 4–35](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ProcessConditions.jl#L4-L35) 有七项历史读数，按结果编号逐位求解。[DelayedDistinctions.jl 277–327](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/DelayedDistinctions.jl#L277-L327) 已会回查前驱、重求受影响历史和保存续算。[QueryAbstraction.jl 337–372](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/QueryAbstraction.jl#L337-L372) 搜索共同可执行后缀 | 固定全过程读法和逐位极小支持不能保证任意新问题的联合极小性 | 把答案函数作为已核验参数传入，原前驱与边界检查复用。逐问题对全目标重求一次。实测前驱与模型未来测试分开 |
| 谁决定下一步去哪里 | [BlockedQueries.jl 28–37](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/BlockedQueries.jl#L28-L37) 依据原因字符串指定归属，未命中落到角色绑定。[BlockedQueries.jl 109–135](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/BlockedQueries.jl#L109-L135) 已有版本、尝试、唤醒与消费者 | 新类别可能被错误归入角色改变，生产者出现也不会准确唤醒 | 从缺失的结果类型、时间、证据及绑定反向推导生产者。原因文字改为对实际路线的说明，找不到生产者就记录缺口，禁止默认改道 |
| 有没有可以接管的能力目录 | [ComputeCapabilities.jl 2–29](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L2-L29) 定义语义和生产者，[ComputeCapabilities.jl 143–224](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L143-L224) 从目标逆查、求有根路线及改绑。[EffectConstruction.jl 113–153](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectConstruction.jl#L113-L153) 已从目录取投影，但主要投影事先列出 | 同类型不同绑定和需要多点同时替换的路线会漏检 | 复用目录并给每条端口保留绑定。对全部必需输入联合求极小缺项族。不同生成路线各自保留来源与代价 |
| 观察机会有没有遗漏 | [OnlineDriver.jl 1737–1751](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1737-L1751) 在特定开关下冻结动作机会，被动读者只取选中动作上首个非重复项。[OnlineSession.jl 1383–1386](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1383-L1386) 读取旧观察，[OnlineSession.jl 1612–1635](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1612-L1635) 才关闭并生成后续问题 | 同动作上的其他新问题可能无可核销的机会。后见内容也可能混入旧记录 | 在发令前冻结全部适用问题，一次签发共用回执，逐题独立结算。被动测量不多算投票，不因没有控制合同而漏记 |
| 撤证能否重证 | [KnowledgeDependencies.jl 387–428](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L387-L428) 已有必需读入、候选证明和范围观察。[Transactions.gi 183–226](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L183-L226) 从外部根求闭包。[ActionDependencies.jl 558–631](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionDependencies.jl#L558-L631) 复查旧绑定并在版本改变时唤醒，绑定校验含末端条件 | 新过程读法若直接当作末端查询，会丢相位或永远无法重绑 | 以已核过的相位和窗口范围扩展原读者合同。新增读入、替代路径、空查范围和失效都进入同一索引。无根循环不能互相证明 |
| 如何改变发明方法 | [ReadGenerationLearning.jl 76–103](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ReadGenerationLearning.jl#L76-L103) 收录非空且解出的案例。[GeneratorEdits.jl 436–470](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L436-L470) 用已解分叉找可交换修改 | 现有正例学习不能解释未能提出问题、长期失效或问得过多 | 保留成功样本语义。把未解、没有机会、错误、撤销与高维护成本分开归档，作为修订目标和反证，禁止伪装成成功 |

**重要范围。** 上表是针对本次目标的一条纵向源码核查，不能据此宣布 78 项生产能力全部通过，也不能认为原来没有遗漏提问、过程读者、时序或撤证。新增内容集中于如何自己产生待测的输出映射，以及在失败后如何接出原先未知的输入与路线。

## 二、里程碑一　先把一个未注册问题跑到下一次真实使用

### 交付顺序

1. **锁定事实和两个时刻。** 在动作前保存允许读的公开前缀、完整命令、所有候选版本、可适用与被排除原因。回执确认后才取得有序窗口。依照 `eligible_history` 检查训练边界。可以结算某条终局前承诺不代表允许跨终局继续学习。相同已确认事件重复送达时逐题只入账一次，重启后不丢待结算项。
2. **在遗忘发生前登记保真义务。** 将每次去重、投影、联合、抽象和缓存取值的来源接回原件。以源发生到摘要类的映射维护逆索引。新发生只和受影响类及该类尚未检查的范围比较。最小闭环从单位置前缀和曾变化位置开始，不能把“右、下、四格、十格”写成生产问句。
3. **生成一个真正可运行的新输出函数。** 用[第 18 篇](18-从不可分反例到维度范畴依赖与反馈路由.md)的分离算法生成表达，检查类型、重数、相位、必要共同变量、确定的答案域及完整性。旧关系语言能表达就编译为已有观察、连接和投影。[RelationQueries.jl 2954–2982](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RelationQueries.jl#L2954-L2982) 的三项连接专算有事前可见帧等约束。不能为了复用该优化把回执后问题改标为事前。先走语义正确的通用关系求值，独立增加具有完整见证的过程专算。
4. **用新问题的反例生长输入端口。** 以该问题对全部合格旧回执的读数为目标，先检验最粗摘要。针对混同的异答对沿真实前驱搜索。每增加一项在所有旧发生上回算，选择合法极小支持。完整单值表可用第 20 篇反链法交叉核验，存在多值或未读时用 [Discovery.gi 920–1017](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L920-L1017) 原生联合求解和删除证明。保留搜索游标、前缀及完整问题身份，语义改变作废旧游标。
5. **从下一次机会消费。** 已登记问题在事前按绑定取回。相同命令可服务多题，所有预测都要在读回执前固定。先做被动预测，真正有使用方后才允许影响实验候选或拒绝一项错误复用。事后对原事实核销，沿实际依赖撤证，重新派生并冻结下一版。把删端口、恢复和同一前缀下无修订的对照同时交给独立验收器。

### 事务内的具体调用次序

```mermaid
sequenceDiagram
    participant 决策 as 事前决策
    participant 原件 as 公开边界
    participant 构造 as 问题构造
    participant 原生 as 原生范畴求解
    participant 复查 as 独立复查
    决策->>构造: 已提交前缀和候选命令
    构造->>原生: 有资格的支持和当前输入
    原生-->>决策: 冻结答案或未决原因
    决策->>原件: 唯一合法签发
    原件-->>复查: 确认回执和原合同
    复查->>构造: 结算旧问题及未解释发生
    alt 旧摘要丢失必要区别
        构造->>原生: 反例和新图式
        原生-->>构造: 可执行映射或新缺口
    else 未见输入或缺证
        构造->>复查: 保留未决与唤醒条件
    end
    构造-->>决策: 下一前缀才可读的版本
    决策->>复查: 记录再用与删除对照
```

```text
真实回执确认后(已发合同, 公开回执):
    核对发生身份和时钟，先为每个已发问题计算结算或不可比原因
    生成带原始窗口引用的只读发生视图
    从已有真实读入、失效范围和相同摘要逆索引取得受影响消费者
    对每个受影响的投影:
        对同类失真的历史对生成可在回执上直接测量的表达
        没有可见差异则保持合并，有反例却没有读法则记录具体缺口
    对每个已存在或新产生的问题:
        取可比历史，回算答案，提取被当前输入混同的异答
        追溯事前读法，删列复核，构造联合像与答案箭头
        登记必需输入、可替代路径、空结果范围和反例
        验证所有引用均可从真实外部根重建
    原事实、旧合同结算及新版本的可见边界一并落账
    发布给下一前缀，允许独立复查逐项重算
```

### 原生接口交付

先用现有 `ACRebuild`、`ACFactor`、`ACJointSearch` 和 `ACGroundedConsumers`。研究脚本用 GAP 直接调用，线上以当前协议实际公开的操作为准。仅对没有等价表达的操作新增处理器。检查 [protocol.tsv](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/protocol.tsv)、[serve.g](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/bin/serve.g)、[NativeActionCategory.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/NativeActionCategory.jl) 和 [v22_protocol.py 103–129](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_protocol.py#L103-L129)。协议变更后依次执行 `python scripts/v22_protocol.py --write` 和 `python scripts/v22_protocol.py --check`。不在协议中发送任意代码、文件路径或任意包名。

| 需交给原生侧的内容 | 逐项解释 | 必须带回的见证 |
|---|---|---|
| 失败域、旧读数、待保持结果 | 失败域固定本次有资格比较的发生。后两项按同一行顺序给出。行号只作回指 | 不可分的实际行对或多行冲突核，能分解时给像与答案表 |
| 生成表达、端口绑定、相位 | 表达限定合法运算。绑定区分共享或不同成员。相位规定最早可读时刻 | 两边求值、成员和重数、关系投影、拉回共同来源，缺值须附缺证原因 |
| 输入列、答案可选集、续算位置 | 一列是一种可在事前执行的程序。可选集保留真实歧义。续算只能用于同一问题与同一前缀 | 所有求出的极小支持、各删列冲突、是否完备。未完成不能解释为无解 |
| 证明路径、必要读入、观察范围 | 路径内合取，完整路径间析取。额外的全局必需读入独立登记。观察范围负责新增证据唤醒 | 有根结论、失效传播、替代与恢复，不能给观察范围本身记证明贡献 |

### 第一项退出时应有的逐条记录

- 对照[第 19 篇](19-原生范畴计算与二十五份公开历史的发现实验.md)。在完全相同的实验语言、排序和输入下，先复现 ar25 第 3、10 步出题，第 16、25 步的反例促成上次差分问题，第 28 步真实使用。第 32、36 步保持未决。测试固定位移仅用于比对。新实现若采用更强等价读法，另交双向恢复证明，不能只替换数字。
- cd82 和 cn04 固定反例必须在删除旧题目录后自动出现。故意丢掉共同变量、误按两个边数相乘、使用绝对位置编号记忆、交换横纵坐标时，独立重建要能发现。右和下同时对称交换可能给出同一计数，故还要核各腿方向与投影，不能只比最终数。
- 对相同输入撤去生成式修订，保留同一批历史事实。针对“命中、错误、无机会、未见、候选分歧、不可比”分别给机会分母。复现相同结果后才加入新表达式，不能硬追 388 这个数。
- 还必须至少有一个真实后继消费。证明是哪个已提交的新版本使一次读者选择、实验候选、拒绝或外部决定发生变化，与下一次真实回执对齐。没有动作分歧或没有后继时分别记为未见影响或尚无机会。离线已有例子不能替生产结案。

## 三、里程碑二　让结构和反馈方法继续生长

### 从局部偏序到可以维护的长期知识

对每个实际问题按同一可比域构造原生划分范畴。新发生进入受影响的同值类时，先局部更新联合像，重新检查旧箭头。新行可反驳旧箭头，也可迫使产生新类。把旧版本限制到共同发生域上复查所有保留的结论。新版本若把旧类合并，只在旧用途均可恢复时发布。禁止一条输入消失就全库重建，也禁止只更新目录计数不触及真实读者。

存储分别维护原始发生、程序定义、可复用的纯求值、适用范围、逐发生读入与可撤回证明。不同程序只因同一前缀产生相同划分而共享数值求解，不据此合并其语义或资格。新前缀按原程序重绑。每次新增端口、关系元数、联合支持、作用、抽象、生成规则，都报告新增可回答的独立用途、反例减少量、被破坏的旧承诺以及运行维护代价。知识容量首先看能服务的用途和稳定的程序，另列占用和复算开销。

### 从反例求反馈目的地

```text
推导修复路线(失败主张, 失败版本, 原始证据):
    从失效读者按实际读取方向回到最早仍可恢复的父值
    找全体失效路径上的最小未满足集合，先尝试已有独立替代证明
    把未满足的目标绑定到具体发生、量词、单位、授权和相位
    逆查能产生同一语义值的程序，把各自的前置输入展开
    从当前有效原件出发求最小有根闭包
    对未解项分开保留可经公开观察取得的缺项与没有可用程序的缺项
    对每条可行路线计算它使哪些原始失败消失，是否改变合法选择
    硬保护优先，去除后果相同且成本严格劣于其他方案的路线
    对保留路线逐一冻结用途和预期差异，登记唤醒条件
    独立复核实际调用、修订、再次使用和失效后果
```

- 纯计算先在同一公开前缀上对照。必要性由删后重求证明，不能由时间先后证明。
- 缺证先检索已有合法发生。仍无法获得且不同解释在可执行动作上会分叉时，才生成主动实验提案。动作最终按原有控制权边界签发。两个候选发出的命令一旦不同，只能给实际命令结算世界结果。
- 未见输入优先检查可恢复的粗化和合法重绑。原键已有异答才追加分离列。若原始观察相同而证据不支持确定性，保留多种解释和概率，不给随机差异分配唯一机制。
- 对多条不可比路线，保持选择依据的可重算分解。记受保护用途、仍相容的解释组、预期可见区别、实际读取与实测成本。无校准概率时不输出伪精确置信度。若执行结果未改变下游问题，按无可观察影响登记。

### 自省与方法发明的两个首例

**第一例是计算本身。** 全池输入产生大量相同有限表。先使程序根据真实调用识别“同一行标签和答案是否反复请求相同证明”。对完整单值数据，由生成器从不可分行对导出极小约束和命中集，把纯有限表证明共享。见[第 20 篇第八、九节](20-从空问题到原生复核的完整复算程序.md)。逐次对照每个支持与删列证据，用全量重算作验收参照。多值、缺读、部分求解、不同单位和不同证据版本均要有拒绝共享的反例。物化维护和撤回开销计入总成本。本轮没有证明生产提速。第 1,507 张全池表在原联合搜索首段检查 4,096 项后仍返回续算，反链法在同一张完整单值表给出九条极小支持。应直接记录证据类型、当前候选数、处理与剩余游标、不同约束数、重复证明数，作为计算自省发现新问题的首个真实案例。

**第二例是问题价值。** 同一游戏、同一动作可能产生大量相似问题。先按独立使用方和原始发生分组，再交给调度器。按题、按动作、按游戏等权的结论若相反，形成“选择器在奖励重复拆题吗”的待检验问题。构造保留同一证据的去重与不去重对照，用新运行检验改变排序是否让更多独立决策得到帮助。不要删除不同来源的证明，也不要因为某答案常为零就漏掉一次真正的保护失败。

为两类案例保留父版本、触发反例、换过的运算、预期影响、真正调用的后继、被推翻的情况。对多个失败求共同的类型化结构，把常量变化替成变量，重复使用的同一成员必须共享一个变量。候选生成器必须在未参与归纳的另一批失败上提出有效程序并通过旧用途复查。没有可比后继只保留待验。子程序不得自行改变验收口径或发布权限。

## 四、把真实动作放在出口

对每个可执行命令，列出可能受作用的成员、前置条件、可见过程、净变化、竞争解释、保护目标和后续可选命令。对象成立要求多个成员的共同运动、共同变化或共同转换有对应见证，观测不足时允许保留具体差分。最小因果单元还要证明在可比条件下替换命令会产生可辨别的效应，删除某个成员或条件会破坏原主张，并在另一次合法机会复核。几何配对和预测命中不单独满足上述要求。

| 边界 | 逐项验收 |
|---|---|
| ACTION1 至 ACTION5 | 逐动作列可用、实际发出、可比、读者有答、正确、失败、撤证、再次使用、对象级支持与干预次数。不能以总量替代某个动作 |
| ACTION6 | 从公开坐标按 `grid_to_screen` 的实际转换及完整横纵坐标重绑，验证作用位置与对象。不同位置不能按动作编号合并。历史只有两个评分机会，必须另寻公开实发证据 |
| ACTION7 | 独立记录合法调用及边界效果，不混进连续作用学习，不补造缺失后继 |
| 目标与控制 | 从公开进度、可保持条件、后续合法动作和历史失败生成目标候选。分别验证对象解释、命令归因、跨前缀稳定性及控制影响。目标被建议、采用、执行、得到真实效果是四件事 |
| 报告与置信 | 同一游戏按连续段与动作分层，报告命中、未决、错误、替代、撤回及无可比机会。校准用事前概率及独立结果，重复帧和同动作多题按组处理。未覆盖动作不能报告高稳定性 |

## 五、具体回归顺序和否决条件

| 检验入口 | 本轮应补的测试 | 会拒绝上线的现象 |
|---|---|---|
| [v22_unclaimed.jl 5–26](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_unclaimed.jl#L5-L26) 与 [v22_protocol.py 103–129](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_protocol.py#L103-L129) | 清空旧问句与路由仍能出现新输出，旧端与新端同时漏读的情况由独立全表对照揭露 | 只证明两个实现复述同一预设列表 |
| [v19_delayed_distinctions.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v19_delayed_distinctions.jl)、[v21_process_conditions.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_process_conditions.jl) | 同一前缀更换后面的公开回执，较早冻结值应逐字一致。切断前驱、重置、换坐标后不得借用其他段 | 未来答案影响此前选题，或用段号、步号、档案名拟合答案 |
| [v21_capability_selection.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_capability_selection.jl)、[v21_dependency_reproof.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_dependency_reproof.jl) | 同一生产者不同绑定，两条替代路径，两个必须同时替换的生产者，撤一、撤全、恢复、无根环、负证据新增 | 必须联合被误作可替代，任意断一条全失效，或环自证 |
| [test_v22_constructions.py](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_constructions.py)、[v22_quotient_paths.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/bench/v22_quotient_paths.jl) | 构造按行对齐的像与余提升，检验恒等、合成、共同锚点、切换读者后的新反例 | 只比行数、目标答案在事前可见、重名端口被合并 |
| [test_v22_feedback_effects.py 159–201](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_feedback_effects.py#L159-L201) | 把“提出→生产→读入→首次影响→真实后果→撤销或再用”逐步绑定。追查不同任务在同一动作上的交叉影响 | 只看请求入队、处理器调用、分支名称或第一处根记录就判闭环 |
| [v21_generator_edits.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/bench/v21_generator_edits.jl)、[v21_generator_lineage.jl](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_generator_lineage.jl) | 保持训练与复核独立，遗漏、失败、无机会和已解分开。测试新程序失效后父代和其他有效来源仍可重证 | 用生成样本自授资格，以多问几题当成能力增长 |

### 运行与交接

1. 使用 [v22_public25.toml](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml) 和 [v22_acceptance.py 322–376](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_acceptance.py#L322-L376) 的现有配置与阶段入口。先完成协议一致性、原件回放、派生和构造，再做细化、方法、干预和迁移检查。按真实入口参数绑定已经封存的输入。没有独立输入的阶段明确标未验。不要为新路径增加环境变量、平行事实库或兼容分支。
2. 保留此次 25 份历史用于回归。新增官方公开实发独立于选题与调试。先按原计划 25 款各 50 步，再用相同配置各 300 步。每五步及尾窗记录新生问题、失败对、无需再问的原因、待补条件、最早失真、撤回、再次使用和下一次可能重复的计算。没有实际机会不等于失败率为零。
3. 公开实发按相同合法条件与控制版本对照。先看同一前缀哪处决策改变，再分别跟踪实际分叉轨迹。禁止把未执行命令当作真实反事实。按原配置保留完整动作过程、公开进度与可核实的计算开销。比较方法前固定评价口径，报告差异最大的游戏、退化、无机会及证据集中度。
4. 本地 Codex 将实现提交到相应实现分支。一个可复验节点完成即提交并推送，持续开发按约二十分钟保存进度。提交说明给出分支、改动位置、复现实验、未闭环项和下一步。中文变更说明放实际开发日期的独立目录。本轮仅向固定文档分支交付本计划。

**最终退出条件**为给出至少一份从原始回执到未登记问题、输入读法、局部范畴、实际消费、反例撤销、替代证明与后续使用的完整可重放链，一份反例证明某次增问不值得保留，一份源自计算或提问器自身失败的方法修订，在独立机会重新核验。预测闭环、控制闭环、跨域迁移和方法发明各自单列。任一项没有证据则保留待验。
