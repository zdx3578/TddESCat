# 原生 CAP 进入真实签发的作用条件和成员读取

2026-12-26，协议 45。原生工作进程处理的是发令前已知的有限图。正式机上的在线签发、重建和对照仍与旧公开轨迹评分分开统计。这里用第 41 组已解封的 25 份开发历史做同轨迹配对。

## 谁在做决定

1. `NativeActionCategory.solve` 在 `AdjacentEffects.observe!` 对接已变化且正负两侧都有证据的条件问题。七项读数的同值行先合并，携带正、负或两者。原生 GAP 按投影分组，等化子挑出相邻同类行，余等化子把相连的行压为商。以混合类的真值谓词作拉回，产生尚需区分的正反例。已经分不开的同一读数保留在拒绝侧。每次取得一个必要区别即可剔除遗漏该区别的其余掩码，无须展开正负样本积。最小性限于现有七个输入维度及其固定代价顺序。
2. `install_cover!` 把原生选中的条件装入后续可执行的写入规则。Julia 逐项核验最小性和商大小。等化子的另一处调用在 `generated_forecast`，实际决定作用范围、成员重绑定和旧值留用。审计时按每次签发保存唯一比较、选择下标、使用次数和展开重数。跨签发的读取、撤证、重建均重新绑定。
3. `verify_ticket` 与 `v21_transfer_audit` 在 Python 中独立穷举投影、检查冲突和每项相等判定。配对程序逐步比对原生与 Julia 的命令、输入、读取、生成依据和输出。有限图核验本身只证明给出的图与结果相符，输入来源另由公开前缀、重建和配对核验。原生程序不接收游戏名、事件号、文件路径或后继画面。
4. 原生运行显式设置两项环境变量，只有当前用户的求解器角色接收。批次入口的 `--native-cap` 要求两项都存在。启动和收尾核对 GAP 可执行文件和工作程序的 SHA-256，逐份核对选定回执会话。包版本由握手和实际签发记录。声明原生后禁止静默回落，未声明时仍可用纯 Julia，冻结学习不启动原生服务。

## 实测

本机 zdx-2070，GAP 4.16.1、CAP 2026.12-24、FinSetsForCAP 2026.12-05。公开开发批 25 × 300 发，7,500 / 7,500 项在剥离后端证明后配对相等。5,275 发有非空图。**本轮替换后端的端点预测净增为 0**。配对没有检验多服务自主决策、反事实或通关。

| 账目 | 次数 |
|---|---:|
| 条件请求 / 签发内去重 | 747 / 391 |
| 逻辑正负对，含重复使用 | 12,586,749 |
| 同值冲突，含重复使用 / 按构建和读数去重 | 815 / 131 |
| 商和拉回问题，按被实际检验的条件投影计 | 1,384 |
| 成员等化请求 / 签发内去重 / 跨签发同输入种数 | 14,020 / 8,001 / 545 |
| 比较读数 / 签发内压缩 / 符合相等 | 1,224,157 / 30,995 / 1,013,374 |

工作进程额外参与前缀恢复，共执行成员等化 8,012 次。相邻商图分割为最多七条边的小段，邻段只在一个端点相交，拼接时只把末类和下一首类合并。每个局部商按有序边集缓存，任意相邻点等价当且仅当该边存在，且类数必须符合完整路径。58,693 个子段实际构造 174 个不同的原生余等化子。整批原生启动 1.66 秒，调用和通信 11.48 秒。两路并发运行含编译、等待和回放的墙钟时间分别为原生 461.33 秒，Julia 448.65 秒。两臂有共享编译缓存，不能用此差值推算稳定运行速度。

另取四份共 1,200 发的相同 257 个条件问题做计算对照。整图商调用 82.777 秒，分段版本正式复算 4.904 秒，未含启动。逐题比较掩码、冲突、类别数和检查投影数。1,200 发完整复跑的原始压缩记录逐字节一致。保留旧工作程序、问题和测量结果在 [原生实测目录](evidence/native-action)。全套 25 份的逐游戏结果见 [paired.json](evidence/native-action/paired.json) 和 [audit.json](evidence/native-action/audit.json)。

## 原生复算

两项路径指向同一台机器的原生 GAP 和包目录。运行目录为仓库根目录，需已准备本机 Julia、Python 依赖。

```bash
export TDDE_ACTION_CAP_GAP="$GAP" TDDE_ACTION_CAP_ROOTS="$GROOT"
c=docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence
v="$c/native-action"
d=$(mktemp -d)
for name in reference blocks
do
    p="julia/TddESCat/src/ActionCategories.g"
    if [ "$name" = reference ]; then p="$v/reference.g"; fi
    python -B -m tests.bench.v21_native_cost measure "$v/questions.jsonl.gz" "$GAP" "$GROOT" "$p" "$d/$name.json"
done
tar -xf "$c/fresh-41/frozen.tar.xz" -C "$d" live/public
run_arm() {
    julia --project=julia/TddESCat --startup-file=no -O1 tests/bench/v21_adjacent_receipts.jl \
        --issued-only "$d"/live/public/*.jsonl.gz | gzip -3n > "$d/$1.gz"
}
run_arm native
(unset TDDE_ACTION_CAP_GAP TDDE_ACTION_CAP_ROOTS && run_arm julia)
python -B -m scripts.v21_transfer_audit "$d/native.gz" --public "$d/live/public"
python -B -m tests.bench.v21_native_cost compare "$d/native.gz" "$d/julia.gz"
```

两棵源代码树各自通过原生进程的 21 项断言，另通过共同作用、生成、迁移、策略及恢复 861 项断言。Python 各运行 993 项，跳过 70 项。另携带真实原生证明运行 33 项全部通过。最终命令回放旧商版本 257 题再次一致，耗时 85.366 秒。
