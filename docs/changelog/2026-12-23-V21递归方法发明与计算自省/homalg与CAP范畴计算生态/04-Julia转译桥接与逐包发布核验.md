# Julia 到底接住了多少 CAP

[总览](00-从homalg到CAP的生态全景与选型.md) · [软件目录](01-八十三项软件包与源码目录.md) · [推导与编译](02-CAP从运算规范到推导和编译.md) · [数学实例](03-拓扑斯与同调代数的可计算实例.md) · **Julia** · [V21 与论文](05-递归方法发明的对照实验与研究原文.md)

台北时间 2026 年 12 月 23 日核对上游快照，具体版本以下表和提交链接为准。**23 个已注册转译包，5 个另有源码的高阶同调包。** 这 28 个项目只统计三个指定多包仓。桥接、独立矩阵包和拆分发布仓另行说明。

## 1　先根据运行时选路径

| 路径 | 实际执行位置 | 适合什么 | 选择前应核对什么 |
| --- | --- | --- | --- |
| [CAP.jl 0.9.1](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/Project.toml) 及同族转译包 | GAP 源码预先转成 Julia，在 Julia 中执行生成的函数和语义适配代码 | 有限集合、拓扑斯、预层、惰性计算、部分线性代数和模表示 | 核心直接依赖 AbstractAlgebra、Nemo、Base64，JSON3 为弱依赖。没有直接依赖 GAP.jl。要核对具体方法和版本 |
| [CapAndHomalg.jl 1.6.13](https://github.com/homalg-project/CapAndHomalg.jl/blob/332d7c6fa6870d17551db6dc9c52630aa621f789/Project.toml) | Julia 通过 GAP.jl 加载 GAP 包，提供对象转换和全局方法访问 | 已有 GAP 算法、教程、尚未转译的包 | [加载过程](https://github.com/homalg-project/CapAndHomalg.jl/blob/332d7c6fa6870d17551db6dc9c52630aa621f789/src/conversions.jl#L5-L36)可能因某个 GAP 包或外部依赖缺失而失败。安装 Julia 外壳不代表所有 GAP 包都能载入 |
| [HomalgProject.jl 1.5.1](https://github.com/homalg-project/HomalgProject.jl/blob/2876a928a4f99f424a1cf5abd595e568af5980dd/Project.toml) | 在上一路径上引入 GAP、Singular 等组件 | 同时需要 GAP 和 Singular 的同调代数流程 | [模块导入](https://github.com/homalg-project/HomalgProject.jl/blob/2876a928a4f99f424a1cf5abd595e568af5980dd/src/HomalgProject.jl#L62-L89)说明这一路径依赖桥接。不能把这个仓库当作整个 homalg 的原生重写 |
| [OscarForHomalg](https://github.com/homalg-project/OscarForHomalg/blob/a00f69ef97039fcb4d89e1f34341ed010177a817/PackageInfo.g) | 相反方向，从 GAP 使用 JuliaInterface 调用 OSCAR 组件 | 保持 GAP 侧控制流程，又要利用 Julia 代数能力 | 这是独立的互操作安排，单独检查版本与数据转换 |
| [MatricesForHomalg.jl 0.1.15](https://github.com/homalg-project/MatricesForHomalg.jl/blob/7e2c6c8c8a1fd85a827ceaa535036e8664bf6d52/Project.toml) | Julia 矩阵基础设施，以 Nemo 为直接依赖，Singular 为可选扩展 | 多个线性代数、模和函子包的共同依赖 | 在 [General 中另有版本](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/M/MatricesForHomalg/Versions.toml)，未把它塞进 23 个转译包的统计 |

如果需要完整的 [CompilerForCAP](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/PackageInfo.g)，本次选型直接选 GAP 原版。某些 Julia 文件名带有 `precompiled`，说明可以随源码分发预生成结果，不能由文件名推定编译器已移植。两条运行时路径可以用于独立对照，生产流程不应在失败时暗中切换实现。

## 2　自动转译的实际工作

1. [生成脚本](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/gap_to_julia/gap_to_julia#L48-L80)将包初始化、加载顺序等转换为 Julia 的文件包含。[后半段](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/gap_to_julia/gap_to_julia#L177-L231)按包处理示例依赖，进行语法替换并写出自动生成文件。
2. [模块入口](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/CAP.jl#L1-L19)依次装入预初始化、初始化和后初始化。[预初始化](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/pre_init.jl)引入 [GAP 语义适配](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap_emulation.jl#L145-L255)，含缓存、失败值和记录类型等处理。语法像 Julia，还要解决对象、属性和派发的差异。
3. [分拆脚本](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/dev/update_subsplits.sh#L15-L32)将子目录分拆到发布仓。[注册表中的 CAP](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/C/CAP/Package.toml)指向 [CAP.jl](https://github.com/homalg-project/CAP.jl/tree/3036fadaa14d912023cd0616cd50ba5cd0a262e0)。在多包仓和发布仓各看见一次同名包，仍只算一个。
4. [转换边界](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/gap_to_julia/gap_to_julia#L225-L265)显式跳过部分编译逻辑并删去部分依赖编译器的示例。脚本中遗留过有关惰性范畴可用性的注释，当前 [独立清单](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/LazyCategories/Project.toml) 和注册表证据优先。

| 检查项目 | GAP 与 Julia 对照结果 |
| --- | --- |
| 核心普通推导 | [GAP](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/DerivedMethods.gi) 与 [Julia](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/DerivedMethods.gi.autogen.jl) 均为 183 处行首登记、125 种目标，按源码顺序提取的目标名序列相同 |
| 拓扑斯普通推导 | [GAP](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/Toposes/gap/ToposDerivedMethods.gi) 与 [Julia](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/Toposes/src/gap/ToposDerivedMethods.gi.autogen.jl) 均为 60 处、53 种目标，序列相同 |
| 权重选择 | [GAP 版](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L384-L474) 与 [Julia 版](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/Derivations.gi.autogen.jl#L384-L474) 均含前件权重乘使用次数及普通同权判定 |
| 依赖自检 | [GAP 的自动分析警告](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L99-L118) 在 [Julia 对应段](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/Derivations.gi.autogen.jl#L99-L118) 被块注释包住。两边都能按声明算权重，却不能假定这一检查仍会执行 |
| 生成规模 | 对各子包 `src` 内所有 Julia 源文件按文件名统计。核心转译仓 579 个中 532 个以 `.autogen.jl` 结尾，范畴塔 197 个中 168 个，高阶同调 102 个中 85 个。文件数不代表逻辑覆盖率 |

[2026 年国际数学软件会议的转译报告](https://homalg-project.github.io/cct-icms-2026/program/)也将对象模型、类型系统等差异列为任务。上面的对应关系支持“已有大规模实际转译”，不足以证明任意输入都一致，也没有给出跨语言速度结论。

## 3　逐包发布核验

检查 [Julia General 注册表固定快照](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/Registry.toml) 中的名称和 Universally Unique Identifier（通用唯一标识符），再核对相应目录的 `Package.toml`、`Versions.toml` 与每个子包 `Project.toml`。逐项比较登记版本的 `git-tree-sha1` 和多包仓对应子目录的 Git 树标识，两者全长相等才显示“同树”，表中仅展示前九位便于复查。它说明注册版本的源码目录与取样时的开发目录完全对应，不证明跨语言语义相同，也不等于依赖求解一定成功。

### [CAP_project.jl](https://github.com/homalg-project/CAP_project.jl/tree/7f2d3d240e2c787eb649be0668d038c46f0ffb61)（13）

| Julia 包清单 | Julia 版本 | GAP 来源 | 转译标注版本 | GAP 当前清单 | General 核验 |
| --- | --- | --- | --- | --- | --- |
| [AdditiveClosuresForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/AdditiveClosuresForCAP/Project.toml) | 0.2.12 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/AdditiveClosuresForCAP/PackageInfo.g) | 2026.12-02 | 2026.12-02 | [同树 77042bf1d](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/A/AdditiveClosuresForCAP/Versions.toml) |
| [CAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/Project.toml) | 0.9.1 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/PackageInfo.g) | 2026.12-22 | **2026.12-23** | [同树 7443b705b](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/C/CAP/Versions.toml) |
| [CartesianCategories](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CartesianCategories/Project.toml) | 0.4.9 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CartesianCategories/PackageInfo.g) | 2026.12-06 | 2026.12-06 | [同树 9b96c32d9](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/C/CartesianCategories/Versions.toml) |
| [FinSetsForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/FinSetsForCAP/Project.toml) | 0.4.5 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/FinSetsForCAP/PackageInfo.g) | 2026.12-04 | **2026.12-05** | [同树 c398ad903](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/F/FinSetsForCAP/Versions.toml) |
| [FreydCategoriesForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/FreydCategoriesForCAP/Project.toml) | 0.2.13 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/FreydCategoriesForCAP/PackageInfo.g) | 2026.12-03 | 2026.12-03 | [同树 5a619ec6e](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/F/FreydCategoriesForCAP/Versions.toml) |
| [GeneralizedMorphismsForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/GeneralizedMorphismsForCAP/Project.toml) | 0.1.4 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/GeneralizedMorphismsForCAP/PackageInfo.g) | 2026.12-02 | 2026.12-02 | [同树 9ece09a18](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/G/GeneralizedMorphismsForCAP/Versions.toml) |
| [LinearAlgebraForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/LinearAlgebraForCAP/Project.toml) | 0.2.11 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/LinearAlgebraForCAP/PackageInfo.g) | 2026.12-02 | 2026.12-02 | [同树 aac12b4fb](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/L/LinearAlgebraForCAP/Versions.toml) |
| [LinearClosuresForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/LinearClosuresForCAP/Project.toml) | 0.2.10 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/LinearClosuresForCAP/PackageInfo.g) | 2026.12-03 | 2026.12-03 | [同树 f1f4f33df](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/L/LinearClosuresForCAP/Versions.toml) |
| [LocalesForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/LocalesForCAP/Project.toml) | 0.1.5 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LocalesForCAP/PackageInfo.g) | 2026.12-16 | 2026.12-16 | [同树 7c09e9484](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/L/LocalesForCAP/Versions.toml) |
| [ModulePresentationsForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/ModulePresentationsForCAP/Project.toml) | 0.2.7 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/ModulePresentationsForCAP/PackageInfo.g) | 2026.12-02 | 2026.12-02 | [同树 8af1aeb49](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/M/ModulePresentationsForCAP/Versions.toml) |
| [MonoidalCategories](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/MonoidalCategories/Project.toml) | 0.3.7 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/MonoidalCategories/PackageInfo.g) | 2026.12-02 | 2026.12-02 | [同树 59f124490](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/M/MonoidalCategories/Versions.toml) |
| [Toposes](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/Toposes/Project.toml) | 0.1.31 | [核心仓](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/Toposes/PackageInfo.g) | 2026.12-03 | 2026.12-03 | [同树 9d38fb378](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/T/Toposes/Versions.toml) |
| [ZXCalculusForCAP](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/ZXCalculusForCAP/Project.toml) | 0.2.23 | [独立仓](https://github.com/homalg-project/ZXCalculusForCAP/blob/0914df615e93c5e53bf25fe3cd3e08d74de0e56d/PackageInfo.g) | 2026.11-01 | 2026.11-01 | [同树 6bd93f3c6](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/Z/ZXCalculusForCAP/Versions.toml) |

### [CategoricalTowers.jl](https://github.com/homalg-project/CategoricalTowers.jl/tree/56b7c1ad1dc416a66c77849660eda354dc5c0485)（10）

| Julia 包清单 | Julia 版本 | GAP 来源 | 转译标注版本 | GAP 当前清单 | General 核验 |
| --- | --- | --- | --- | --- | --- |
| [FiniteCocompletions](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/FiniteCocompletions/Project.toml) | 0.1.2 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FiniteCocompletions/PackageInfo.g) | 2026.12-08 | 2026.12-08 | [同树 0615288b0](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/F/FiniteCocompletions/Versions.toml) |
| [FpCategories](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/FpCategories/Project.toml) | 0.1.19 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FpCategories/PackageInfo.g) | 2026.12-10 | 2026.12-10 | [同树 1bf8b48dd](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/F/FpCategories/Versions.toml) |
| [FpLinearCategories](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/FpLinearCategories/Project.toml) | 0.2.9 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FpLinearCategories/PackageInfo.g) | 2026.12-08 | 2026.12-08 | [同树 693921761](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/F/FpLinearCategories/Versions.toml) |
| [FunctorCategories](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/FunctorCategories/Project.toml) | 0.1.2 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/PackageInfo.g) | 2026.12-18 | 2026.12-18 | [同树 8a2339d53](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/F/FunctorCategories/Versions.toml) |
| [LazyCategories](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/LazyCategories/Project.toml) | 0.1.3 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/PackageInfo.g) | 2026.12-04 | 2026.12-04 | [同树 665677e86](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/L/LazyCategories/Versions.toml) |
| [PresheafCategories](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/PresheafCategories/Project.toml) | 0.1.11 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/PresheafCategories/PackageInfo.g) | 2026.12-06 | 2026.12-06 | [同树 5f5ebe3ac](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/P/PresheafCategories/Versions.toml) |
| [QuotientCategories](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/QuotientCategories/Project.toml) | 0.2.10 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/QuotientCategories/PackageInfo.g) | 2026.12-04 | 2026.12-04 | [同树 22dcc74ad](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/Q/QuotientCategories/Versions.toml) |
| [SliceCategories](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/SliceCategories/Project.toml) | 0.1.2 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/SliceCategories/PackageInfo.g) | 2026.12-02 | 2026.12-02 | [同树 a679d333f](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/S/SliceCategories/Versions.toml) |
| [SubcategoriesForCAP](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/SubcategoriesForCAP/Project.toml) | 0.1.2 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/SubcategoriesForCAP/PackageInfo.g) | 2026.12-02 | 2026.12-02 | [同树 a31228fa0](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/S/SubcategoriesForCAP/Versions.toml) |
| [ToolsForCategoricalTowers](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/ToolsForCategoricalTowers/Project.toml) | 0.1.16 | [范畴塔](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/ToolsForCategoricalTowers/PackageInfo.g) | 2026.12-14 | 2026.12-14 | [同树 1f132b103](https://github.com/JuliaRegistries/General/blob/3af08ac654dc7f326bd197f60de6a72d76bb5167/T/ToolsForCategoricalTowers/Versions.toml) |

### [HigherHomologicalAlgebra.jl](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/tree/1307c22735397950b6a3d57bb7d5517910a12c4c)（5）

| Julia 包清单 | Julia 版本 | GAP 来源 | 转译标注版本 | GAP 当前清单 | General 核验 |
| --- | --- | --- | --- | --- | --- |
| [Bicomplexes](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/blob/1307c22735397950b6a3d57bb7d5517910a12c4c/Bicomplexes/Project.toml) | 0.1.0 | [高阶同调](https://github.com/homalg-project/HigherHomologicalAlgebra/blob/aa3635b29f78e61e948ab6489352246820e624ea/Bicomplexes/PackageInfo.g) | 2026.07-01 | **2026.12-01** | 未检出 |
| [ComplexesCategories](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/blob/1307c22735397950b6a3d57bb7d5517910a12c4c/ComplexesCategories/Project.toml) | 0.1.3 | [高阶同调](https://github.com/homalg-project/HigherHomologicalAlgebra/blob/aa3635b29f78e61e948ab6489352246820e624ea/ComplexesCategories/PackageInfo.g) | 2026.11-01 | **2026.12-02** | 未检出 |
| [DerivedCategories](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/blob/1307c22735397950b6a3d57bb7d5517910a12c4c/DerivedCategories/Project.toml) | 0.1.0 | [高阶同调](https://github.com/homalg-project/HigherHomologicalAlgebra/blob/aa3635b29f78e61e948ab6489352246820e624ea/DerivedCategories/PackageInfo.g) | 2026.11-01 | **2026.12-02** | 未检出 |
| [HomotopyCategories](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/blob/1307c22735397950b6a3d57bb7d5517910a12c4c/HomotopyCategories/Project.toml) | 0.1.0 | [高阶同调](https://github.com/homalg-project/HigherHomologicalAlgebra/blob/aa3635b29f78e61e948ab6489352246820e624ea/HomotopyCategories/PackageInfo.g) | 2026.11-01 | **2026.12-02** | 未检出 |
| [TriangulatedCategories](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/blob/1307c22735397950b6a3d57bb7d5517910a12c4c/TriangulatedCategories/Project.toml) | 0.1.0 | [高阶同调](https://github.com/homalg-project/HigherHomologicalAlgebra/blob/aa3635b29f78e61e948ab6489352246820e624ea/TriangulatedCategories/PackageInfo.g) | 2026.07-01 | **2026.12-01** | 未检出 |

**如何解读分母。** 13 个核心转译仓项目中，11 个源自 GAP 主仓，`LocalesForCAP` 来自范畴塔，`ZXCalculusForCAP` 来自独立仓。范畴塔转译仓再提供 10 个。因此按原始仓回算，已注册对应包是主仓 11/22、范畴塔 11/21、高阶同调 0/7，外加一个独立项目。按三个 GAP 多包仓的 50 项，22 项有已登记的同名转译，另有 5 项只在所查源码中出现。这个比例不衡量函数覆盖。

23 个登记包里，21 个标注的 GAP 来源版本与当前清单相同。两处差异专门复查了 Git 比较结果。

- [CAP 2026.12-22 到当前取样](https://github.com/homalg-project/CAP_project/compare/CAP-2026.12-22...2f323c6eb8c5bae991467601207bd97ac3cdf074) 限定 `CAP/` 子目录，变化是包清单和生成对偶推导的测试。
- [FinSetsForCAP 2026.12-04 到当前取样](https://github.com/homalg-project/CAP_project/compare/FinSetsForCAP-2026.12-04...2f323c6eb8c5bae991467601207bd97ac3cdf074) 限定 `FinSetsForCAP/` 子目录，变化是包清单和构建文件。

这两段差异都未碰到相应子目录内的 `gap/` 算法文件。不能仅凭版本差一号就判定少了一个算法。也不能反过来忽略转译器本身的语义差异。

## 4　Continuous Integration（持续集成）的实际状态

以下各取一个与所列源码提交对应的上游测试工作流。点击仓名查看固定源码，点击结论打开作业。作业包括构建和汇总，作业数不等同于测试用例数。

| 仓库 | 提交前缀 | 上游结果 | 作业解释 |
| --- | --- | --- | --- |
| [CAP_project](https://github.com/homalg-project/CAP_project/tree/2f323c6eb8c5bae991467601207bd97ac3cdf074) | 2f323c6eb | [成功](https://github.com/homalg-project/CAP_project/actions/runs/51170881225) | 18 项成功 |
| [CategoricalTowers](https://github.com/homalg-project/CategoricalTowers/tree/6e7e1c902bcd75efe63cad092bd37198bbde2456) | 6e7e1c902 | [成功](https://github.com/homalg-project/CategoricalTowers/actions/runs/51042846979) | 24 项成功 |
| [homalg_project](https://github.com/homalg-project/homalg_project/tree/eb4de454468b9ae722261044c586fcd568520ca6) | eb4de4544 | [成功](https://github.com/homalg-project/homalg_project/actions/runs/51068291028) | Tests 成功，覆盖率上传另计 |
| [HigherHomologicalAlgebra](https://github.com/homalg-project/HigherHomologicalAlgebra/tree/aa3635b29f78e61e948ab6489352246820e624ea) | aa3635b29 | [有失败](https://github.com/homalg-project/HigherHomologicalAlgebra/actions/runs/51041321696) | 15 项成功，1 项在保持工作流活跃的步骤失败 |
| [CAP_project.jl](https://github.com/homalg-project/CAP_project.jl/tree/7f2d3d240e2c787eb649be0668d038c46f0ffb61) | 7f2d3d240 | [成功](https://github.com/homalg-project/CAP_project.jl/actions/runs/51253771084) | 40 项成功，1 项跳过 |
| [CategoricalTowers.jl](https://github.com/homalg-project/CategoricalTowers.jl/tree/56b7c1ad1dc416a66c77849660eda354dc5c0485) | 56b7c1ad1 | [成功](https://github.com/homalg-project/CategoricalTowers.jl/actions/runs/51242484502) | 52 项成功，1 项跳过，已合并两页作业记录 |
| [HigherHomologicalAlgebra.jl](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/tree/1307c22735397950b6a3d57bb7d5517910a12c4c) | 1307c2273 | [有失败](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/actions/runs/51240327606) | 36 项失败都在安装全部包步骤，另有 1 项成功和 1 项跳过 |
| [CapAndHomalg.jl](https://github.com/homalg-project/CapAndHomalg.jl/tree/332d7c6fa6870d17551db6dc9c52630aa621f789) | 332d7c6fa | [有失败](https://github.com/homalg-project/CapAndHomalg.jl/actions/runs/51251206338) | Julia 1.12 的 4ti2Interface 加载出错 |
| [HomalgProject.jl](https://github.com/homalg-project/HomalgProject.jl/tree/2876a928a4f99f424a1cf5abd595e568af5980dd) | 2876a928a | [成功](https://github.com/homalg-project/HomalgProject.jl/actions/runs/51247428828) | 所选工作流 3 项成功 |

**两个明确的阻碍。** [高阶同调安装日志](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/actions/runs/51240327606/job/158275040719)显示 CAP 锁在 0.9.1，而 [TriangulatedCategories 0.1.0](https://github.com/homalg-project/HigherHomologicalAlgebra.jl/blob/1307c22735397950b6a3d57bb7d5517910a12c4c/TriangulatedCategories/Project.toml) 声明 `~0.8.10`，要求至少 0.8.10 且低于 0.9.0。交集为空。在目前组合下，优先选原 GAP 高阶包。若推进转译，需要在独立项目中解决版本约束后复跑数学用例，单改版本范围不算完成。

[桥接日志](https://github.com/homalg-project/CapAndHomalg.jl/actions/runs/51251206338/job/158310789317)显示 4ti2Interface 无法载入。它暴露的是该作业的包加载问题，不能推出所有桥接调用都失败，也不能据另一仓成功就消除这项问题。

## 5　第一项可复核的 Julia 入门计算

下面按 [上游等化子文档测试](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/FinSetsForCAP/docs/src/SkeletalEqualizer.g.autogen.md)的映射数据重新命名。源集合有五个位置，目标有三个值。三张读数表在位置 0 和 4 一致。骨架集合的元素编号从 0 开始，Julia 数组的索引仍从 1 开始。

```julia
using CAP, MonoidalCategories, CartesianCategories, Toposes, FinSetsForCAP

observations = FinSet(5)
readings = FinSet(3)
first_reading = MapOfFinSets(observations, [2, 2, 0, 1, 1], readings)
second_reading = MapOfFinSets(observations, [2, 1, 2, 0, 1], readings)
third_reading = MapOfFinSets(observations, [2, 0, 1, 0, 1], readings)
readout_family = [first_reading, second_reading, third_reading]
agreement = Equalizer(readout_family)
inclusion = EmbeddingOfEqualizer(readout_family)
Display(inclusion)
probe = MapOfFinSets(FinSet(2), [4, 0], observations)
factorization = UniversalMorphismIntoEqualizer(readout_family, probe)
Display(factorization)
```

`agreement` 表示相同读数的位置所成的对象，`inclusion` 把它的两个位置映回 0、4。`probe` 按相反次序访问这两个位置，`factorization` 应返回 1、0，复合回嵌入就恢复 4、0。这段改名代码依据源码和上游例子编写，本次没有在本机执行或安装依赖。
