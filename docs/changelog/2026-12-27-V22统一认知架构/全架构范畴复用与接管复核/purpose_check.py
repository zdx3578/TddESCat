"""历史公开回执检验。只读 e31dac9f 下实发实验的 evidence 目录，不启动游戏。"""
from collections import defaultdict
import gzip
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import sys


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def stamp(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":"),
                             allow_nan=False).encode()).hexdigest()


def open_rows(path, checksum):
    check(sha256(path.read_bytes()).hexdigest() == checksum, path.name)
    with gzip.open(path) as stream:
        yield from map(json.loads, stream)


def changes(before, after):
    check(len(before)==len(after) and all(len(a)==len(b) for a,b in zip(before,after)), "canvas")
    return frozenset((column,row,old,after[row][column]) for row,line in enumerate(before)
                     for column,old in enumerate(line) if old != after[row][column])


def prefix(location, game, number, digest):
    feed = open_rows(location/"public"/(game+".jsonl.gz"),digest)
    history = []
    previous = None
    for offer in feed:
        receipt, settled = next(feed), next(feed)
        check((receipt["kind"],settled["kind"]) == ("receipt","settlement"), "order")
        if offer["kind"] == "reset":
            command = [0,-1,-1]
        else:
            check(offer["kind"] == "dispatch", "command")
            command = offer["value"]["action"]
            if offer["number"] == number:
                check(command == offer["value"]["decision"]["command"], "dispatch")
                return history, previous, offer["value"]["decision"]
        history.append((command,stamp(receipt["value"])))
        previous = receipt["value"]
    raise ValueError("missing original event")


def test_group(public, closure, sample, digest):
    history, before, plan = prefix(public,sample["game"],sample["step"],digest)
    check(any(all(definition[key]==sample[key] for key in ["target","reading","offset"])
              for definition in plan["distinctions"]), "unfrozen definition")
    horizontal,vertical = sample["offset"]
    grid = before["frame"][-1]
    members = {(column-horizontal,row-vertical) for row,line in enumerate(grid)
               for column,value in enumerate(line) if value==sample["reading"]
               and 0<=column-horizontal<len(line) and 0<=row-vertical<len(grid)}
    feed = open_rows(closure/sample["archive"],sample["sha256"])
    parts = defaultdict(list)
    screens, windows = set(), set()
    for trial in sample["evidence"]:
        site = trial["site"]
        arm = "click-%s-%s"%tuple(site)
        check(len(history)==trial["prefix_receipts"],"prefix count")
        for index,(command,expected) in enumerate(history):
            record = next(feed)
            value = record["value"]
            check(record["kind"]=="prefix" and value["equal"] and value["arm"]==arm and
                  value["command"]==command and value["index"]==index and
                  value["receipt_sha256"]==expected,"prefix")
        issue,receipt = next(feed),next(feed)
        check(issue["kind"]=="issue" and issue["value"]==dict(arm=arm,command=[6,*site])
              and receipt["kind"]=="receipt" and receipt["value"]["arm"]==arm,"arm")
        result = receipt["value"]["value"]
        check(stamp(result)==trial["receipt_sha256"] and 6 in before["available_actions"]
              and result["action_input"]==dict(id=6,data=dict(x=site[0],y=site[1]))
              and result["state"]=="NOT_FINISHED" and not result["full_reset"] and
              before["levels_completed"]==result["levels_completed"],"receipt")
        frames = [grid,*result["frame"]]
        delta = changes(grid,frames[-1])
        window = tuple(changes(early,late) for early,late in zip(frames,frames[1:]))
        local = frozenset(change for change in delta if change[:2] in members)
        check(local==frozenset(map(tuple,trial["projected"])),"projection")
        parts[local].append((tuple(site),delta,window))
        screens.add(delta)
        windows.add(window)
    check(next(feed,None) is None and len(parts)==len(sample["projected_classes"])
          and len(screens)==len(sample["endpoint_classes"]), "trailing data or changed result")
    rows = []
    for effect, arms in sorted(parts.items(),key=lambda item: sorted(item[0])):
        sites = sorted(arm[0] for arm in arms)
        all_edits = set.union(*(set(arm[1]) for arm in arms))
        shared_edits = set.intersection(*(set(arm[1]) for arm in arms))
        possible_positions = {edit[:2] for edit in all_edits}
        changed_in_all = set.intersection(*({edit[:2] for edit in arm[1]} for arm in arms))
        differences = [{edit[:2] for edit in first[1]^second[1]}
                       for first,second in combinations(arms,2) if first[1]!=second[1]]
        # 给局部答案追加哪些受保护位置的实际末值，才能决定已测的全屏末值？
        # 逐冲突扩展所有极小击中集。以覆盖每条异答边为准，禁止用最终答案生成发前特征。
        minimal = {frozenset()}
        for conflict in differences:
            expanded = {prior|{position} for prior in minimal for position in conflict}
            minimal = {trial for trial in expanded if not any(prior<trial for prior in expanded)}
        for subset in minimal:
            groups = defaultdict(set)
            for _,delta,_ in arms:
                groups[frozenset(edit for edit in delta if edit[:2] in subset)].add(delta)
            check(all(len(bucket)==1 for bucket in groups.values()),"insufficient")
            check(all(any(conflict & subset == {item} for conflict in differences) for item in subset),
                  "not minimal")
        rows.append(dict(target_edits=sorted(effect), commands=len(sites), endpoints=len({a[1] for a in arms}),
                         windows=len({a[2] for a in arms}), ambiguous_pairs=len(differences),
                         guaranteed_writes=len(shared_edits), possible_writes=len(all_edits),
                         sometimes_changed=sorted(possible_positions-changed_in_all),
                         minimal_extra_endpoint_readouts=sorted(sorted(item) for item in minimal)))
    return dict(game=sample["game"],step=sample["step"], commands=len(sample["evidence"]),
                prefix_checks=len(history)*len(sample["evidence"]), local_classes=len(parts),
                endpoint_classes=len(screens), window_classes=len(windows), classes=rows)


def counterexamples():
    # 数学语义的独立枚举，不执行生产代码。
    def value(left,right):
        if not left:
            return right
        if not right or left==right:
            return left
        return 0
    triples = list(product(range(3),repeat=3))
    failed = [items for items in triples if value(value(*items[:2]),items[2])!=value(items[0],value(*items[1:]))]
    masked = [items for items in triples if 0 in items and len(set(items)-{0})>1]
    withdrawals = 0
    for readings in triples:
        sources = [frozenset([(index,reading)]) if reading else frozenset()
                   for index,reading in enumerate(readings)]
        first,second,third = sources
        check((first|second)|third == first|(second|third),"union")
        full = first|second|third
        for index in range(3):
            left = full-sources[index]
            check(left==frozenset().union(*(item for number,item in enumerate(sources) if number!=index)),
                  "withdraw")
            withdrawals += 1
    # 提议的三个条件依次指异位、实签、命中。未实签没有该提议的命中。
    possible = [row for row in product([False,True],repeat=3) if not row[2] or row[1]]
    examples = [(first,second) for first,second in product(possible,repeat=2)
                if (first[0] or second[0]) and (first[2] or second[2])
                and not (all(first) or all(second))]
    return dict(triples=len(triples), lost_associativity_if_values_only=failed,
                uncovered_and_conflicting=masked, source_union_failures=0,
                single_withdrawals_checked=withdrawals, offer_pairs=len(possible)**2,
                false_links_if_projected_first=len(examples), witness=examples[0])


def main(folder):
    public,closure = folder/"final",folder/"closure-final"
    raw = (public/"summary.json").read_bytes()
    inputs = json.loads(raw)
    summary = json.loads((closure/"summary.json").read_bytes())
    check(inputs["complete"] and summary["complete"] and summary["source"]==sha256(raw).hexdigest(),"archive")
    return dict(historical=[test_group(public,closure,row,inputs["captures"][row["game"]])
                            for row in summary["observations"]], semantic_tests=counterexamples())


if __name__=="__main__":
    print(json.dumps(main(Path(sys.argv[1])),indent=2))
