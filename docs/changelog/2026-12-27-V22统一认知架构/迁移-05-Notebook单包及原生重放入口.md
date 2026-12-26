# Notebook 独立启动与重放入口

分支 `impl/2026-12-26-v22-cap-gap-transfer-suite`。基线 `0121735db11436a386ac97291e3369d18a0a8d3f` 已在真实 CLI 上验证旧重放批次拒绝。校验器会写完整失败状态，不开任何目标进程。记录见 `/home/zdx/github/VSAHDC/.runtime/TddESCat/v22-20261227/transfer-suite01/refusal`。

## 本地构建与验证

```sh
"$P" -B scripts/v22_notebook.py build --output "$OUT/V22.pyz" --bundle "$OFFICIAL" --jobs 1
"$P" -B "$OUT/V22.pyz" --workspace "$NEW" --runtime "$RUNTIME" --bundle "$OFFICIAL" --mode check
```

构建命令从当前干净提交生成 `git bundle`，装入单个 Python 可执行 ZIP 包。发布成品前自动从临时包在新目录验证 Git 提交与树、原生运行时、正式求解器及官方文件。已安装的官方包和共享工具链在包外只读校验，不复制到发布物。生成的独立仓库不依赖原工作树或远端检出。默认新目录位于共享运行时上级的 `worktree` 中。每次启动要求新目录。

使用 `--mode all` 在另一新目录执行所有正式阶段。也可在解开目录运行 `V22.ipynb`。单元来自本提交的 `STAGES` 和 CLI 实际支持项。先执行回归、重放、短程、干预。新增阶段按注册顺序插入，末尾执行长程和迁移。依赖显式绑定，任何失败都保留日志并中断后续调用。再次执行会新建独立结果目录。最后一节说明如何从重新验证的检出生成同类包。

`manifest.json` 保存版本、固定提交、树、完整搜索配置摘要、构建和原生库摘要、命令契约及每个包内文件的字节数与哈希。`performance` 记录独立启动的运行时核对、命令日志、资源样本与退出状态。可重复传入 `--evidence` 绑定同提交的真实运行和性能日志。已有原始公开证据保留在各自独立目录，未运行或失败的阶段不能计为完成。默认启动直接用共享 Python 编译、执行 Notebook 中各代码单元，无需安装或更换内核环境。

## 当前证据

本机 `zdx-2070` 的 `/home/zdx/github/VSAHDC/.runtime/TddESCat/v22-20261227/transfer-notebook01`。首次合成单包检查发现生成单元使用了字面换行，修正后通过 Notebook、独立 Git 克隆、时序、篡改、重打包边界及入口相关 16 项测试。关键 Ruff 与 Git 空白检查通过。此提交交付构建器。以整仓新提交做真实单包和干净目录验证需要干净的 Git 构建，验证日志另记。最终交付应在主实现合入后重新打包，将 `methods` 与 `transfer` 以及后续新增阶段纳入同一清单。
