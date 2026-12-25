"""Independent post-execution preimages for the original registered control questions."""

from collections import Counter, defaultdict
from pathlib import Path
import argparse
import gzip
import subprocess
import time

from tests.bench.v21_control_protocol import canonical, digest, eligible, endpoint, require, save
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_review import read, verified_game


def alternatives(before, commands):
    """Count the full public one-step domain, without enumerating click coordinates."""
    ordinary = set(before.menu) & {1, 2, 3, 4, 5, 6}
    count = len(ordinary - {6})
    if 6 in ordinary:
        count += min(64, before.width) * min(64, before.height)
    return count - len(commands)


def physical(item, signed, results):
    """Evaluate against all original commitments. A boundary is never a miss or a hit."""
    if not item.comparable:
        return None
    n = len(item.target)
    covered = set()
    stats = []
    for i, c in enumerate(item.commands):
        out = results[c]
        require(out["status"] == "ok", "untested command in the original menu")
        observed = out["receipt"]
        if not eligible(item.before, c, observed):
            continue
        record = signed.forecasts[c]
        exact = record.status != "unknown" and endpoint(item.before, observed) == record.edits
        hits = {k for k, (x, y, _, value) in enumerate(item.target)
                if observed.image[y * observed.width + x] == value}
        if c != item.baseline:
            covered.update(hits)
        stats.append((i, n, len(hits), int(exact)))
    require(alternatives(item.before, item.commands) >= 0, "more candidates than legal commands")
    absent = sorted((set(item.before.menu) & {1, 2, 3, 4, 5}) - {c[0] for c in item.commands})
    return dict(game=item.capture, step=item.step, commands=item.commands, target=n,
                rival=item.commands.index(item.baseline), selected=item.commands.index(signed.selected),
                original=item.commands.index(item.action), total_untried=alternatives(item.before, item.commands),
                absent=absent, undisplayed=n-len(covered), known=stats)


def native(records, gap, roots, log):
    """Share only equal outcome readings. Keep every command in its own input fiber."""
    script = Path(__file__).with_suffix(".g")
    call = [str(gap), "-l", roots, "-b", "-q", "-r", "-A", "-m", "128m", "-o", "768m",
            "-K", "1536m", "--quitonbreak", "--alwaystrace", str(script)]
    tasks = []
    rows = []
    for group in records.values():
        table = [(n, hits, exact) for r in group for i, n, hits, exact in r["known"]]
        if table:
            tasks.append(table)
            rows.append(" ".join(str(k) for r in table for k in r))
    started = time.monotonic_ns()
    with log.open("xb") as errors:
        proc = subprocess.run(call, input="\n".join([*rows, "end", ""]), stdout=subprocess.PIPE,
                              stderr=errors, text=True, check=True)
    lines = proc.stdout.splitlines()
    require(lines and lines[0].startswith("native "), "missing CAP runtime")
    for line, table in zip(lines[1:], tasks, strict=True):
        expected = "".join(str(int(n == hits) + 2 * int(not hits) + 4 * int(n == hits and exact))
                           for n, hits, exact in table)
        require(line == expected, "native preimage disagrees with public outcomes")
    return dict(runtime=lines[0], requests=len(tasks), commands=sum(map(len, tasks)),
                compressed=sum(len(set(t)) for t in tasks), elapsed_ns=time.monotonic_ns()-started,
                driver=digest(script), queries=[len(t) for t in tasks])


def diagnose(row):
    total = row["target"]
    hits = {i: h for i, n, h, exact in row["known"]}
    require(row["rival"] in hits and row["original"] in hits, "unverified reference")
    blocked = bool(hits[row["rival"]])
    joint = [i for i, n, h, exact in row["known"] if i != row["rival"] and h == total and exact]
    possible = [i for i, h in hits.items() if i != row["rival"] and h == total]
    reason = ("shared" if blocked else "selected" if row["selected"] in possible else
              "unused" if possible else "missing_site" if row["undisplayed"] else "no_common_command")
    escape = not blocked and not possible and row["total_untried"] > 0
    result = Counter(groups=1, strict=int(not blocked and row["selected"] in possible),
                     attainable=int(not blocked and bool(possible)), blocked=int(blocked),
                     reached=int(row["selected"] in possible), chosen_joint=int(not blocked and row["selected"] in joint),
                     joint=int(not blocked and bool(joint)), possibly_extend=int(escape),
                     menu_exhausted=int(not blocked and not possible and not escape),
                     missing_simple=int(escape and bool(row["absent"])),
                     missing_click=int(escape and row["total_untried"] > len(row["absent"])),
                     omitted_commands=row["total_untried"] if escape else 0,
                     boundaries=len(row["commands"])-len(hits), omitted_sites=row["undisplayed"])
    result[reason] += 1
    return dict(reason=reason, complete=possible, joint=joint, blocked=blocked, counts=result)

def investigate(args):
    registration = verify(args.root, args.seal, args.joint)
    report = read(args.audit / "control.json")
    require(report["seal"] == args.seal and report["complete"] and report["reference_reproduced"] and
            report["mode"] == registration["mode"] == "replay-all", "requires all physical commands")
    args.output.mkdir(parents=True, exist_ok=False)
    cases = defaultdict(list)
    total = Counter()
    by_game, by_action = defaultdict(Counter), defaultdict(Counter)
    def visit(item, signed, results, plan_stamp):
        r = physical(item, signed, results)
        if r is not None:
            r["plan"] = plan_stamp
            cases[item.capture].append(r)
    for game in registration["games"]:
        frames, plan = open_game(args.root, registration, args.joint, game)
        catalog = args.root / "games" / game
        pointer = read(catalog / "complete.json")
        require(Path(pointer["attempt"]).name == pointer["attempt"] and
                pointer == report["games"][game], "unverified attempt")
        entry = verified_game(catalog / pointer["attempt"], game, args.seal, frames, plan, visit)
        require(canonical(entry) == canonical(pointer), "physical source changed")
    cap = native(cases, args.gap, args.gap_root, args.output / "gap.log")
    target = args.output / "membership.jsonl.gz"
    with gzip.open(target, "xb") as stream:
        for game, records in cases.items():
            for r in records:
                verdict = diagnose(r)
                stream.write(canonical(dict(**r, **verdict)) + b"\n")
                for c in (total, by_game[game], by_action[r["commands"][r["original"]][0]]):
                    c.update(verdict["counts"])
    expected = report["measured"]["totals"]
    for key, audit in [("groups", "fixed"), ("strict", "fixed_strict"), ("attainable", "fixed_diag_strict"),
                       ("chosen_joint", "fixed_joint"), ("joint", "fixed_diag_joint")]:
        require(total[key] == expected[audit], "different physical preimage " + key)
    require(total["attainable"] + total["blocked"] + total["possibly_extend"] + total["menu_exhausted"]
            == total["groups"], "lost difficulty group")
    total["full_domain_upper"] = total["attainable"] + total["possibly_extend"]
    save(args.output / "preimages.json", dict(seal=args.seal, totals=total, cap=cap, ledger=digest(target),
                                             by_game=by_game, by_action=by_action))
    print(total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("seal")
    for field in ("joint", "audit", "output", "gap"):
        parser.add_argument(field, type=Path)
    parser.add_argument("gap_root")
    investigate(parser.parse_args())
