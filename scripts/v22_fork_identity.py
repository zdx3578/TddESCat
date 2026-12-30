"""封存干预的附加只读复核。调用 analyze(intervention_dir)。

沿用原验收重建的角色和完整命令。这里额外核对原局身份、物理两臂之间
的独立性和逐局 HTTP 时序。保留原有生成路线声明的同前缀同令复用。
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v21_capture_identity import file_digest
from scripts.v22_chain_review import fields, read
from scripts.v22_forks import route
from scripts.v22_operational import action, digest, require

SIDES = ("selected", "alternative")
FAMILIES = ("legacy", "generated", "search")


def _tag(known, role, value):
    require(type(value) is str and value, "missing arm identity")
    key = role, sha256(value.encode()).hexdigest()
    require(key not in known, "reused or duplicate "+role)
    known.add(key)


def _source_ids(public, game, issued):
    """同一次运行中的 RESET 可延用原身份。仅合并这次运行自己的重复读取。"""
    cards, guids, missing = set(), set(), set()
    chain = sha256()
    records = sorted((public/"commands").glob("*.json"))
    for path in records:
        data = read_public_file(public, "commands/"+path.name)[0]
        chain.update(sha256(data).digest())
        cmd = json.loads(data, object_pairs_hook=fields)
        require(path.stem == cmd["command_id"], "wrong source command")
        if cmd["completion"] != "confirmed":
            continue
        kind = cmd["kind"]
        require(cmd["http_status"] == 200 and sha256(cmd["request_body"].encode()).hexdigest()
                == cmd["request_sha256"], "changed source request")
        arguments = json.loads(cmd["request_body"], object_pairs_hook=fields)
        if arguments.get("card_id"):
            cards.add(arguments["card_id"])
        guids.update(v for v in (cmd.get("expected_guid"), arguments.get("guid")) if v)
        if not cmd.get("response_blob"):
            missing.add("response")
            continue
        try:
            reply = json.loads(public_blob(public, cmd["response_blob"]), object_pairs_hook=fields)
        except FileNotFoundError:
            missing.add("response")
            continue
        if kind in ("open_scorecard", "close_scorecard"):
            if reply.get("card_id"):
                cards.add(reply["card_id"])
            else:
                missing.add("card")
        else:
            require(kind in ("reset", "action") and reply["game_id"] == game, "crossed original game")
            guid = reply.get("guid")
            if guid:
                guids.add(guid)
                require(cmd.get("expected_guid") in (guid, None) and arguments.get("guid") in (guid, None),
                        "changed original guid")
            else:
                missing.add("guid")
    if (not issued or type(issued.get("commands")) is not int or not issued.get("command_chain")
            or len(records) < issued["commands"]):
        missing.add("commands")
    else:
        require(len(records) == issued["commands"] and chain.hexdigest() == issued["command_chain"],
                "changed original command chain")
    for role, tokens in (("card", cards), ("guid", guids)):
        require(len(tokens) <= 1, "different "+role+" within one source attempt")
        if not tokens:
            missing.add(role)
    return cards, guids, sorted(missing)


def _census(source, parent, plan):
    """用阶段摘要钉住原局的逐次命令链，防止只替换单局状态与对应原件。"""
    stamp = parent.get("summary", {}).get("collection_evidence")
    if not stamp:
        return None
    try:
        _, reports = read(source, "checks/collection-evidence.json", stamp)
    except FileNotFoundError:
        return None
    require(reports["status"] == "verified", "unverified source identity")
    pins = {}
    for issued in reports["attempts"]:
        pin = issued["pin"]
        key = pin["game"], pin["name"]
        require(pin["name"] == issued["attempt"] and pin["commit"] == plan["commit"] and key not in pins,
                "mismatched or duplicate attempt")
        pins[key] = issued
    return pins


def _origins(source, parent, plan, known, counts):
    pins = _census(source, parent, plan)
    missing = [] if pins is not None else [dict(missing=["collection_evidence"])]
    for job in plan["attempts"]:
        game = job["game"]
        public = source/"captures"/game/game
        locations = {"initial": public/"public", "transport-retry": public/"transport-retry/public"}
        require(job["public"] in map(str, locations.values()), "external original attempt")
        try:
            row = json.loads(read_public_file(source, f"checks/{game}/status.json")[0], object_pairs_hook=fields)
        except FileNotFoundError:
            row = None
        if row and (row.get("original") or {}).get("attempts"):
            original = row["original"]
            selected = original["selected"]
            attempts = {a["attempt"]: a for a in original["attempts"]}
            require(row["game"] == game and row["status"] == "audited" and selected in locations
                    and row["public"] == job["public"] == str(locations[selected])
                    and list(attempts) == list(locations)[:1+int(selected == "transport-retry")]
                    and all(a["selected"] is (name == selected) for name, a in attempts.items())
                    and len(attempts) == len(original["attempts"]), "wrong source selection")
        else:
            missing.append(dict(game=game, missing=["origin"]))
            attempts = {k: None for k, p in locations.items()
                        if p.is_dir() or str(p) == job["public"] or (pins is not None and (game, k) in pins)}
        for name, path in locations.items():
            if name not in attempts:
                require(not path.exists(), "unreported original attempt")
                continue
            require(path.resolve() == path, "linked original attempt")
            issued = attempts[name]
            if pins is not None:
                pinned = pins.pop((game, name), None)
                require(pinned is not None and (issued is None or all(pinned[k] == v for k, v in issued.items())),
                        "attempt differs from sealed source")
                issued = pinned
            cards, guids, absent = _source_ids(path, game, issued)
            for role, tokens in (("card", cards), ("guid", guids)):
                for value in tokens:
                    _tag(known, role, value)
                    counts["original_"+role] += 1
            if absent:
                missing.append(dict(game=game, attempt=name, missing=absent))
            counts["attempts"] += 1
    require(not pins, "unreported sealed source attempt")
    return missing


def _wire(path, stamp, evidence, game, command, prior, end, known):
    """每款游戏内按原构建的串行派发顺序核验，允许不同游戏同时运行。"""
    require(path.resolve(strict=True) == path, "linked fork wire")
    count = 0
    card = guid = final = None
    closed = False
    with gzip.open(path, "rb") as stream:
        for line in stream:
            request = json.loads(line, object_pairs_hook=fields)
            data = stream.readline()
            require(data and not closed, "truncated or continued arm exchange")
            receipt = json.loads(data, object_pairs_hook=fields)
            start, finish = request.get("started_ns"), receipt.get("received_ns")
            require(type(start) is type(finish) is int and prior < start < finish < end,
                    "missing, reversed or out-of-stage arm clock")
            prior = finish
            require(request["seal"] == stamp and receipt["status"] == 200
                    and receipt["sha256"] == sha256(receipt["body"].encode()).hexdigest(),
                    "detached or altered fork exchange")
            reply = json.loads(receipt["body"], object_pairs_hook=fields)
            actual = request["path"], request["request"]
            if count == 0:
                require(actual == ("/api/scorecard/open", {}), "missing scorecard opening")
                card = reply.get("card_id")
                _tag(known, "card", card)
            elif request["path"] == "/api/scorecard/close":
                require(guid and request["request"] == {"card_id": card} and reply.get("card_id") == card,
                        "different closing scorecard")
                closed = True
            else:
                echo = reply["action_input"]
                cmd = action(dict(echo["data"], id=echo["id"]))
                require(reply["game_id"] == game and digest(actual) == digest(route(game, card, guid, cmd))
                        and all(type(v) is int for v in cmd), "wrong game or complete command")
                if guid is None:
                    require(cmd == (0, -1, -1), "missing arm reset")
                    guid = reply.get("guid")
                    _tag(known, "guid", guid)
                require(guid == reply["guid"], "changed arm guid")
                final = cmd
            count += 1
    require(closed and count == evidence["verified"]+3 and evidence["guid"] == guid and evidence["card"] == card
            and evidence["status"] in ("aligned", "boundary", "divergent")
            and (evidence["status"] == "divergent" or final == tuple(command))
            and file_digest(path) == evidence["sha256"], "changed physical arm or role")
    return prior, count


def _schedule(root, job, family, legacy, counts):
    game = job["game"]
    directory = root/game/("" if family == "legacy" else family)
    if family != "legacy" and family not in job:
        require(not directory.exists(), "unregistered fork family")
        return
    search = family == "search"
    stamp, plan = read(directory, "schedule.json" if search else "scheduled.json")
    _, report = read(directory, "summary.json")
    require(report["game"] == game and report["seal"] == stamp, "wrong game schedule")
    if search:
        require(plan == dict(game=game, plans=job["search"]), "changed search plan")
        counts["search_planned"] += len(plan["plans"])
        plan = [q for q in plan["plans"] if q["excluded"] is None]
        records = report["cases"]
    elif family == "generated":
        require([t["plan"] for t in plan] == job["generated"] and
                report["legacy"] == file_digest(root/game/"scheduled.json"), "changed generated plan")
        records = report["receipts"]
    else:
        submitted = Counter(digest(p) for p in job["plans"] if not p["excluded"])
        require(submitted == Counter(digest(p) for group in plan for p in group["tasks"])
                and all(group["game"] == game and group["tasks"] and
                        all(p[k] == group[k] for p in group["tasks"] for k in ("step", "prefix", *SIDES))
                        for group in plan), "changed legacy plan or command")
        records = report["arms"]
    require(len(plan) == len(records), "unreported fork identity")
    names = set()
    for i, (task, record) in enumerate(zip(plan, records, strict=True)):
        if search:
            require(task["binding"] == record["binding"] and task["step"] == record["step"], "crossed search binding")
        else:
            require(record["index"] == i, "misplaced physical arm")
        if family == "legacy":
            labels = record["evidence"]
            legacy.append((task, labels))
        else:
            labels = record["arms"]
        if family == "generated":
            slot, task = task["reuse"], dict(task["plan"], index=task["index"])
            require(slot == record["reuse"], "undeclared reuse")
            if slot is not None:
                require(type(slot) is int and 0 <= slot < len(legacy), "unknown reused arm")
                old, arms = legacy[slot]
                require(labels == arms and all(task[k] == old[k] for k in ("index", "prefix", *SIDES)),
                        "reused fork from different prefix or command")
                counts["shared_pairs"] += 1
                continue
        require(set(labels) == set(SIDES), "incomplete arm roles")
        name = str(i)+".jsonl.gz"
        names.add(name)
        for side in SIDES:
            yield directory/side/name, stamp, labels[side], task[side]
    for side in SIDES:
        require({p.name for p in (directory/side).glob("*.jsonl.gz")} == names, "extra or missing fork wire")


def analyze(root):
    """在原分叉审计之外核验证据。缺少原局身份返回 unknown，冲突或缺臂拒绝。"""
    root = Path(root).resolve(strict=True)
    stamp, status = read(root, "status.json")
    require(status["complete"] is True and status["stage"] == "intervention", "intervention not sealed")
    _, manifest = read(root, "manifest.json", status["manifest"])
    summary = status["summary"]
    require(read(root, "summary.json")[1] == summary, "changed intervention summary")
    schedule, plan = read(root, "schedule.json", summary["schedule"])
    source, jobs = Path(summary["source"]), plan["attempts"]
    require(source.is_absolute() and source.resolve(strict=True) == source and str(source) == plan["source"],
            "changed intervention source")
    original_stamp, parent = read(source, "status.json")
    _, baseline = read(source, "manifest.json", parent["manifest"])
    games = manifest["games"]
    require(manifest["stage"] == status["stage"] and manifest["verifier"]["dirty"] is False
            and parent["stage"] == baseline["stage"] == "public50" and parent["complete"] is True
            and plan["commit"] == manifest["verifier"]["commit"] == summary["public_commit"]
            == baseline["launch"]["commit"] and baseline["launch"]["budget"] == 50
            and games == baseline["launch"]["games"] == [job["game"] for job in jobs]
            and len(set(games)) == len(games) == summary["trials"] == 25
            and all(re.fullmatch("[a-zA-Z0-9_-]+", game) for game in games), "crossed fork source")
    start, end = status["started_ns"], status["ended_ns"]
    require(type(start) is type(end) is type(parent["started_ns"]) is type(parent["ended_ns"]) is int
            and 0 < parent["started_ns"] < parent["ended_ns"] < start < end,
            "overlapping source or intervention times")
    counts = Counter(games=len(games), attempts=0, original_card=0, original_guid=0, physical_arms=0,
                     exchanges=0, shared_pairs=0, legacy_arms=0, generated_arms=0, search_arms=0, search_planned=0)
    known = set()
    missing = _origins(source, parent, plan, known, counts)
    for job in jobs:
        prior = start
        legacy = []
        for family in FAMILIES:
            for path, seal, evidence, command in _schedule(root, job, family, legacy, counts):
                prior, n = _wire(path, seal, evidence, job["game"], command, prior, end, known)
                counts.update({family+"_arms": 1}, physical_arms=1, exchanges=n)
    paired = summary.get("search_experiment", {})
    generated = summary.get("generated_route", {})
    require(summary["arms"] == counts["legacy_arms"]
            and paired.get("planned", 0) == counts["search_planned"]
            and paired.get("arms", 0) == counts["search_arms"]
            and generated.get("reuse", 0) == counts["shared_pairs"]
            and generated.get("extra_arms", 0) == counts["generated_arms"]
            and generated.get("counts", {}).get("planned", 0)*2 == counts["generated_arms"]+2*counts["shared_pairs"],
            "missing physical fork")
    require(file_digest(root/"status.json") == stamp and file_digest(root/"schedule.json") == schedule
            and file_digest(source/"status.json") == original_stamp, "sealed fork changed during review")
    result = "unknown" if missing else "verified" if counts["physical_arms"] else "no_opportunity"
    return dict(version=1, status=result, counts=dict(counts), missing=missing, public_status=original_stamp,
                intervention_status=stamp, schedule=schedule, build=plan["commit"], causal_credit=False)
