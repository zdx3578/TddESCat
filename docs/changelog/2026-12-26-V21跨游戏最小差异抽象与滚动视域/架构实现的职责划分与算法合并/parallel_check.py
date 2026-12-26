"""汇总已归档的两批实发，验证成员版源码摘要。无模拟器，无动作派发。"""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def aggregate(summary_path, source, runner, driver, config):
    data = json.loads(summary_path.read_bytes())
    assert data['complete'] is True and data['mode'] == 'live'
    assert len(data['by_game']) == 25
    routes = Counter()
    totals = Counter()
    counters = Counter()
    for game in data['by_game'].values():
        assert game['counts']['commands'] == 50
        routes.update(game['routes'])
        totals.update(game['counts'])
        counters.update(game['counters'])
    assert totals == Counter(data['counts'])
    assert counters == Counter(data['counters'])
    assert sum(routes.values()) == totals['commands']
    by_action = Counter()
    for values in data['actions'].values():
        by_action.update(values)
    assert {key: value for key, value in totals.items() if key != "resets"} == dict(by_action)
    identity = data['identity']
    for name, path in (('runner', runner), ('driver', driver), ('config', config)):
        assert digest(path) == identity[name], name
    if 'implementation' in identity:
        implementation = {path.name:digest(path) for path in sorted(source.iterdir())
                          if path.suffix in ('.jl', '.g')}
        assert implementation == identity['implementation']
    return dict(summary_sha256=digest(summary_path), checked_sources=len(identity.get('implementation',{})),
                routes=routes, counts=totals, counters=counters,
                changes={key: value.get('lift_decisions',0) for key, value in data['actions'].items()})


def pairs(counts):
    return sum(count * (count-1)//2 for count in counts.values())


def separated(rows):
    """在同一输入类中统计能拆开的异答对，四项容斥避免物化两两配对。"""
    by_answer = Counter(answer for _,answer in rows)
    by_read = Counter(read for read,_ in rows)
    joint = Counter(rows)
    return (len(rows)*(len(rows)-1)//2 - pairs(by_answer) - pairs(by_read) + pairs(joint))


def check_formula():
    tested = 0
    for size in range(1, 7):
        for rows in product(list(product(range(2), repeat=2)),repeat=size):
            distinct=sum(before[0]!=after[0] and before[1]!=after[1]
                         for before,after in combinations(rows,2))
            assert separated(rows)==distinct
            tested+=1
    # 同一已有输入类。首对同屏异答，无单格可分，第三行仍可被分开。
    rows = [(0,0),(0,1),(1,1)]
    assert rows[0][0]==rows[1][0] and separated(rows)==1
    return dict(exhaustive_binary_tables=tested, first_pair_can_split=False,
                other_separable_pairs=separated(rows))


def summarize(full,members,source,runner,driver,config,old_runner,old_driver):
    return {'full':aggregate(full, source, old_runner, old_driver, config),
            'members':aggregate(members, source, runner, driver, config),
            'conflict_gain':check_formula()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parallel",type=Path,help="递归商分支的成员版快照")
    parser.add_argument("earlier",type=Path,help="该分支首版快照")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("验证需要打开 Python 断言")
    evidence = args.parallel / "docs/changelog/2026-12-26-V21共同程序与参照系/多维偏序递归商算子实发/evidence"
    runner,driver = 'tests/bench/v21_quotient_live.py','tests/bench/v21_quotient_driver.jl'
    result = summarize(evidence/'full/summary.json',evidence/'members/summary.json',
                       args.parallel/'julia/TddESCat/src',args.parallel/runner,args.parallel/driver,
                       args.parallel/'config/v21_common_public25.quotient.toml',args.earlier/runner,args.earlier/driver)
    print(json.dumps(result,indent=2,ensure_ascii=False))
