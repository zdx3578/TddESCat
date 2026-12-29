# 原生范畴构造怎样进入已有主循环，两个里程碑怎样验收

台北时间 2026 年 12 月 29 日，星期二。只读核对 [impl/2026-12-26-v22-cap-gap-cognition 的 50cef03e](https://github.com/zdx3578/TddESCat/commit/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。沿用 [v22_workplan.json 6–19](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_workplan.json#L6-L19) 和[两项实施要求](https://github.com/zdx3578/TddESCat/blob/89129d90397f8d35fd7c5af235a65708eeb10860/docs/changelog/2026-12-28-V22逐步监控与实现主线整合/26-由反例扩展结构与运算的两项实施验收.md)。本文是源码定位、原生验收草案与接入顺序。程序、依赖清单、配置和旧文档均保持原样。

**验证边界。** [第 05 篇](05-公开复算的完整程序与对照检查.md)与[第 07 篇](07-动作前预测与失败后按需细化的逐次对照.md)的 Python 复算已执行。当前研究机未找到 Groups, Algorithms, Programming（群、算法与编程，GAP）和 Julia 的可执行文件。下面的 Categories, Algorithms, Programming（范畴、算法与编程，CAP）代码仅按上游及项目源码核对，原生运行尚未验证。没有启动虚拟设备。

## 一、让项目生成目标，让原生推导图求解已经表达出来的操作

项目配置 [v22_public25.toml 13–17](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml#L13-L17) 指定 GAP 4.16.1、CAP 2026.12-24、FinSetsForCAP 2026.12-05。此次只读检查的上游快照为 [CAP_project 30da10a5](https://github.com/homalg-project/CAP_project/tree/30da10a5c8fdb8e7e2c11ddc9f68544de9ea4d18) 与 [CategoricalTowers c1d912a1](https://github.com/homalg-project/CategoricalTowers/tree/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8)。上游可见的入口须在项目锁定版本另验。[v22_cap_extensions.json 1–62](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_cap_extensions.json#L1-L62) 列出的扩展中没有直接锁定 FunctorCategories、SliceCategories 及它们的全部依赖，不能从手册推断已接入。

| 运算落点 | 具体入口 | 返回什么才有用 |
|---|---|---|
| 取得真实差异并对齐相位 | `EmbeddingOfEqualizer`、`FiberProduct`、投影与泛态射 | 相等格和差异格的可重建分解，共同相位两条原始见证及全相位覆盖 |
| 是否能从旧记录读出新答案 | `CoastrictionToImage`、`IsColiftable`、`Colift`、`PreCompose` | 一个经逐行回代的诱导读者，或同旧类异答的两份证据。域外仍未知 |
| 同答能否延续到未来 | `ACFiniteAction`、`ACGenerateFold` | 已知、缺测、冲突和后继一致性。后者要求总转移，不能拿它填未读值 |
| 局部结构的同一成员与合法增删 | `ACRolePushout`、上游 `PushoutComplement` 与 `DPO` | 保留接口、冲突端口、未改上下文及各条入射。匹配生成归项目 |
| 扩展签名与范畴 | `PathCategory`、`PreSheaves`、`YonedaEmbedding`、`SliceCategory`、`CategoryOfInternalCategories` | 对象和态射上的实际作用、限制关系、旧读者投影、可接对及结合性。每个实例分别核可用操作 |
| 登记可复用数学推导 | `CanCompute`、`AddDerivation`、`Saturate` | 先查当前实例能否求解。新推导须有类型、输入操作、可证前提、构造方法及运行见证。饱和不能替代认知提问 |

[原生推导手册](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html)和 [Derivations.gi 251–320](https://github.com/homalg-project/CAP_project/blob/30da10a5c8fdb8e7e2c11ddc9f68544de9ea4d18/CAP/gap/Derivations.gi#L251-L320)、[Derivations.gi 384–430](https://github.com/homalg-project/CAP_project/blob/30da10a5c8fdb8e7e2c11ddc9f68544de9ea4d18/CAP/gap/Derivations.gi#L384-L430)、[Derivations.gi 506–548](https://github.com/homalg-project/CAP_project/blob/30da10a5c8fdb8e7e2c11ddc9f68544de9ea4d18/CAP/gap/Derivations.gi#L506-L548) 给出登记、权重与传播入口。原生权重用于既定操作的算法选择。认知用途的价值另由实际读者、可排除的解释、真实后验和实测成本判定。若一个数学操作尚未获得原生实现，明确保留这个缺口，不把离线 Python 当成运行时的替代路径。

## 二、具体问题、源码位置、后果和改法

### 从原件到可重新提问的障碍

| 具体问题与位置 | 当前实现逻辑 | 对本方案的后果 | 接入办法 |
|---|---|---|---|
| 过程与端点能否分别验证。[ActionFrameDiff.jl 31–82](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionFrameDiff.jl#L31-L82) | 构造过程窗口，区分参照不可比，另算净差，重放时逐相位访问 | 具备恢复时间关系的原件。只取末值的读者仍会漏恢复过程 | 在重放访问点按原始帧身份派生偏离记录。独立按公开原帧重算，逐帧对齐。净差和过程保留各自读者 |
| 同值行被合并后在哪里找第二个格点。[EffectConstruction.jl 219–265](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectConstruction.jl#L219-L265) | 按读列值去重，保留首个位置及各个答案对应的来源行集合。下游的 `positive` 另判断目标是否为唯一答案 | 原始多答仍在。仅靠首位置加行集合，不能恢复同一行中每次位置发生，布尔化又会隐藏错误答案之间的区别 | 在合并点保存可逆位置索引，或保存原件引用与可确定重放的列定义。只对冲突行恢复全部位置，再按用途生成共同关系 |
| 缺读与拒绝原因被压平。[UnclaimedObservations.jl 199–262](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L199-L262) | 原色不符、角色未就绪、联合细化不完整、当前找不到先例、多预测不一致均可返回 `nothing`。冲突时列取自 `2:5`。该候选出口只提交 `repeat` | 本出口无法按原因驱动不同子问题。此处不能据以判断其他被动读取路径都未使用 | 保留不匹配、缺测、固定冲突、待新读法、可辨别竞争解释的具体原件及原因。将可用列改由当前用途与允许签名产生。被动可读与需动作的请求分流 |
| 动作后答案倒流到动作前。[TypedRelationConstruction.jl 55–88](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L55-L88) | 关系表头筛出 `before` 与 `timeless`，观察侧原子要求 `before` | 过滤当前回执是正确边界。把当前过程直接当动作前特征会引入泄漏 | 保持原筛选。结算后由已确认事件生成“上一回执”的独立读法，写明观察截止、重置与撤证条件。下一次冻结才可见 |
| 对象按读数分开却缺少统一行动见证。[EffectMotion.jl 16–52](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectMotion.jl#L16-L52)、[EffectMotion.jl 82–112](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectMotion.jl#L82-L112) | 现有读数可分离部分组件，仍有同值歧义时产生未分开的状态 | 一个能区分组件的属性尚未证明共同移动、变化或转换 | 在同一候选绑定上核全部成员、方向、外部作用和遮挡。若多个划分对当前用途完全同效，保留一份变化及多个解释，不强选身份 |

### 从障碍到算子、行动和再使用

| 具体问题与位置 | 当前实现逻辑 | 对本方案的后果 | 接入办法 |
|---|---|---|---|
| 固定冲突与旧表示不足。[RecursiveDiscovery.jl 151–216](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RecursiveDiscovery.jl#L151-L216) | 对相同公开键施加固定约束，对其余同摘要项允许可读区别拆开，求公共赋值、冲突核与区别选择 | 已能区分 `incomplete`、`insufficient_reads`、`fixed_conflict`、`work_limit` 等。若上游过早把粗摘要当完整公开键，能修的也会成为固定冲突 | 保持公开键与可修订摘要分离。传入反例生成的合法前置读法并重解原任务。计算中断保持未决。固定冲突只在声明语言内成立 |
| 从新问题生成新读法。[Programs.gi 152–181](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L152-L181)、[Discovery.gi 920–1017](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L920-L1017) | 枚举允许读图，以划分复用因子判定，另有联合冲突核及搜索 | 现有原语没有共同时间或端口时，选择再准也选不到它 | 在反例触发处先从来源产生共用基底、拉回和有序读取的候选项，并给出可检查的端口类型。再由原生求联合解，保留全部同优解释 |
| 由不全前缀产生转移。[FiniteActions.gi 395–478](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L395-L478)、[MethodGeneration.gi 874–938](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L874-L938) | `ACFactor` 使用平凡后继。`ACFiniteAction` 在有效像上回代，另列冲突及缺失。`ACGenerateFold` 校验给定总表后反复细化 | 当前同答、已知域的函数性与全部后继的充分性分属三种声明。给定表的压缩不能替代从部分前缀找表 | 将按前缀赋状态和转移的搜索放在总表细化之前。每个候选返回已见边、未见边、冲突见证和区分后缀。总表齐全后再调用原生细化。时序问题不得送入交换幂等的集合折叠 |
| 可辨别但未必可执行。[ExperimentDesign.jl 80–145](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ExperimentDesign.jl#L80-L145)、[GoalPreimages.jl 339–409](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalPreimages.jl#L339-L409) | 比对同一行动前缀的模型全集。没有预测的模型随分支保留。非必读项影响保证值。目标前像当前标明端点范围 | 读数机找到 1101 只代表候选间分歧，不意味着某个命令能产生它。端点成功也不证明全程安全 | 从当前公开命令关系反求可产生区分结果的候选。对不可辨入口统一选择。逐相位核保持。无证据时转成被动等候，保留未决 |
| 结果什么时候有机会改变选择。[OnlineDriver.jl 1036–1046](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1036-L1046)、[OnlineDriver.jl 1095–1104](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1095-L1104)、[OnlineDriver.jl 1135–1190](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1135-L1190) | 观察、构造、效果等候选按各自条件进入现有决策请求，随后统一仲裁 | 只写结算日志不能证明新问题真正进入本次竞争 | 只允许已冻结前缀的构造进入已有候选。固定原始顺序和其余候选，做有无新读者的同前缀比较。区分进入、改变排序、改变所选命令及真正执行 |
| 所选命令、事前承诺与付款。[OnlineDriver.jl 1738–1748](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1738-L1748)、[OnlineDriver.jl 2224–2256](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2224-L2256)、[QuestionContracts.jl 805–872](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/QuestionContracts.jl#L805-L872)、[GoalSettlements.jl 127–167](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalSettlements.jl#L127-L167) | 选后冻结问题，记录效果任务与票据。结算核对确认回执，目标付款检查原请求、所选报价与反馈 | 在 `record_effect_task!` 生成记录，单凭该记录无法证明影响此前仲裁。候选命中也不能重复归功 | 同一事务串起请求、实际服务、签发、回执、失效与下次消费。旁观候选只能积累预测证据。主目标、保护、进度分开清账 |
| 如何让验证方法生长。[GeneratorEdits.jl 439–470](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L439-L470)、[GeneratorEdits.jl 525–557](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L525-L557)、[GeneratorPublication.jl 136–201](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorPublication.jl#L136-L201) | 从已解例收集选择，若同修复观察出现相反答案会触发一致性错误。另有反例抽象和旧材料复核撤回 | 无法仅靠复用成功样本学习“该补查什么”。直接吞掉一致性异常会损坏验证 | 在压缩成是否有证明之前保留原始分支。合法的新观察不足回到发现流程，违反已证内部不变量的错误仍显式失败。生成后先在未参与构造的任务验证，撤证时沿版本依赖局部重算 |

## 三、直接核验此次最有区分力的反例

完整采集与推断见[复算程序](05-公开复算的完整程序与对照检查.md)。下面只做独立的结构核验。它以七种基本布尔关系的语义为输入，从空历史出发自行求所有可达状态，没有写死转移表。它不能代替从部分前缀学习未知关系的验收。

`sensors` 按四种读数列出七个逐帧谓词。前两个取单格，其余五个按共同偏离、只第一格、只第二格、恰一格、至少一格排列。每个谓词的三个布尔值依次是当前、曾结束、曾再次开始。第八项单记曾同时偏离。`old` 取两个单格和共同位。`supplementary` 只取其余关系的后两问。`dense` 生成局部连续编号，`encode` 把编号构造成有限集映射。`commute` 对四个生成输入分别求更新能否下降。`allMap` 代表完整答案，独立核下降。`sample` 每个联合状态只取一行。`ACFiniteAction` 的结果前四项依次为整体状态、稳定行数、冲突行数、缺失行数，状态数值 2 在这里表示部分稳定。这里将联合记录本身作为第三列以检查记录联合单值性，真正的四种后继已经另行逐个核对。

```gap
if LoadPackage("ActionCognition", false) <> true then
    Error("ActionCognition missing");
fi;

CheckRetainedReaders := function()
    local sensors, advance, initial, histories, cursor, letter, next,
          readings, old, supplementary, dense, encode, compress, domain,
          allIds, allMap, moves, commute, oldIds, oldMap, restored, report,
          size, subsets, keep, winners, result, joint, sample, counter,
          repeatIds, repeated, small, indices, folded, missing, logged;

    # Four letters in order: neither, second only, first only, both.
    # The first two sensors are the two single roles.
    sensors := [
        [false,false,true,true], [false,true,false,true],
        [false,false,false,true], [false,false,true,false],
        [false,true,false,false], [false,true,true,false],
        [false,true,true,true]
    ];
    advance := function(history, symbol)
        local updated, slot, prior, present;
        updated := [];
        for slot in [1..Length(sensors)] do
            prior := history[slot];
            present := sensors[slot][symbol];
            Add(updated, [present, prior[2] or (prior[1] and not present),
                          prior[3] or (prior[2] and present)]);
        od;
        Add(updated, history[8] or symbol = 4);
        return updated;
    end;
    initial := List(sensors, sensor -> [false,false,false]);
    Add(initial,false);
    histories := [initial];
    cursor := 1;
    while cursor <= Length(histories) do
        for letter in [1..4] do
            next := advance(histories[cursor],letter);
            if not next in histories then Add(histories,next); fi;
        od;
        cursor := cursor + 1;
    od;
    if Length(histories) <> 277 then Error("history closure"); fi;
    indices := [1..Length(histories)];
    moves := List([1..4], symbol ->
        List(histories, point -> Position(histories,advance(point,symbol))));
    old := List(histories, point -> [point[1],point[2],point[8]]);
    supplementary := List(histories, point ->
        Concatenation(List([3..7], slot -> point[slot]{[2,3]})));
    readings := function(positions)
        return List(indices, row -> [old[row],supplementary[row]{positions}]);
    end;
    dense := function(column)
        local distinct;
        distinct := Set(column);
        return List(column, item -> PositionSorted(distinct,item));
    end;
    domain := FinSet1(Length(histories));
    encode := ids -> MapOfFinSets(domain,ids,FinSet1(Maximum(ids)));
    allIds := dense(readings([1..10]));
    allMap := encode(allIds);
    if Maximum(allIds) <> 277 then Error("missing full distinction"); fi;
    compress := positions -> encode(dense(readings(positions)));
    commute := function(projection)
        local column, step, target, induced;
        for column in moves do
            step := MapOfFinSets(domain,column,domain);
            target := PreCompose(step,projection);
            if not IsColiftable(projection,target) then return false; fi;
            induced := Colift(projection,target);
            if PreCompose(projection,induced) <> target then Error("square"); fi;
        od;
        return true;
    end;

    oldIds := dense(old);
    oldMap := encode(oldIds);
    joint := dense(readings([2]));
    repeatIds := dense(List(supplementary, item -> item[2]));
    repeated := encode(repeatIds);
    if Maximum(oldIds) <> 37 or Maximum(joint) <> 49 then Error("role counts"); fi;
    if not commute(oldMap) or not commute(encode(joint)) then Error("updates"); fi;
    if IsColiftable(oldMap,repeated) then Error("forgotten answer"); fi;
    if not IsColiftable(encode(joint),repeated) then Error("lost joint answer"); fi;
    restored := Colift(encode(joint),repeated);
    if PreCompose(encode(joint),restored) <> repeated then Error("decode"); fi;

    # One row per joint state, so that counts describe states, not visits.
    sample := List([1..Maximum(joint)], item -> Position(joint,item));
    logged := List(sample, item -> 1);
    report := ACFiniteAction(oldIds{sample},repeatIds{sample},joint{sample},logged);
    if report{[1..4]} <> [2,25,24,0] then Error("obstruction classes"); fi;
    logged[1] := 0;
    missing := ACFiniteAction(joint{sample},repeatIds{sample},joint{sample},logged);
    if missing{[1..4]} <> [2,48,0,1] then Error("unknown row"); fi;
    folded := ACGenerateFold(repeatIds,moves,1);
    if Length(folded.representatives) <> 4 then Error("minimal repeated"); fi;
    if Length(ACGenerateFold(oldIds,moves,1).representatives) <> 37 then
        Error("unstable old summary");
    fi;
    if Length(ACGenerateFold(joint,moves,1).representatives) <> 49 then
        Error("unstable joint summary");
    fi;

    for keep in [[2,3,4,5,8],[2,3,5,6,8]] do
        small := compress(keep);
        if Maximum(dense(readings(keep))) <> 162 then Error("short key"); fi;
        if not commute(small) then Error("unexpected unstable key"); fi;
        if IsColiftable(small,allMap) then Error("missed cross-reader failure"); fi;
        counter := First(Combinations(indices,2), pair ->
            AsList(small)[pair[1]]=AsList(small)[pair[2]] and
            allIds[pair[1]]<>allIds[pair[2]]);
        if counter = fail then Error("absent witness"); fi;
        Print("same key, different claims ",supplementary{counter},"\n");
    od;

    winners := [];
    for size in [0..10] do
        subsets := Combinations([1..10],size);
        for keep in subsets do
            result := dense(readings(keep));
            # allMap has 277 distinct values. A smaller image cannot suffice.
            if Maximum(result) < Maximum(allIds) then continue; fi;
            small := encode(result);
            if IsColiftable(small,allMap) then
                restored := Colift(small,allMap);
                if PreCompose(small,restored) <> allMap then Error("inverse"); fi;
                Add(winners,keep);
            fi;
        od;
        if not IsEmpty(winners) then break; fi;
    od;
    if winners <> [[2,3,4,5,6,8,10]] then Error("key search"); fi;
    return winners;
end;
CheckRetainedReaders();
```

**必须观察到的拒绝。** 旧 37 类到共同再现不能诱导出读者。以 49 种联合记录各取一行为域时，应有 25 行稳定、24 行落在冲突类。再把一个已知入口的掩码置零，结果必须有一项缺失。两个五字段键都应通过四个更新方块，同时都须拒绝完整读者分解。遍历子集后最少保留七个新增字段。数字用于核对结果，不应作为实际发现算法的输入。`Combinations` 的整批枚举仅用于这个小型验收，运行时按反例逐条产生必要条件。

## 四、拟接入的原生生成过程

```text
从公开前缀生成读数程序(原始角色端口, 必须保留的答案, 旧压缩):
    在原始域恢复同一回执和同一时间的完整有序发生
    先用原生有限集映射检查旧压缩能否读出答案
    若不存在反例且后继条件满足，返回原读者及适用域
    从异答对回溯到第一次丢失的参照、端口或顺序
    枚举类型允许的逐帧谓词及旧读者与其复合
    对同编码前缀要求同答，冲突立即返回见证
    按可达状态数递增，空前缀绑定第一个状态
    逐个访问前缀，尝试复用已有状态或引入一次新状态
    共享同一入口和同一读数的转移，不得指向不同状态
    当输出冲突时撤销当前选择，保留全部最小可行表
    若有缺边，原生检查只限已见像，返回缺读问题
    若候选完整但意见不同，求最坏剩余数最小的辨别词
    若完成一份唯一可用表，以原生折叠核每项更新和目标读者
    与原消费者同步组合，求可达闭包、投影、逆向答案测试
    冻结在下一次调用中使用的版本，记录真实选择和撤证依赖
```

在同一模型中，语法可接、原生可算、经验覆盖、目标可控是四道不同的检验。`ACGroundPrograms` 的就绪传播见 [Transactions.gi 820–859](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L820-L859)。共享生成程序时可去重同一个前置依赖的求值，但必须把原始端口次序和多次使用分开保存，不能把两次读取同一输入改成一个参数。

## 五、沿用已有两个里程碑

### 里程碑一，44 项的交接面上验证从公开原件到下一次选择

1. **签发与恢复。** 先跑同一公开文件的第 2、8、9、17、18 条回执。复原净差、相位、点击参数及来源。删相位、重复替换一行、对换端口都应能定位。观察方和核验方共同漏行时，由原帧独立拒绝。
2. **作用与区别。** 从旧三问与逐帧端口自动生成问题。复现 21 个候选、10 个异答问题和 37 到 49 的局部拆分。隐藏最小状态数、目标编码和转移表。原生求出可验证的候选，并区分缺边、竞争与真实矛盾。第 50 条不能提前宣布完整规则。
3. **混合目标与重选。** 用[第 07 篇](07-动作前预测与失败后按需细化的逐次对照.md)逐例核对。第 17 次“有没有”成功，整图及末帧失败。第 18 次继续保留弱用途，禁止强用途越权。冻结有无该读者的两次决策比较，只执行原系统唯一合法发令。`ACTION1` 到 `ACTION5` 按当时菜单逐项列机会，`ACTION6` 验当前 `grid_to_screen` 和实际 `x`、`y`，`ACTION7` 独立隔离，禁止跨边界拼接。
4. **跨窗与复查。** 新读者须被随后独立问题实际使用，并列出候选变化、命令变化与未变化。若声称改善控制，要求至少能追到由该差异改变的一次真实选令、对应回执和同用途后续复核。没有这样的机会，结论停在已验证的读取或预测层。呈现原错误、修好、退化、转未知和新覆盖，不能以弃答替代改进。

### 里程碑二，34 项的交接面上验证生成方法是否能再用

1. **接管纯计算。** 对同一可比较域，共享相位拉回、有限作用和因子证明。分别撤销一份重复来源和最后一份有效来源，要求增量与全量在值、顺序、端口、独立来源及资格上完全一致。
2. **专算与选路。** 将按序更新与集合折叠的前提分开。测实际原始行数、唯一状态数、构造次数、原生调用和进程间传输、墙钟时间、活跃内存与重算次数。优先消除对同一批端口的重复展开。推导权重不能代替实测结果。
3. **迁移与准入。** 固定第一阶段生成方法。独立换成“多个角色是否由同一个成员满足”及“缓存是否可在撤证后继续使用”。只给原始端口、允许操作与消费者，隐藏正确共享接口。重跑同一发现过程，检查能否找到共同基底、可行映射与删除反例。
4. **递归发明。** 父检查器仅验自身更新，新检查器还从删前读者求能否恢复。对两个五字段方案，父方法应漏过、新方法必须拒绝。再对不同任务自动生成新的失败见证，保留正常可逆或可恢复方案。若只识别旧数字、旧命令或旧问题名称，拒绝方法升级。记录生成、冻结、实际采用、反证、撤回、再次发布的完整依赖。

**五种成绩分开验收。** 结构按声明域上的全量等式和反例验。预测按发前冻结的有效机会、正确、错误与未知验。干预按可比上下文、替代命令、延迟和负对照验。控制按实际选令、目标达成、保护与公开进度验。计算按相同语义下的真实调用和耗时验。动作、成员、绑定、上下文、后继、保护及证据来源要能共同回溯。缺少其中任一必要见证的闭合程度单列，不能把格点样本数当成独立控制置信度。
