"""按游戏生成已经过有限划分校验的同一批整数列。"""
import sys
from pathlib import Path
from collections import defaultdict
from native_review import cases, dense, review

columns = {}
review(Path(sys.argv[1]), columns)
groups = defaultdict(list)
for row, (game, step) in enumerate(columns["name"]):
    groups[game].append(row)
diagrams = []
for name, keys, reads, successors in cases(columns):
    answers = dense(zip(reads, successors, strict=True))
    fields = (keys, reads, successors, answers)
    if len(keys) == len(columns["name"]):
        for rows in groups.values():
            diagrams.append([dense(field[row] for row in rows) for field in fields])
    else:
        diagrams.append(fields)
print(len(diagrams))
for fields in diagrams:
    print(len(fields[0]))
    for field in fields:
        print(*field)
