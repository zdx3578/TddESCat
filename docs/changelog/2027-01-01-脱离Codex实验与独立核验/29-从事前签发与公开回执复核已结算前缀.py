"""离线核对已付款的普通动作前缀，不向游戏、求解器或原验收目录写入。"""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


def check(ok, why):
    if not ok:
        raise ValueError(why)


def load(path):
    return json.loads(path.read_bytes())


def image(frame):
    check(frame and frame[0] and all(len(r) == len(frame[0]) for r in frame), "invalid grid")
    return bytes(x for row in frame for x in row)


def signed_blob(public, row, prior):
    """由公开事件取出原始回执，验证命令、哈希和前后顺序。"""
    ref = row["event"]
    code = row["command"]
    check(re.fullmatch(r"e-[0-9a-f]{16}-c[0-9]{9,}", ref) and ref.endswith("-" + code), "event identity")
    event = load(public / "events" / (ref + ".json"))
    check(
        event["completion"] == "confirmed"
        and event["command_ref"] == code
        and event["event_id"] == ref
        and event["before_ref"] == prior
        and event["sequence"] == int(code[1:]),
        "crossed event",
    )
    name = event["response_blob"]
    check(re.fullmatch("[0-9a-f]{64}", name), "invalid blob name")
    raw = (public / "blobs" / name).read_bytes()
    check(sha256(raw).hexdigest() == name, "modified blob")
    body = json.loads(raw)
    action = event["action"]
    issued = (action["id"], action.get("x", -1), action.get("y", -1))
    actual = body["action_input"]
    check(
        issued[0] == actual["id"]
        and (issued[0] != 6 or issued[1:] == (actual["data"]["x"], actual["data"]["y"])),
        "response command",
    )
    return issued, event.get("request_sha256"), image(body["frame"][-1]), body


def add_result(agg, before, answer, combined, after):
    hold = before == after
    base = answer == after
    ok = combined == after
    agg.update(
        n=1,
        hold=int(hold),
        base=int(base),
        combined=int(ok),
        added=int(ok and not hold),
        lost=int(hold and not ok),
        source_added=int(ok and not base),
        source_lost=int(base and not ok),
    )


def compare(nodes, payments, novel, answer, target, counts):
    """排除所有权重复和从回执反填的撤项答案。"""
    check(sum(n["owner"] for n in nodes) == int(bool(nodes)), "ambiguous owner")
    for n, p in zip(nodes, payments, strict=True):
        other = n["without"]["answer"]
        credit = n["owner"] and novel
        net = int(answer == target) - int(other == target)
        check(
            n["source"] == p["source"]
            and n["displaced"]["kind"] == p["displaced"]
            and credit == p["charged"]
            and (answer == target) == p["correct"]
            and (other == target) == p["alternate_correct"]
            and net == p["net"]
            and (answer == other) == p["same"],
            "unmatched intervention",
        )
        counts.update(
            comparisons=1,
            credited=int(credit),
            won=int(credit and net > 0),
            lost=int(credit and net < 0),
            same=int(credit and answer == other),
            both_wrong=int(credit and answer != other and net == 0),
        )


def prove(past, cmd, event, proposal):
    """同一分段、命令、程序和验证事件。每次使用都必须先有训练，再单独确认。"""
    version = proposal["source"]
    checked = proposal["validation"]
    roots = proposal["training"]
    check(roots and version and 0 < checked < event, "unverified program")
    payment = past[checked]
    check(
        payment["command"] == cmd and payment["confirmed"] == version and payment["novel"],
        "not independently checked",
    )
    steps = []
    for n, support in roots:
        check(
            0 < n < event
            and n in support
            and min(support) >= 0
            and max(support) <= n
            and past[n]["command"] == cmd
            and past[n]["generated"] == version,
            "invalid training",
        )
        if n < checked:
            check(past[n]["input"] != payment["input"], "training re-used to confirm")
            steps.append(past[n]["step"])
    check(steps, "missing prior training")
    return dict(command=cmd, rule=version, training_steps=steps, confirmation_step=payment["step"])


def scope():
    return {key: Counter() for key in ("all", "first", "repeated", "generation", "source")}


class PendingLine(Exception):
    """只能延后正在运行的最后一笔结算或随附五步汇总。"""


def ledger_row(stream, digest, kind, step, segment):
    raw = stream.readline()
    if not raw.endswith(b"\n"):
        raise PendingLine(kind)
    value = json.loads(raw)
    check(value["kind"] == kind and value["step"] == step and value["segment"] == segment, "ledger sequence")
    digest.update(raw)
    return value["record"]


def settle(report, past, key, step, offered, observed, target, first, fresh):
    inp, cmd = key
    actual = observed["status"]
    check(
        actual in ("right", "wrong")
        and cmd[0] != 7
        and observed["outcome"] == target
        and fresh == observed["novel"]
        and (inp != target) == bool(observed["changed"]),
        "endpoint",
    )
    answer = offered["answer"]
    rec = offered["recommendation"]
    src = observed["sources"]
    choice = rec["answer"]
    used = rec["use"]
    correct = answer == target
    check(
        (actual == "right") == correct
        and rec["without"] == answer
        and choice == (rec["candidate"] if used else answer)
        and used == src["use"]
        and (choice == target) == src["correct"]
        and correct == src["without"]
        and int(choice == target) - int(correct) == src["net"],
        "payment differs",
    )
    compare(
        offered.get("comparisons", []),
        observed.get("contributions", []),
        fresh,
        answer,
        target,
        report["generation"],
    )
    for k in ("all", "first" if first else "repeated"):
        add_result(report[k], inp, answer, choice, target)
    event = offered["event"]
    tested = rec["candidate"] is not None
    check(
        tested == ("candidate_right" in src)
        and (not tested or (rec["candidate"] == target) == src["candidate_right"]),
        "candidate",
    )
    if "validated" in src:
        check(
            fresh
            and tested
            and rec["candidate"] == target
            and not correct
            and not used
            and src["validated"] == rec["source"],
            "incorrect confirmation",
        )
    past[event] = dict(
        input=inp,
        step=step,
        command=cmd,
        generated=src.get("generated"),
        novel=fresh,
        confirmed=src.get("validated"),
    )
    report["source"].update(
        recorded=int("generated" in src),
        blocked=int("blocked" in src),
        defined=int("definition" in src),
        tested=int(tested),
        validated=int("validated" in src),
        used=int(used),
        right=int(used and choice == target),
        refuted=int("refuted" in src),
        first_used=int(used and first),
    )
    if used:
        path = prove(past, cmd, event, rec)
        path.update(
            use_step=step,
            first=first,
            correct=choice == target,
            net=src["net"],
            before=inp,
            answer=choice,
            without=answer,
            outcome=target,
        )
        report.setdefault("first_use", path)
        if first and src["net"] > 0:
            report.setdefault("first_gain", path)
        if first and src["net"] < 0:
            report.setdefault("first_loss", path)


def audit(game):
    folder = game / "public" / "method-observer"
    public = folder.parent
    clock = load(public / "play-clock.json")
    limit = clock["paid"]
    check(clock["seconds"] > 0 and clock["clock"] == "monotonic" and limit > 0, "no confirmed action")
    report = scope()
    digest = sha256()
    seen = set()
    completed = reviews = resets = isolated = peak = segment = deferred = 0
    sealed = clock["state"] == "closed"
    checked_digest = digest.hexdigest()
    ref = pending = duration_anchor = first_seen = after = None
    segment_seen, past = set(), {}
    last_ns = -1
    with (folder / "ledger.jsonl").open("rb") as ledger, (folder / "bindings.jsonl").open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            now = row["time_ns"]
            kind = row["kind"]
            check(now >= last_ns, "out-of-order timestamps")
            last_ns = now
            sequence = completed + int(kind != "reset")
            check(sequence == row["step"], "gap in signed records")
            if kind == "issue":
                check(pending is None and ref == row["predecessor"] and ref, "unpaid issue")
                try:
                    offer = ledger_row(ledger, digest, "issue", sequence, segment)
                except PendingLine as exc:
                    raise ValueError("absent durable issue") from exc
                check(
                    offer["before"] == sha256(after).hexdigest() and offer["event"] == len(past) + 1,
                    "wrong input",
                )
                pending = row
                if first_seen is None:
                    first_seen = now
            else:
                cmd, req, after, data = signed_blob(public, row, ref)
                ref = row["event"]
                peak = max(peak, data["levels_completed"])
                if kind == "reset":
                    check(pending is None and cmd[0] == 0, "illegal reset")
                    resets += 1
                    segment += 1
                    past.clear()
                    segment_seen.clear()
                else:
                    check(
                        kind == "receipt"
                        and pending
                        and row["command"] == pending["command"]
                        and pending["request"] == req
                        and tuple(offer["command"]) == cmd,
                        "different action",
                    )
                    completed += 1
                    if duration_anchor is None:
                        duration_anchor = now
                    try:
                        result = ledger_row(ledger, digest, kind, completed, segment)
                        check(offer["event"] == result["event"], "different event")
                        if completed % 5 == 0:
                            ledger_row(ledger, digest, "review", completed, segment)
                            reviews += 1
                    except PendingLine as exc:
                        # 每次签发先刷盘。最近的一笔付款可能尚在用户态缓冲中。
                        # 此时原始回执和签发摘要已经核对，方法表现须等待完整明细。
                        check(
                            completed == limit
                            and not sealed
                            and clock["issued"] == limit
                            and not (folder / "report.json").exists()
                            and load(public / "supervision.json")["state"] == "RUNNING",
                            "incomplete durable history",
                        )
                        deferred = 1
                        report["deferred"] = dict(
                            step=completed,
                            row=str(exc),
                            expected=row["transcript"],
                            issue=pending["transcript"],
                            event=ref,
                        )
                        pending = None
                        break
                    key = offer["before"], cmd
                    if result["status"] == "boundary":
                        isolated += 1
                        next_segment = True
                    else:
                        settle(
                            report,
                            past,
                            key,
                            completed,
                            offer,
                            result,
                            sha256(after).hexdigest(),
                            key not in seen,
                            key not in segment_seen,
                        )
                        segment_seen.add(key)
                        next_segment = False
                    seen.add(key)
                    if next_segment:
                        segment += 1
                        segment_seen.clear()
                        past.clear()
                    pending = None
            check(digest.hexdigest() == row["transcript"], "broken ledger prefix")
            if kind == "receipt":
                checked_digest = row["transcript"]
            if completed == limit:
                break
    check(
        completed == limit and not pending and limit == report["all"]["n"] + isolated + deferred,
        "missing confirmed receipt",
    )
    check(
        first_seen <= clock["start_ns"] <= duration_anchor
        and clock["deadline_ns"] - clock["start_ns"] == clock["seconds"] * 10**9,
        "clock not anchored at first dispatch",
    )
    check(clock["last_admitted_ns"] < clock["deadline_ns"], "late decision")
    report.update(
        paid=limit,
        audited=limit - deferred,
        waiting=deferred,
        resets_in_prefix=resets,
        boundaries=isolated,
        reviewed_windows=reviews,
        tail_size=(limit - deferred) % 5,
        transcript=checked_digest,
        last_response=ref,
        peak_levels=peak,
        last_state=data["state"],
        clock_state=clock["state"],
        seconds=clock["seconds"],
        closed=sealed,
        start_ns=clock["start_ns"],
        deadline_ns=clock["deadline_ns"],
        seconds_through_last_receipt=(last_ns - clock["start_ns"]) / 1e9,
    )
    if sealed:
        check(
            "stop_ns" in clock and clock["stop_ns"] >= last_ns and clock["issued"] == completed,
            "stop before receipt",
        )
        report.update(
            stop_ns=clock["stop_ns"],
            stop=clock["reason"],
            overrun_seconds=max(0, clock["stop_ns"] - clock["deadline_ns"]) / 1e9,
        )
    # 末笔普通动作之后可能还有 RESET。只对照普通动作计数，原验收再核所有事件及尾窗。
    if sealed and (game / "grade" / "method-audit.json").exists():
        close = load(folder / "report.json")
        check(
            close["transcript"] == report["transcript"]
            and close["authority"] is False
            and close["prospective"] is True,
            "different close",
        )
        expected = close["counts"]
        subtotal = report["all"]
        check(
            all(
                expected.get(field, 0) == v
                for field, v in dict(
                    commands=limit,
                    aligned=subtotal["n"],
                    combined_correct=subtotal["combined"],
                    correct=subtotal["base"],
                    source_use=report["source"]["used"],
                    credited=report["generation"]["credited"],
                    source_gained=subtotal["source_added"],
                    source_lost=subtotal["source_lost"],
                    gained=report["generation"]["won"],
                    sacrificed=report["generation"]["lost"],
                ).items()
            ),
            "disagrees with native review",
        )
        report["method_close_matched"] = True
    return report


def campaign(root):
    if (root / "public").is_dir():
        return {root.name: audit(root)}
    launch = load(root / "manifest.json")
    games = launch["game_ids"]
    check(
        launch["workers"] == len(set(games)) == len(games) == 25
        and launch["wall_clock_budget_seconds"] == 86400
        and not launch["shared_evidence"]
        and not launch["method_authority"],
        "wrong campaign",
    )
    cases, pending = {}, []
    totals = scope()
    for name in games:
        game = root / name
        clock = game / "public" / "play-clock.json"
        if not clock.exists() or not load(clock).get("paid"):
            pending.append(name)
            continue
        result = audit(game)
        check(
            result["seconds"] == 86400
            and load(game / "public" / "supervision.json")["implementation_commit"] == launch["commit"],
            "wrong case",
        )
        cases[name] = result
        for k in totals:
            totals[k].update(result[k])
    return dict(
        commit=launch["commit"],
        scope="confirmed_prefix_only",
        totals=totals,
        pending=pending,
        paid=sum(r["paid"] for r in cases.values()),
        audited=sum(r["audited"] for r in cases.values()),
        waiting=sum(r["waiting"] for r in cases.values()),
        games=cases,
    )


def history(project, research):
    """开发档案重放。需要在冻结实施根目录运行，先设定 PYTHONPATH。"""
    from scripts.v22_meta_session import Session
    from scripts.v22_meta_native import native
    from tests.bench.v21_unseen_protocol import RESET
    from tests.bench.v22_failure_teaching import games, records
    from io import BytesIO

    catalog = load(Path("tests/bench/v22_relation_inputs.json"))
    seen = set()
    report = scope()
    nreset = isolated = 0

    class Paired:
        def factor(self, inputs, outputs):
            primary = front.factor(inputs, outputs)
            secondary = back.factor(inputs, outputs)
            check(primary == secondary, "native result disagreement")
            return primary

    gate = Paired()
    with native(Path(project).resolve()) as front, native(Path(research).resolve()) as back:
        signed = sha256()
        for batch, game, name, stream in records(catalog, Path.cwd(), games(catalog)):
            output = BytesIO()
            observer = Session(gate, output, live=False)
            after = shape = None
            past, local_inputs = {}, set()
            for action in stream:
                cmd = action.command
                output.seek(0)
                output.truncate()
                if cmd != RESET:
                    check(after is not None and shape is not None, "uninitialised episode")
                    observer.issue(cmd, shape, after)
                    offer = json.loads(output.getvalue())["record"]
                pay = next(stream)
                shape = (pay.height, pay.width)
                after = pay.image
                if cmd == RESET:
                    observer.start(shape, after)
                    nreset += 1
                    past = {}
                    local_inputs = set()
                    continue
                size = pay.height * pay.width
                windows = tuple(pay.pixels[i : i + size] for i in range(0, len(pay.pixels), size))
                observer.settle(cmd, pay.aligned, shape, windows if pay.aligned else (after,))
                key = offer["before"], cmd
                observed = json.loads(output.getvalue().splitlines()[1])["record"]
                if pay.aligned:
                    settle(
                        report,
                        past,
                        key,
                        action.step,
                        offer,
                        observed,
                        sha256(after).hexdigest(),
                        key not in seen,
                        key not in local_inputs,
                    )
                    local_inputs.add(key)
                else:
                    past = {}
                    local_inputs = set()
                    isolated += 1
                seen.add(key)
                signed.update(output.getvalue())
            observer.report()
        check(tuple(front.cache.items()) == tuple(back.cache.items()), "native sequence disagreement")
        fixtures = [[k[0], k[1], v] for k, v in front.cache.items()]
        report.update(
            resets=nreset,
            isolated=isolated,
            native=front.report(),
            other=back.report(),
            shared_tables=fixtures,
            signed=signed.hexdigest(),
        )
    return report


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--history":
        result = history(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 2:
        result = campaign(Path(sys.argv[1]))
    else:
        raise SystemExit("usage: CHECKER ROOT | CHECKER --history GAP_PROJECT GAP_RESEARCH")
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
