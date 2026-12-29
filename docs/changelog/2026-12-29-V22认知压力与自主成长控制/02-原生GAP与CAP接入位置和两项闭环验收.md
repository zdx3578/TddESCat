# 原生 GAP 与 CAP 接入位置和两项闭环验收

台北时间 2026 年 12 月 29 日，星期二。给本地 Codex。[设计](00-从范畴构造到认知压力与自主成长控制.md) · [复算和程序](01-公开回执中的提问选择、关系扩展与控制反例.md) · [原两个里程碑](../2026-12-28-V22逐步监控与实现主线整合/26-由反例扩展结构与运算的两项实施验收.md)。实现分支 `impl/2026-12-26-v22-cap-gap-cognition` 核至 [50cef03e](https://github.com/zdx3578/TddESCat/commit/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。本轮提交文档。下文“改动”均待生产实施。继续使用同一条认知主循环、构造队列、依赖索引和派发边界。不要另建压力服务、平行仲裁或旧版兼容路径。

## 一、在现有主循环中定位改动

[WindowDiagnosis.jl 987–1045](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/WindowDiagnosis.jl#L987-L1045) 已处理五步、尾窗、失败与订正，并引用冻结的父代和独立来源。[同文件 1058–1139](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/WindowDiagnosis.jl#L1058-L1139) 在启用时有保持请求、生成器诊断、读者修订、修饰器、重试与废止。另有[历史和保护选择](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/WindowDiagnosis.jl#L273-L310)、[算子调节](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OperatorRegulation.jl#L58-L108)、[已有消歧和控制问题](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionAgenda.jl#L1772-L1848)。这些分支拥有实际调用条件。当前不能把整套监控概括为静态显示，也不能据此声称任意结构冲突都会进入生成与下一次控制。

要逐项记录本次配置实际启用了哪条路径。[OnlineDriver.jl 287–325](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L287-L325) 有版本、冻结、组合等条件。当前默认或某次历史批次是否开启，须用该批次冻结记录确认。不要在没有执行证据时填写生产通过。

## 二、具体问题与改动位置

| 问题及源码位置 | 当前逻辑 | 影响 | 本次具体改动 |
|---|---|---|---|
| 压力来源。[WindowDiagnosis.jl 901–976](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/WindowDiagnosis.jl#L901-L976) | 汇总残差次数和相位颜色域、控制反驳与未读、连接计算统计。该排序仅处理构造请求，新请求检查本窗是否有残差并按自身见证筛选 | 同样数量不能辨别“错的恰是目标”与“目标未受影响” | 按到期承诺反查受影响的必要读者，用其具体失败、缺读和决定差异产生请求，保留当前来源隔离 |
| 失败还没有任务。[WindowDiagnosis.jl 396–464](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/WindowDiagnosis.jl#L396-L464) | 构造队列为空时返回，几种请求都引用已在队列的基础问题 | 此处只能发现既有任务中的一部分待办 | 在事件结算处先登记问题和构造来源，五步只检查未闭项、重复、重试与跨域机会，不给空任务伪造队列位置 |
| 有原始多答却未转成分离任务。[EffectConstruction.jl 219–263](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectConstruction.jl#L219-L263) | 同输入按各个实际答案聚合来源行，只存首位置。单值守卫将歧义行阻止发出 | 布尔资格是必要保护，未传出的多答对仍需用于新构造 | 在转布尔前恢复逐行位置、命令和相位，取同输入异答见证。缺输入或无合法对齐单列，守卫不得削弱 |
| 当前请求和下一次决策。[OnlineDriver.jl 1120–1169](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1120-L1169)、[2156–2184](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2156-L2184) | 历史、保持、构造和作用提案可在仲裁前进入。窗口构造请求在仲裁后选取并登记，派发前还有撤证重选 | 后绑定记录无法解释已经完成的候选改选 | 让上一笔已确认产生的有效结论在下一次候选构造前可用，保留后绑定履约链。若资格变化则按原流程重选，不得重发 |
| 消费归因。[OnlineSession.jl 1201–1226](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1201-L1226)、[1578–1610](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1578-L1610) | 先结算观察再推进构造。反馈含本次识别总数，另有按范围和消费者的结算 | 总数不能证明该请求使某问题变得可答 | 关联产生的具体定义、拒绝见证、实际使用者和到期结果，沿现有范围结算。删掉该贡献同输入重算，分开候选、问题、命令改变 |
| 义务冲突。[Decision.gi 316–369](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Decision.gi#L316-L369) 与 [NativeAgenda.jl 351–409](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/NativeAgenda.jl#L351-L409) | 原生构造包含极小击中集，Julia 复核每项的独占见证 | 能定位一次阻塞。一份核消失后不保证所有义务可履行 | 每一可能结果重算整个遗漏矩阵，找出零遗漏候选，保留剩余或新出现的核。完整动作与共同后继另核 |
| 实验区分力。[ExperimentDesign.jl 80–161](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ExperimentDesign.jl#L80-L161) | 已按同一前缀及模型集联合预言，未知通配，按最大分支计算保证排除数。可选读数未读时保证归零 | 数量相同的两个分支可以支持完全不同的选择 | 保留具体模型成员与读者身份，在每个分支求共同决定。不能从分支大小恢复决定。越界、不可读和未枚举不能算解出 |
| 提前合并。[NativeAgenda.jl 413–465](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/NativeAgenda.jl#L413-L465)、[Decision.gi 374–414](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Decision.gi#L374-L414) | 按目标域、步数、科学域、保证与条件排除数、契约、总体和最坏残留八项分组 | 若新判断在压缩后才算，成员差异已不在这个表示内 | 在压缩前计算分支成员到决定的关系及其作用域。有相同保结构见证才共享。旧的八项可以作为预分桶，但无权决定新增语义相等 |
| 选择顺序。[ActionAgenda.jl 378–423](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionAgenda.jl#L378-L423)、[Decision.gi 654–681](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Decision.gi#L654-L681)、[788–804](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Decision.gi#L788-L804) | 已有服务票、保护复核、同域残差包含与独立组数换序、就绪和首缺读 | 问题可用于科研或实验，不等同可派发控制 | 保留所有硬条件。仅为同域、同约束、允许继续比较的候选引入决定可解性。保留证据不足时的不可比状态和原公平服务规则 |
| 自我预测。[SelfForecast.jl 71–162](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/SelfForecast.jl#L71-L162)、[OnlineDriver.jl 2230–2234](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2230-L2234) | 五类预警各自到期结算，按确认组投票，第二版明确只作提示 | 不能因为预测到错误就把它当成已证反例或动作授权 | 预测只建议下一次先核哪种依赖，实际反证才撤证。比较预警命中、误警、漏警、未答，以及哪次核验真的改变了决定 |
| 计算时间。[Compression.jl 182–194](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/Compression.jl#L182-L194)、[243–265](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/Compression.jl#L243-L265) | 同代累计调用、不同项、未完存量及单调时点。物理计量分独占、桥接与嵌套 | 直接使用累计数或单调时点会把过去成本重复算进当前窗 | 同代累计量做差，换代新建基线。未完成看存量和进出项。分列准备、维护、重证、实际交付与失效，不重复计嵌套调用 |
| 撤证与自我改进。[KnowledgeDependencies.jl 163–202](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L163-L202)、[GeneratorLineage.jl 149–189](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorLineage.jl#L149-L189) | 撤根可保留其他有效路径。所示谱系采纳限定减少行数、已结算、无未决、同谱系等条件 | 等义加速与扩大可答域的证明不同 | 沿同一依赖登记及独立来源验证，按主张分开确认。资格只有经实际核查才恢复，增加能力不伪装成减少行数 |

## 三、最小接入算法

把一次压力处理直接放在现有读者和用途上。已有读者用确认根与封存声明定位。原先没有承诺但出现未解释差分时，按发生和实际使用者生成一个研究问题，不自动记预测错误。每项新增信息都沿同一用途记录，避免在日志中另造一套真值。

```text
确认并结算(本次封存内容, 公开回执):
    按原有隔离和时序边界核验，确认根只入账一次
    逐用途比较应有域和实收域，分别得出拒绝、缺读、冲突和成立的范围
    按实际失效根重核原资格，保留仍有独立证明的其他用途
    对每个失败或未解释且有使用目的的发生:
        若同问题同版本已挂起且没有新事实，合并来源
        否则恢复漏失前原件及消费路径，登记或唤醒原构造队列的问题
        若可纯计算，产生可验证候选和首个分歧
        若需新观察，生成实验请求和可检验分支
    新结论发布到下一代，封存原有承诺和失败不动

下一次仲裁(当前公开前缀, 队列, 版本):
    先处理硬保护及失效传播，恢复现有服务与到期条件
    按相同前缀、用途、绑定、可见时点及依赖版本求联合相容解释
    若解释集为空，审计原件和语言，暂停该用途
    对每个已允许比较的方案:
        用相容分支成员和允许决定计算可解性
        只对已有来源及有效权限的方案求保证续策
        若需扩展，查共同端口的覆盖，生成新关系并重放已有证据
        核全部必要义务，记录未能验证的范围
    新的证据进入原菜单，复用原保护、期限与公平性裁决
    派发前重核绑定和权限，版本失效就重选，只有原派发器可以实发
```

**如何在原生端执行。** 规定问题的有序原件、读者和解释在同一批次内的局部编号，保留向真实证据的双向索引。用已有 `joint_search` 或共同选择求相容答案。用 `factor` 处理总定义确定函数，`finite` 处理带已知掩码的行。对于已证完整的有限认知更新，用 [ACGenerateFold](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L874-L938) 求保读出、保后继的稳定划分。状态输出应包含服务能力、必要缺口与权限，共用定义只共用计算。缺转移不能补自环。只在同一版本内过滤次序可交换且重复不改变结果时才用集合式折叠。

[协议目录](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/protocol.tsv#L1-L78) 当前有 `duties`、`comparison`、`window_order`、`window_demand` 等。`ACGenerateFold` 是包内函数，当前没有同名独立通信项。优先由 GAP 内部调用。若扩展分支证据通信，要同步更新协议、[原生处理器](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/bin/serve.g#L441-L462)和 [Julia 解析](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/NativeAgenda.jl#L442-L465)，新协议一次切换、拒绝旧载荷。在每批内先传解释、读者与命令的局部词典，再传每个可能观察的成员列表、可读标志和各解释允许的决定集合。返回共同可用决定、冲突原件、缺读、必要重算和候选对应。空集、未知、未枚举分别编码。索引编号不参与排序。

## 四、在原生包中先跑三个能失败的专项

在实现仓库根目录、锁定依赖已就绪的 GAP 进程中执行。参考 [ACFactor 的返回布局](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L459-L478)、[原生状态机已有测试](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/tst/generators.g#L161-L174)和[包内加载入口](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L588)。本环境未提供 GAP，以下片段做了源码核对，尚未运行。

```gap
SetPackagePath("ActionCognition","gap/ActionCognition/");
if LoadPackage("ActionCognition",false) <> true then Error("ActionCognition missing"); fi;
CallFuncList(function()
    local required, useful, irrelevant, summary, scores, approved, blocked,
          earlier, later, ready, reader, preserved, revoked;
    required := [1,1,2,2];
    useful := [1,1,2,2];
    irrelevant := [1,2,1,2];
    summary := [0,-1,1,2,2,1,4,2];
    scores := ACComparison([summary,summary],[0,1]);
    Assert(0,scores[1]=3 and scores[2]=scores[3] and scores[4]=scores[5]);
    approved := ACFactor(useful,required);
    blocked := ACFactor(irrelevant,required);
    Assert(0,approved{[2,3]}=[0,0]);
    Assert(0,blocked[2]>0 and blocked[3]>0);
    Assert(0,irrelevant[blocked[2]]=irrelevant[blocked[3]]);
    Assert(0,required[blocked[2]]<>required[blocked[3]]);

    earlier := ACDuties([1,1,1],[[1,2],[2,3]],1);
    later := ACDuties([1,1,1],[[1],[3]],1);
    ready := ACDuties([1,1,1],[[],[3]],1);
    Assert(0,earlier[1]=2 and earlier[8]=1 and earlier[9]=2);
    Assert(0,later[1]=2 and later[8]=2);
    Assert(0,ready=[0,1]);

    preserved := [1,2,3];
    revoked := [1,3,3];
    reader := ACGenerateFold([1,1,2],[preserved,revoked],1);
    Assert(0,Length(reader.program.read)=3);
    Assert(0,reader.projection[1]<>reader.projection[2]);
    Assert(0,not IsEmpty(reader.splits));
end,[]);
```

- 第一段的四个位置是四种解释。`required` 表示解释要求的决定，`useful` 和 `irrelevant` 分别是两个询问对解释的划分。`summary` 按现行协议依次表示无已证目标域、步数未证、相同科研域、保证排除两种、条件排除两种、同一读者契约、四个候选、最坏剩两个。现行比较给相同值，因子检验只允许其中一组。新增逻辑要能在可比候选上把区别保留到选择，不能给测试预置偏好。
- 第二段把成员、方向、相位按一基编号。第一项输出是原生状态码。联合冲突时第八项为见证大小，随后给出义务和独占行。补齐方向后继续求共同解。只有出现完整候选才通过这一层。
- 第三段的三个状态是有独立支持、只有待撤支持、已失去支持。暂时均不撤和撤销指定根是两张更新表。前两种状态当前均可用，撤证之后必须区分。增测另一种独立根和重启，要求原件重建与增量更新相同。这是数学夹具，不能把预设转移表当成生产学习结果。

## 五、沿用两个里程碑，先验接入再验成长

### 里程碑一，44 项中的逐事件发现与实际决策

1. **原件与责任。** 按[复算](01-公开回执中的提问选择、关系扩展与控制反例.md)做固定输入对照。210 条历史记录按整组与整步交叉分类应为 166、42、2。删去一项必要保护后重新求资格，若原保障由它唯一支撑就必须阻止。对未承诺整屏的预测不虚构违约。空队列出现新失败时能形成具体义务，不用构造预置问题名。
2. **原生比较。** 两个签名分支各有两种解释，只有一个能形成共同决定。加入三者两两有交、全体无交。加一行无预言、一个不可读端口和一项合法菜单变化。不能用未知减少候选，不能在已证合法首令之前插入不安全试验。用显式分支和压缩分支做同输入对照。
3. **真实影响。** 上一笔回执产生一个可回查请求，下一次有机会时参与候选构造，封存至少一个问题、作用、读者、期限与前缀，证明它改变了哪条资格、候选或排序。区分实际改令和仅改排序。参考 [InformationRoutes.jl 108–150](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InformationRoutes.jl#L108-L150) 的同输入对照。保持完整权限与相同前缀，只去掉新增贡献重算，不能对未选真实动作填回执。
4. **撤证和恢复。** 对入账前重复、签发后撤根、派发前撤根、同名改义、独立替代证据、失败后重启和再次使用逐项试验。不得二次出账。对已在途事实不得倒改。恢复必须有独立后续机会。无机会就保留未验。

### 里程碑二，34 项中的结构生成与调度方法改进

1. **从错误共识扩语言。** 给前组公开轨迹、两个严格时序比较和读者，禁止提供正确公式、目标帧、游戏编号或保留结果。复刻受限实验应能发现未覆盖组合、重放旧材料并反驳原解释。再故意删掉正确候选，唯一错误候选不得通过。完整有序域中删一帧、混两回执、改角色方向、换成不可比时点，均须触发缺读或拒绝。
2. **选择方法本身也参与比较。** 冻结请求顺序和初始知识，单题、连续共享、已知整批三种条件分开跑。对照最短词优先、一步平衡、面向全部解释、面向用途的选择。封存第一个不同选择、分支成本和结果。不能用事后两份最短材料替代事前最坏五问。对原程序互换同义名称、复制同根来源后，授权必须不变。
3. **跨用途再用。** 从共同时间迁移到共同成员、共同可见后继和共同依赖版本。使用同一构造器，输入只有带类型的关系、可比较性和用途。某用途若已有直达实现，必须与直接求值比较。原生成器重跑已能给出同一答案时，另计节省或搜索改进。候选生成器不能改写独立验收器、硬保护、统计分母或权限。
4. **方法级准入。** 旧方法、旧方法加同量新证据、新方法、去掉关键新操作四路冻结对照。按独立后续机会记录新增、退化、未决、无机会、发起到可用耗时和真正交付次数。若只减少供给行，沿已有等义加速标准。若扩展了有效域，需旧域零已证结构回归和新域实际独立使用。变化无法归因不得升格。

### 两阶段共同要求

[统一参数](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml#L25-L38) 先 25 款各 50 步，再各 300 步，原有运行配置与既有实验保持不变。严格公开接口。ACTION1 至 ACTION7 逐类给出合法机会、提案、签发、回执、角色与最小因果单元、稳定性、完整后继和保护。ACTION6 核实际横纵坐标与 `grid_to_screen`，ACTION7 继续隔离。重置、跨关及终局分域。未知观测不可用于强授权。

每个五步窗口及尾窗输出任务起因、原件、未闭责任、处理方案和依据、最坏分支、预计与实际影响、误警漏警、同代增量代价、是否改变实际选择、撤证与再次使用。每个未闭项都要给出下一次具体唤醒条件。按[持续准入](../2026-12-28-V22逐步监控与实现主线整合/19-持续监控如何进入认知底层与准确率准入.md)和[精度要求](../2026-12-28-V22逐步监控与实现主线整合/06-从对象与变化算子到控制的动态准入和误差分配.md)在签发前核资格。确定性结构在所声明范围内逐项 100%，已知反例误放、未读冒证、失效续权和重复派发均为零。精确率与覆盖率按用途、来源和真实独立机会报告，禁止以全拒或只保留易例通过。

本次复算和专项说明均不替代上述两阶段验收。生产实施按原实现分支和当日中文记录推进。
