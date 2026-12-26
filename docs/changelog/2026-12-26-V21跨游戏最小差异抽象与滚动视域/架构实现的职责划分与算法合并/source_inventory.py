"""只读统计 Julia 文件、字面 include、特定入口与跨文件相同连续行，不推导运行次数。"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re


def inventory(folder):
    files = {path.name: path.read_text(encoding="utf-8").splitlines() for path in sorted(folder.glob("*.jl"))}
    modules = defaultdict(list)
    includes = defaultdict(list)
    owners = {}
    def visit(name, owner):
        if name in owners:
            raise ValueError("repeated include " + name)
        for line in files[name]:
            match = re.match(r'^\s*(?:bare)?module\s+(\w+)', line)
            if match:
                owner = match.group(1)
        owners[name] = owner
        modules[owner].append(name)
        for line in files[name]:
            match = re.match(r'^\s*include\("([^"]+\.jl)"\)', line)
            if match:
                includes[name].append(match.group(1))
                visit(match.group(1), owner)
    visit("TddESCat.jl", None)
    calls = {}
    for name in ("minimal_distinction_cover", "shortest_guard_cover", "separate_readings",
                 "witnessed_joint_refinements", "local_refinements", "grouped_cover",
                 "compare_controls", "goal_fiber", "binding_commutes", "discover_projection!"):
        pattern = re.compile(r"(?<![\w!])" + re.escape(name) + r"\s*\(")
        matches = defaultdict(list)
        for source, lines in files.items():
            for index, line in enumerate(lines, 1):
                if re.match(r"^\s*(?:#|function\s+)",line):
                    continue
                if pattern.search(line):
                    matches[source].append(index)
        calls[name] = dict(files=len(matches), lines=sum(map(len,matches.values())), where=matches)
    # 按整行比对，保留符号名和字面值。空行、整行注释打断匹配。
    windows = defaultdict(list)
    size = 8
    for name, lines in files.items():
        for start in range(len(lines)-size+1):
            segment = tuple(line.strip() for line in lines[start:start+size])
            if all(line and not line.startswith("#") for line in segment):
                windows[segment].append((name,start+1))
    hits = defaultdict(set)
    pairs = Counter()
    for positions in windows.values():
        participants = sorted({name for name, _ in positions})
        if len(participants)<2:
            continue
        for name, number in positions:
            hits[name].update(range(number,number+size))
        for index, name in enumerate(participants):
            for other in participants[index+1:]:
                pairs[name,other]+=1
    identity = hashlib.sha256()
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix in (".jl", ".g"):
            identity.update(path.name.encode()+b"\0"+path.read_bytes()+b"\0")
    driver = files["OnlineDriver.jl"]
    return dict(source_digest=identity.hexdigest(), files=len(files), physical_lines=sum(map(len, files.values())),
                outside=sorted(set(files)-owners.keys()), includes=sum(map(len, includes.values())),
                modules={key:dict(files=len(names),lines=sum(len(files[name]) for name in names))
                         for key,names in modules.items()},
                largest_by_lines=sorted(((name,len(lines)) for name,lines in files.items()),
                                        key=lambda pair:-pair[1])[:12],
                driver_session_version_keys=sorted(set(re.findall(r'get\(session_contract,\s*"([^"]*version)"',
                                                                   "\n".join(driver)))),
                driver_freeze=sorted(set(re.findall(r'\b(freeze_\w+!?)\(', "\n".join(driver)))),
                clone_scan=dict(window=size, files=len(hits), union_lines=sum(map(len,hits.values())),
                                file_pairs=len(pairs), most_shared_windows=pairs.most_common(12)),
                callers=calls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    args = parser.parse_args()
    print(json.dumps(inventory(args.source), ensure_ascii=False, indent=2))
