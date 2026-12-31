# SPDX-License-Identifier: GPL-2.0-or-later
"""只生成补丁。输入是含 FinSetsForCAP/ 的 CAP_project 源码根目录。"""
from argparse import ArgumentParser
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = "FinSetsForCAP/gap/SkeletalFinSets.gi"
TEST = "FinSetsForCAP/tst/ExplicitCoequalizer.tst"
EXPECTED = "c055fb61068ae0350e064dcfaac72816412e62402b37b7a13c1763469dd43ac8"


def patch(root):
    raw = (root / SOURCE).read_bytes()
    if sha256(raw).hexdigest() != EXPECTED:
        raise ValueError("原文件摘要不同，请单独审阅对应版本")
    if (root / TEST).exists():
        raise FileExistsError(root / TEST)
    old = raw.decode("utf-8")
    start = old.index("InstallGlobalFunction( SKELETAL_FIN_SETS_ExplicitCoequalizer,")
    stop = old.index("end );", start) + len("end );")
    body = (HERE / "ExplicitCoequalizer.g").read_text(encoding="utf-8")
    new = old[:start] + body[body.index("InstallGlobalFunction("):].rstrip() + old[stop:]
    case = (HERE / "ExplicitCoequalizer.tst").read_text(encoding="utf-8")
    return "".join((
        f"diff --git a/{SOURCE} b/{SOURCE}\n",
        *unified_diff(old.splitlines(True), new.splitlines(True), "a/"+SOURCE, "b/"+SOURCE),
        f"diff --git a/{TEST} b/{TEST}\nnew file mode 100644\n",
        *unified_diff([], case.splitlines(True), "/dev/null", "b/"+TEST),
    ))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    sys.stdout.buffer.write(patch(cli.parse_args().root).encode("utf-8"))
