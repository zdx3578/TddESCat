# 原生 GAP 与 CAP 的动作差分算子同前缀实验

2026 年 12 月 24 日，星期四，台北。实现起点为 [a50a4c24](https://github.com/zdx3578/TddESCat/commit/a50a4c24d91fb6d93398788126792974341c1a30)。实验分支 `experiment/2026-12-24-v21-native-cap-action-diff`。承接[第 03 篇](03-从相邻变化到实际改令与同前缀因果检验.md)。当前提交完成实现、输入固定和已有实收统计。尚未在获准的原生执行环境中实跑新内核，未将试验改动合入原实现分支。

## 真实档案指向的缺口

逐份核对原三轮 75 份回执和 25 份命令替换记录的文件大小及 Git 对象标识。以下仅聚合原采样器既有的逐步结算字段，未运行新预测器。以同一段中每个实发、可比较动作的末帧差分为单位。先判定是否段首，再区分前步净空、当前无写入、有错写、其余情况。各行互斥。没有写入也可能明确预期保持。

| 第三轮原有情形 | 连续步 | 实际非空步 | 实际变化格 | 已命中 | 漏报 | 错写 |
|---|---:|---:|---:|---:|---:|---:|
| 连续段第一笔，缺少前驱差分 | 521 | 393 | 13,870 | 0 | 13,870 | 0 |
| 上一步净空 | 1,095 | 499 | 25,367 | 0 | 25,367 | 0 |
| 有非空前驱，但没写出末帧预报 | 3,276 | 2,852 | 99,883 | 0 | 99,883 | 0 |
| 有写入且至少一格错误 | 694 | 641 | 45,261 | 23,407 | 21,854 | 25,169 |
| 有写入且没有错误 | 1,368 | 1,368 | 53,518 | 36,111 | 17,407 | 0 |
| 合计 | 6,954 | 5,753 | 237,899 | 59,518 | 178,381 | 25,169 |

前三行合计 139,120 格，占全部漏报的 77.99%。在第一轮与第二轮对应占比为 73.56% 与 80.21%。仅给旧预报增加过滤条件无法处理这些零输出。连续段中相同前帧和完整命令重复出现 503 次，其中 34 次末帧此前未见。画面相同且命令相同也只能支持可反驳的预测。不能将同一画面自动当成相同的内部状态。

[原始汇总与逐动作拆解](evidence/native-cap/existing-ledgers.json) · [聚合源码](evidence/native-cap/ledger_counts.py) · [100 份输入清单](evidence/native-cap/git-blobs.tsv)。清单三列分别是相对路径、字节数及 Git 对象标识。命令替换档案不参与训练。ACTION7 按原规则保存且隔离，ACTION6 要核对完整屏幕坐标。

### 从原有记录中找出一个必要区别的候选

以第三轮同一连续段为限，对相同前画面和完整命令按出现先后两两列举。503 次再次出现对应 3,308 对历史记录。同一条记录可能多次参加比较，不能按 3,308 次独立干预解释。34 对末画面不同，这些记录的动作菜单也完全一致。其中 33 对的两侧均有前驱，前驱命令在 22 对中不同，前驱窗口数在 9 对中不同，前驱净变化格数在 33 对中不同。余下 1 对恰好一侧处在段首。缺少前驱和前驱净变化为零必须分开保存。

以 [cd82 的原始回执](evidence/third/cd82-fb555c5d.jsonl.gz) 第 180、181 步为例。两次均实际执行 ACTION3。第 180 步之前的原始动作有 15 个窗口，净变 1 格，本步不变。第 181 步收到的前画面相同，前驱的净变化为零，本步却变了 1 格。后一条不能在发令前借用自身后画面。这只能说明保留历史有区分价值，无法据此宣布前驱计数是充分因果条件。

[完整冲突来源与序号](evidence/native-cap/recurrence-sources.json) · [原始记录分组代码](evidence/native-cap/recurrence_sources.py)。这项归类由既有回执直接统计，不是 GAP CAP 的计算结果。用这批记录选择的条件必须在另行取得的未见公开轨迹上验收。

## 决策算法与证据责任

Action–Frame Difference（动作与画面差分）始终先保留完整实令、每帧原件和净差分。相邻对应、重复画面及局部关系分别形成假设。历史公式的成功与否不影响新原件的资格。

| 具体问题 | 当前实现造成的后果 | 本次改法 |
|---|---|---|
| [原规则选择](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/AdjacentEffects.jl#L205-L227)用整个排除集合裁决同签名宽规则 | 一处局部争议会使其他位置的答案也消失 | [AdjacentEffects.jl](../../../julia/TddESCat/src/AdjacentEffects.jl) 的 applicable 逐作用域保留规则。先比较当前地址的具体证据，在同等证据冲突处弃答 |
| [旧修订](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/AdjacentEffects.jl#L354-L385)只记编辑 | 宽规则对一个命令失配会影响其他命令 | 以投影命令对、相位、操作和守卫区分假设，按命中与反例产生读数覆盖问题。前一段和撤证前的结果不得跨边界延续 |
| [原提议](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/AdjacentEffects.jl#L260-L280)只从前一笔同行为阶段的编辑出发 | 上一步净空时遗漏新增作用，新增成员也可能没有前驱对应 | [FrameFibers.jl](../../../julia/TddESCat/src/FrameFibers.jl) 用完整命令下的公共前帧及局部读数寻找新的写入。当前无先验样本的段首仍可能无解 |
| [旧窗口核对](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/AdjacentIntake.jl#L90-L96)只遍历两边较短者 | 尾帧可能未核对 | [AdjacentIntake.jl](../../../julia/TddESCat/src/AdjacentIntake.jl) 先核对窗口数再逐窗口核对 |

### 如何找出需要恢复的条件

Groups, Algorithms, Programming（群、算法与编程，GAP）通过 Categories, Algorithms, Programming（范畴、算法与编程，CAP）的 FinSetsForCAP（有限集范畴包）构造拉回。每个有限图式的底集是本轮需要修订的不同规则，左右两端为去重后的正、负读数组合。到规则底集的两个映射只按真实规则身份编号。拉回的每一对共享该身份，并要求相反结果。两个投影逐个恢复样本，检查交换性、配对无重复及每个规则的对数等于正例数乘反例数。分块只限制中间直积大小。

[DistinctionCover.jl](../../../julia/TddESCat/src/DistinctionCover.jl) 只使用发令前可得的七项读数。第一项为本规则删除的命令字段原值。第二至第五项为前一步源编辑的列、行、原色和新色。第六项为前一步对应窗口的编辑总数。第七项为当前前画面中该源地址上下左右四邻的有序无损编码，边界与所有色值分开。相位零只表示首末净变化。不得将本次动作的后帧当作读数。

对每个结果相反的样本对，列出能分开两者的读数。按选中字段数从少到多枚举全部组合，先找到能覆盖所有非空区别集的组合。等长按七项读数对应的位值之和升序决定，最低位为第一项。返回值是选中字段的位集合、配对数量和七项全相同的冲突数量。相同读数下结果相反时保留未决，不以这些正例支持外推。这里求的是给定有限读数中的最小字段数，尚不能证明获得了唯一因果解释，也没有优化实际共享读数费用。

原生 [GAP 实现](../../../tests/bench/v21_cap_fibers.g) 计算配对和覆盖。每次新证据改变正反读数集合后才重算。独立 Julia 计算逐项核对，只有通过比对的 GAP 返回值才写回实验预测器。出错中断。独立正式包使用 Julia 计算同一有限问题，以免将实验常驻进程强加给生产部署。

### 如何处理无前驱写入

每个命令分别记录在前帧局部读数下，当前位置实际变成了什么，保持原值也计为观察。局部读数暂取三乘三有序像素，含画幅边界。跨不同实际事件重复出现且历史输出一致，才可对没有具体答案、没有冲突的地址增加预测。若整幅前画面和完整命令已重复，先按前驱净变化格数取相同绑定，缺前驱单列。该绑定的各笔净编辑一致才允许复现。遇到未见绑定，仅当至少两个不同绑定都产生相同结果，且所有已见结果一致时才放松这项条件。每次回执都可以反驳它。新增类比本身不取得控制资格。本轮尚未自动发明窗口形状或任意读数。

```mermaid
flowchart TD
    Prefix["发令前公开信息"] --> Rules["具体与放宽的规则"]
    Prefix --> Sites["前帧读数与完整命令"]
    Rules --> Predict["按地址冻结预测"]
    Sites --> Predict
    Predict --> Receipt["接收实发后的全部公开帧"]
    Receipt --> Preserve["保留具体模式与相位"]
    Receipt --> Witness["逐作用域区分支持与反例"]
    Witness --> Pullback["有限集拉回"]
    Pullback --> Cover["最少必要读数"]
    Cover --> Compare["独立实现核对"]
    Compare --> Rules
    Preserve --> Sites
    style Prefix fill:#dbeafe,stroke:#2563eb
    style Receipt fill:#dcfce7,stroke:#16a34a
    style Pullback fill:#ede9fe,stroke:#7c3aed
    style Compare fill:#fef3c7,stroke:#d97706
```

## 原生复现入口与通过条件

使用 Julia 1.12.6 和项目锁定依赖。原生 GAP 4.16.1 加官方必需包，取 [CAP_project](https://github.com/homalg-project/CAP_project/tree/a6563adbd400912e4ab29ad100403e350639f9f4) 的 CAP、MonoidalCategories、CartesianCategories、Toposes、FinSetsForCAP 及 [ToolsForHomalg](https://github.com/homalg-project/homalg_project/tree/eb4de454468b9ae722261044c586fcd568520ca6/ToolsForHomalg)。必须保留上游逻辑文件，含零字节文件。独立归档的历史内核为 [原始 AdjacentEffects.jl](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/AdjacentEffects.jl)。历史文件只在对照程序中读取，启动时核对摘要。

[统一入口](../../../tests/bench/v21_cap_experiment.py) 的输入依次指定本地 Julia、GAP、GAP 根目录、历史文件和新输出目录。以下相对路径为复现示例，执行位置为仓库根目录。

```bash
python3 tests/bench/v21_cap_experiment.py \
  --julia /opt/julia/bin/julia --gap /opt/gap/gap --gap-root /opt/gap \
  --historical /tmp/v21-base/AdjacentEffects.jl --output /tmp/v21-native-replay
```

- [公开流读取](../../../tests/bench/v21_cap_stream.py) 只用实发命令、前后可见状态及完整画面重建输入。历史提案、标签、结算值和文件名不进入学习器。
- [同前缀实验](../../../tests/bench/v21_cap_replay.jl) 分别测原窄规则、原宽规则、新的分域规则、加入区别恢复、继续加入画面补全。分域与恢复之间只在冻结时移除修订视图。生成阶段同一份历史，实验对照不参与控制。
- [统计器](../../../tests/bench/v21_cap_report.py) 要求第三轮重现原 456 与 576、132 次新增和 12 次受损。逐条列出受损、修复、新得失，按七个动作分开，统计实际错写及漏报。保存全部前缀表、每次求解记录和内容摘要。拉回对数可能重复经过不同前缀，不计作独立实证次数。
- [正式包回放](../../../tests/bench/v21_adjacent_receipts.jl) 用同一实际命令重新冻结。核对回显、每个窗口、票据序列化、删除未来记录再重建、边界隔离和结算。历史菜单上的新建议仅作旁观，不能据此宣称已发生改令。
- 先检查两种实现一致，再分别检查命中、错写、漏报和全部新损伤。原三轮均为已见资料，不能代替未见轨迹及真实多服务仲裁。若没有真正使用非空冲突图式，不得声称 CAP 实验完成。
