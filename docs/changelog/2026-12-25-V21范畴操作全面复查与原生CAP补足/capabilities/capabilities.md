# 本机能否把控制条件直接算成候选命令集合

台北时间 2026 年 12 月 25 日星期五 11:56。复查[早期对范畴塔、编译和惰性求值的分析](https://github.com/zdx3578/TddESCat/blob/f9f0b2ea128ca5db0c1f9719526ef7155da622b2/docs/changelog/2026-12-24-V21自主发现与递归改进/CAP两年技术选型/10-CAP推导范畴塔编译拓扑斯与惰性求值.md)，本次用本机现有的 Groups, Algorithms, Programming（群、算法与编程，GAP）4.16.1 和 Categories, Algorithms, Programming（范畴、算法与编程，CAP）2026.12-24 直接执行。**现有有限集环境可以把多个控制条件合取，为每个状态生成命令子集，随后精确还原每条命令的判断。** 在线选择仍须有事前预测，并处理读数缺失。

## 哪些操作实际可用

[探测程序](inventory.g)的[原始输出](inventory.txt)区分四种信号。`load` 表示尝试加载包，`candidates` 是当前搜索路径可见的包记录数。`bound` 只判断全局名称已绑定，`can` 是 `CanCompute` 对骨架有限集范畴 `SkeletalFinSets1` 的方法查询。下表称为“执行”的条目还实际传入了对象或态射。

|具体问题与代码位置|本机实测与限制|如何使用|
|---|---|---|
|Toposes（拓扑斯）2026.12-03，`Toposes/gap/Topos.gd` 第 156 至 198、267 至 274 行|执行子对象分类器、分类态射、真值合取及从判断恢复子对象。析取、蕴含、否定只查到方法|在已知域合并控制条件。未观察和无法判断应单独保留|
|CartesianCategories（笛卡尔范畴）2026.12-06，`CartesianCategories/gap/CartesianClosedCategories.gd` 第 208 行起|执行直积、投影、指数对象、幂对象及直积与指数之间的双向转换。单独的求值、抽象引入和消除只查到方法|将逐状态逐命令判定转成按状态查的命令集合。命令数大时避免构造整个幂集|
|Functor（函子）与 Natural Transformation（自然变换），`CAP/gap/CategoriesCategory.gi` 第 759、1152 至 1266 行|核心的 `CapFunctor` 与 `NaturalTransformation` 能直接执行。下节检验一张交换图|先给出成员、端点、归属或投影的读取程序，按实际箭头核验交换性。构造函数本身并不验证全部自然性方程|
|CompilerForCAP（范畴算法编译器）2026.12-04，`CompileCAPOperation.gi` 第 6 至 50 行和 `PrecompileCategory.gi` 第 9 至 44 行|已得到分类操作的增强语法树，带类型签名的编译函数在三个输入上得到相同态射。整类预编译未测|优先编译已稳定且反复执行的操作。整类构造器还要每次产生新实例，支持暂缓定型、禁用已有预编译。未计时，无提速结论|
|ActionsForCAP（作用范畴）2026.12-02，`ActionsForCAP/gap/ActionsCategory.gi` 第 29 至 52 行|包加载成功。[单独运行](left.g) `LeftActionsCategory(FinSet1(3))` 在第 47 行[失败](left.txt)。已定型、幺半条件成立，查询可加性时找不到方法。源码限定可加范畴|有限公开动作直接保留条件、定义域和成员映射，用态射复合处理次序。禁止为通过检查而伪设可加性|
|CategoricalTowers（范畴塔）相关包，`inventory.g` 第 3 至 18 行|依早期文档逐包核查 `FunctorCategories`、`SliceCategories`、`LocalesForCAP`、`LazyCategories`。均为零候选，加载失败，对应四个构造器名称也未绑定|本机尚无这些包的预层、切片、偏序或惰性范畴运行证据。先用已验证的有限集操作记录相容约束及各条证据来源|

`GroupsAsCategoriesForCAP`、`AttributeCategoryForCAP`、`GeneralizedMorphismsForCAP` 只核实加载。`KernelObject` 对当前有限集查不到计算方法。判定两个读数相同可用等化子，直接调用加性核没有依据。以上均限本次软件版本和根目录，未下载、安装其他扩展。

## 一次实际核验

[读数程序](observations.py)复用[先前的位置分组和目标](https://github.com/zdx3578/TddESCat/blob/f9f0b2ea128ca5db0c1f9719526ef7155da622b2/docs/changelog/2026-12-25-V21从动作差分到抽象多步控制/evidence/arrivals/trials.jsonl.gz)和[同前缀实发回执](https://github.com/zdx3578/TddESCat/blob/f9f0b2ea128ca5db0c1f9719526ef7155da622b2/docs/changelog/2026-12-25-V21从动作差分到抽象多步控制/evidence/held/probes.jsonl.gz)。从计划读取分叉步数，从回执读取实发命令。核对相同起点的完整历史一致、所有组合各有一次观测。逐槽核验成员颜色一致，比较上一步末帧和分叉动作首帧。未读取预报、置换表或已算好的控制答案。若有缺测，本程序停止。

[原生运算](menu.g)及[实测结果](menu.txt)均来自同一张表。80 个起始占位状态各有 3 个实发命令，共 240 对。84 对保持原本已占目标，178 对改变目标色占位集合，22 对同时满足。实测按以下方式核验。

1. Subobject Classifier（子对象分类器）将两组符合条件的状态与命令对分别变成真假判断，合取得到的映射与直接求交后分类完全一致。
2. Product–Exponential Adjunction（直积与指数的伴随）把这张表转为每个状态对应的命令子集。三个命令理论上有八种子集，实际出现四种。58 个起点对应空集，其余 22 个各有一条符合的命令。逆向展开后 240 个判断逐项一致，恢复的子对象恰好是最初的 22 对。
3. 给每个集合附上固定命令集，再投影去掉附加命令。先转成候选子集再投影，与先投影再转成候选子集，在这张交换图的 240 个输入上一致。该图检查读取程序相容性，未验证所有可能的关系模式。
4. 对保持、变化和两者合取的三个嵌入，检查编译后与直接计算的分类态射相等。

```mermaid
flowchart TD
    Observe["同前缀公开回执"] --> Retain["目标仍被占据"]
    Observe --> Change["目标色占位改变"]
    Retain --> Both["真值合取"]
    Change --> Both
    Both --> Menus["每个状态对应的命令子集"]
    Menus --> Restore["展开并还原满足条件的记录"]
    Restore --> Verify["逐项核对相同输入"]
    classDef raw fill:#dbeafe,stroke:#2563eb
    classDef predicate fill:#fef3c7,stroke:#b45309
    classDef control fill:#dcfce7,stroke:#15803d
    class Observe raw
    class Retain,Change,Both predicate
    class Menus,Restore,Verify control
```

**用途边界。** 这里的合取只问下一张公开画面，未检查是否更接近终点、整个过程中是否持续占据或哪个成员保持身份。空集仅指眼前这三个命令都不满足两个条件。后续接入控制时，先在命令合法、保持可判、变化可判的共同定义域上用冻结预测产生候选，再检验剩余距离或可达性。若不满足，分别记录已反驳、证据不足和暂时无解。不能依据这一行相同就合并多步状态。这次复算没有新增游戏动作或独立预测样本。

## 复现

在本目录运行。路径按现有原生安装和归档实际位置替换。最后一条是独立失败试验，`left.txt` 摘录了该错误和源码行号。

```bash
set -o pipefail
/path/to/gap -l '/path/to/package-root;/path/to/gap-installation' -b -q -r -A --quitonbreak --alwaystrace inventory.g
python3 -B observations.py /path/to/evidence/arrivals/trials.jsonl.gz /path/to/evidence/held/probes.jsonl.gz |
  /path/to/gap -l '/path/to/package-root;/path/to/gap-installation' -b -q -r -A --quitonbreak --alwaystrace menu.g
/path/to/gap -l '/path/to/package-root;/path/to/gap-installation' -b -q -r -A --quitonbreak --alwaystrace left.g
```
