"""只读公开历史的相邻端点投影消融，重建局部作用，固定原命令，不接管选令。"""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations
import json
from pathlib import Path
import sys

def changes(before, after, width):
    return {(index % width, index // width, old, new)
            for index, (old, new) in enumerate(zip(before, after, strict=True)) if old != new}

def apply(edit, operation):
    field, value = operation
    if field < 0:
        return edit
    result = list(edit)
    result[field] = edit[field] + value if field < 2 else value
    return tuple(result)

def signatures(previous, current):
    # AdjacentEffects.compare_changes 的独立端点实现。按双方唯一最大支持选边。
    same = previous & current
    left, right = previous - same, current - same
    candidates = defaultdict(list)
    if left and right:
        for field in range(4):
            index = defaultdict(list)
            for edit in right:
                index[edit[:field]+edit[field+1:]].append(edit[field])
            for source in left:
                for target in index.get(source[:field]+source[field+1:], ()):
                    amount = target - source[field] if field < 2 else target
                    candidates[(field, amount)].append(source)
    incoming, outgoing = {}, {}
    def offer(book, key, count):
        prior = abs(book.get(key, 0))
        if count >= prior:
            book[key] = -count if count == prior else count
    for operation, rows in candidates.items():
        for source in rows:
            offer(outgoing, source, len(rows))
            offer(incoming, apply(source, operation), len(rows))
    groups = {}
    if same:
        groups[(-1, 0)] = same
    for operation, rows in candidates.items():
        selected = {edit for edit in rows if outgoing[edit] == len(rows)
                    and incoming[apply(edit, operation)] == len(rows)}
        if selected:
            groups[operation] = selected
    results = {}
    for operation, rows in groups.items():
        guard = tuple(-1 if column == operation[0] and column < 2 or len(set(values)) > 1
                      else values[0] for column, values in enumerate(zip(*rows)))
        results[(operation, guard)] = len(rows)
    return results

def projections(context):
    active = [position for position, item in enumerate(context) if item >= 0]
    for depth in range(3):
        for fields in combinations(active, depth):
            scope = tuple(-2 if index in fields else item for index, item in enumerate(context))
            yield fields, scope, tuple(context[index] for index in fields)

def learn(book, context, rules):
    for fields, scope, values in projections(context):
        for rule in rules:
            book[scope][rule].add(values)

def diverse(values, depth):
    return all(len({sample[column] for sample in values}) >= 2 for column in range(depth))

def rectangle(values):
    rows = defaultdict(set)
    for first, second in values:
        rows[first].add(second)
    return any(len(left & right) >= 2 for left, right in combinations(rows.values(), 2))

def issue(book, history, context, previous, screen, width):
    covered = set()
    by_target = defaultdict(set)
    for fields, scope, current in projections(context):
        for rule, samples in book.get(scope, {}).items():
            depth = len(fields)
            if not diverse(samples, depth):
                continue
            operation, guard = rule
            for source in previous:
                if any(expected >= 0 and expected != actual
                       for expected, actual in zip(guard, source)):
                    continue
                proposal = apply(source, operation)
                column, row, old, new = proposal
                if not (0 <= column < width and 0 <= row < len(screen)//width
                        and old != new and screen[row*width+column] == old):
                    continue
                if depth < 2:
                    covered.add(proposal[:2])
                else:
                    identity = (scope, rule)
                    by_target[proposal].add((identity, rectangle(samples), fields))
    # 比较原始可提出的范围，不加载旧代码的撤证及控制权。
    # 任何零层或一层已提议的位置均不计为新机会，即使旧提议有冲突。
    alternatives = Counter(edit[:2] for edit in by_target if edit[:2] not in covered)
    unique = {edit: sources for edit, sources in by_target.items()
              if alternatives[edit[:2]] == 1}
    pools = {'two': set(unique), 'rectangle': set(), 'tested': set()}
    masks = {}
    for edit, sources in unique.items():
        if any(squared for _, squared, _ in sources):
            pools['rectangle'].add(edit)
        if any(history.get(identity) == 'correct' for identity, _, _ in sources):
            pools['tested'].add(edit)
            choices = {fields for identity,_,fields in sources if history.get(identity)=='correct'}
            masks[edit] = tuple(sorted(choices))
    return pools, unique, sum(count>1 for count in alternatives.values()), masks

def evaluate(history, frozen, truth, scores, mode, breakdown):
    pools, unique, disputed, masks = frozen
    names = ('previous_kind','previous_column','previous_row','current_kind','current_column','current_row')
    for edit, variants in masks.items():
        label = '|'.join('+'.join(names[field] for field in fields) for fields in variants)
        breakdown[label].update(writes=1,hits=int(edit in truth),wrong=int(edit not in truth))
    claims = defaultdict(set)
    for edit, sources in unique.items():
        for identity, squared, fields in sources:
            claims[identity].add(edit)
    for identity, writes in claims.items():
        if writes - truth:
            history[identity] = 'refuted'
        elif identity not in history:
            history[identity] = 'correct'
    for arm, writes in pools.items():
        for key in ['all', mode]:
            group = scores[arm][key]
            group.update(steps=1, proposed_steps=int(bool(writes)),
                         writes=len(writes), hits=len(writes & truth), wrong=len(writes-truth),
                         clean=int(bool(writes) and writes <= truth),
                         dirty=int(bool(writes-truth)), exact_nonempty=int(bool(writes) and writes==truth),
                         false_empty=int(bool(writes) and not truth))
    return disputed

def examine(path, events, Issue, scores, breakdown):
    book, history = defaultdict(lambda: defaultdict(set)), {}
    prior = previous = command = frozen = None
    counts = Counter()
    def clear():
        book.clear()
        history.clear()
    for item in events(path):
        if isinstance(item, Issue):
            frozen = None
            current = item.command
            if current[0]:
                counts['commands'] += 1
            if 1 <= current[0] <= 6 and previous is not None:
                context = command+current
                frozen = issue(book, history, context, previous, prior.image, prior.width)
            continue
        if not item.aligned:
            clear()
            previous = None
        else:
            counts['continuous'] += 1
            truth = changes(prior.image, item.image, item.width)
            if frozen is not None:
                counts['pairs'] += 1
                mode = 'with_click' if 6 in (current[0], command[0]) else 'without_click'
                counts['disputes'] += evaluate(history, frozen, truth, scores, mode, breakdown)
                rules = signatures(previous, truth)
                counts['learned'] += len(rules)
                learn(book, context, rules)
            previous, command = truth, current
        prior = item
    return counts

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('implementation', type=Path)
    parser.add_argument('--batch', choices=['first','second','third','joint'], default='third')
    args = parser.parse_args()
    sys.path.insert(0, str(args.implementation.resolve()))
    from tests.bench.v21_unseen_protocol import events, Issue, development
    paths = sorted(development(args.implementation,args.batch).glob("*.jsonl.gz"))
    if len(paths) != 25:
        raise ValueError("必须提供完整的同批 25 份公开轨迹")
    counts = Counter()
    scores = defaultdict(lambda: defaultdict(Counter))
    breakdown = defaultdict(Counter)
    digests = {}
    for path in paths:
        result = examine(path, events, Issue, scores, breakdown)
        if result["commands"] != 300:
            raise ValueError("动作分母改变")
        counts.update(result)
        digests[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    for group in scores.values():
        if group['all']['steps'] != counts['pairs']:
            raise ValueError("丢失连续动作对")
    assert sum(item["writes"] for item in breakdown.values()) == scores["tested"]["all"]["writes"]
    print(json.dumps(dict(batch=args.batch, counts=counts, scores=scores, hashes=digests, tested_masks=breakdown),
                     sort_keys=True, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
