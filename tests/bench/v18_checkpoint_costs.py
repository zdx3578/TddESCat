"""Account only for checkpoints reachable from one stable cognitive root."""

from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path

from scripts.v14_public_prefix import check_event_names, public_blob, read_public_file
from scripts.v19_cognitive_pages import CODEC

ROOT = Path("learning/cognitive-current.json")
JOURNAL = Path("learning/cognitive-journal")
PHASES = {"dispatch", "source_semantics", "event_fit", "settled", "cognitive_failure", "cognitive_timeout"}
ORDINARY_PHASES = ("dispatch", "source_semantics", "event_fit", "settled")


def require(valid, message):
    if not valid:
        raise ValueError(message)


def natural(n):
    return type(n) is int and n >= 0


def checked_pages(graph, changes, previous):
    """Verify the page directory against its parent, without decoding the entire graph."""
    width, nodes, pages = graph["page_size"], graph["nodes"], graph["pages"]
    changed, reused = changes["changed_pages"], changes["reused_pages"]
    require(natural(width) and width in (128, 1024) and natural(nodes) and isinstance(pages, list)
            and len(pages) == (nodes + width - 1) // width and isinstance(changed, list)
            and all(natural(i) and 1 <= i <= len(pages) for i in changed)
            and changed == sorted(set(changed)) and natural(reused) and reused + len(changed) == len(pages),
            "Invalid changed or reused cognitive page count")
    old = previous["pages"] if previous else []
    dirty = set(changed)
    different = 0
    packed = False
    for i, page in enumerate(pages, 1):
        same = (i <= len(old) and previous["page_size"] == width and old[i-1] == page
                and min(previous["nodes"], i * width) == min(nodes, i * width))
        require(same or i in dirty, "A supposedly reused cognitive page differs from its parent")
        different += not same
        if isinstance(page, dict) and page.get("codec") == CODEC:
            packed = True
            require(natural(page["rows"]) and page["rows"] == min(width, nodes - (i-1)*width),
                    "Wrong packed cognitive page width")
            if "base" in page:
                base = page["base"]
                require(i <= len(old) and isinstance(old[i-1], dict) and isinstance(base, dict)
                        and "base" not in base and base == old[i-1].get("base", old[i-1])
                        and base["codec"] == CODEC and base["rows"] == page["rows"],
                        "Sparse checkpoint page changed base")
    if packed or "storage" in changes:
        stats = changes.get("storage")
        names = ("encoded_rows", "retained_rows", "delta_pages", "payload_bytes", "blocks")
        entries = [pages[i-1] for i in changed]
        rows = sum(min(width, nodes - (i-1)*width) for i in changed)
        require(isinstance(stats, dict) and all(natural(stats.get(k)) for k in names)
                and stats["encoded_rows"] + stats["retained_rows"] == rows
                and stats["delta_pages"] == sum("base" in p for p in entries)
                and stats["payload_bytes"] == sum(p["bytes"] for p in entries)
                and len({k for p in entries for k in p["chunks"]}) <= stats["blocks"]
                <= sum(len(p["chunks"]) for p in entries),
                "Unreconciled cognitive page costs")
    return dict(changed_pages=len(dirty), reused_pages=reused, changed_descriptors=different)


def validate_time(timer):
    total, stages = timer["total_before_publication_ns"], timer["stages_ns"]
    require(natural(total) and isinstance(stages, dict) and "walk_and_evidence_refs_ns" in stages
            and all(name.endswith("_ns") and natural(value) for name, value in stages.items())
            and "publish_and_sync_ns" not in stages and sum(stages.values()) <= total,
            "Invalid or overlapping checkpoint stage timing")
    return dict(total_before_publication_ns=total, stages_ns=stages)


def measured_time(entry, manifest, sealed=None, *, superseded=False):
    """Match a journal slot and a successor's seal to exactly one parent."""
    current = None
    if entry is None:
        gap = "missing_journal"
    elif entry["manifest"] != manifest:
        gap = "superseded_journal" if superseded else "journal_points_elsewhere"
    elif entry.get("timing") is None:
        gap = "missing_timing"
    else:
        current, gap = validate_time(entry["timing"]), None
    if sealed is None:
        return current, gap
    require(sealed["manifest"] == manifest and natural(sealed["publish_and_sync_ns"]),
            "Checkpoint timing is not bound to the immediate parent")
    stored = validate_time(sealed)
    require(current is None or current == stored, "Checkpoint seal differs from its matching journal")
    return dict(stored, publish_and_sync_ns=sealed["publish_and_sync_ns"]), None


def cursor_clock(source):
    """The producer, never a claimed stage name, selects the historical timing contract."""
    old = b"store_construction_cursors(store,release,previous;metrics)" in source
    parts = (b"store_construction_cursors(store,release,previous;metrics=cursor_costs)" in source,
             b"record_release_cost!(metrics,cursor_costs," in source,
             b'key="construction_cursor_"*label' in source)
    require(not (old and any(parts)) and (all(parts) or not any(parts)), "Partial cursor timing contract")
    if old:
        return "nested"
    require(all(parts), "Unknown cursor timing contract")
    return "exclusive"


@lru_cache(maxsize=16)
def _writer(commit):
    from scripts.v22_capabilities import git
    return cursor_clock(git("show", commit+":julia/TddESCat/src/CognitiveStore.jl"))


def public_cursor_clock(public, manifest):
    from scripts.v22_phase_contract import producer_contract, supervision
    pin = supervision(public)
    require(pin["learning_build"] == manifest["build"]["build"], "Changed cognitive checkpoint producer")
    producer_contract(pin)  # Also authenticates the complete pinned source tree.
    return _writer(pin["implementation_commit"])


def checked_cursor_clock(timing, manifest, parent, clock):
    """Check only a measured interval. A missing journal and seal stay missing in measured_time."""
    if timing is None:
        return
    stages = timing["stages_ns"]
    prefix = "construction_cursor_"
    costs = {k.removeprefix(prefix) for k in stages if k.startswith(prefix)}

    def cursor(item):
        work = (item or {}).get("knowledge_release", {}).get("pending", {}).get("open_construction")
        return None if work is None else work["cursors"]

    marker = cursor(manifest)
    if marker is None or isinstance(marker, list):
        require(not costs, "Inline cursor charged an external owner")
        return
    require(isinstance(marker, dict) and marker.get("format") == "construction-cursors/v1" and
            type(marker.get("count")) is int and marker["count"] >= 32 and
            natural(marker["source"]["bytes"]) and marker["source"]["bytes"] >= 16_384,
            "Invalid timed cursor owner")
    prior = cursor(parent)
    if isinstance(prior, dict) and prior["source"]["sha256"] == marker["source"]["sha256"]:
        require(marker == prior and not costs, "Reused cursor charged as a new write")
        return
    # In the older writer page and cursor work shared counters while the outer
    # knowledge-release interval included cursor work too. Unmeasured gaps can
    # mask that overlap even when the total happens to exceed the stage sum.
    require(clock() == "exclusive", "Overlapping historical cursor and knowledge release timing")
    required = {"codec_ns", "raw_hash_ns"}
    writes = {"content_write_and_verify_ns", "compression_verification_and_receipts_ns"}
    require("knowledge_release_ns" in stages and required <= costs <= required | writes and costs & writes,
            "Missing or foreign construction cursor timing")


def account(rows):
    gaps = Counter()
    stages = Counter()
    elapsed = 0
    synced = sync_ns = 0
    pages = Counter()
    for row in rows:
        cost = row["timing"]
        if cost is None:
            gaps[row["gap"]] += 1
        else:
            elapsed += cost["total_before_publication_ns"]
            stages.update(cost["stages_ns"])
            if "publish_and_sync_ns" in cost:
                synced += 1
                sync_ns += cost["publish_and_sync_ns"]
        pages.update(row["pages"])
    return dict(checkpoints=len(rows), timed=len(rows)-gaps.total(), missing_timing=dict(gaps),
                sealed_timings=synced, missing_sync=len(rows)-synced, observed_publish_and_sync_ns=sync_ns,
                publish_and_sync_ns=sync_ns if synced == len(rows) else None,
                total_before_publication_ns=None if gaps else elapsed, observed_before_publication_ns=elapsed,
                observed_stages_ns=dict(stages), **{k: pages[k] for k in
                    ("changed_pages", "reused_pages", "changed_descriptors")})


def grouped(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[row[field]].append(row)
    return {key: account(items) for key, items in sorted(groups.items())}


def checkpoint_windows(rows, n):
    buckets = defaultdict(list)
    for row in rows:
        if row["step"] is not None:
            buckets[(row["step"]-1)//5].append(row)
    windows = []
    for first in range(1, n+1, 5):
        last = min(n, first+4)
        items = buckets[(first-1)//5]
        expected = {(i, phase) for i in range(first, last+1) for phase in ORDINARY_PHASES}
        present = {(row["step"], row["phase"]) for row in items}
        missing = [dict(step=i, phase=phase) for i, phase in sorted(expected - present)]
        summary = account(items)
        if missing:
            summary["total_before_publication_ns"] = None
            summary["publish_and_sync_ns"] = None
        windows.append(dict(start=first, end=last, complete=last-first == 4, missing_checkpoints=missing,
                            by_phase=grouped(items, "phase"), **summary))
    return windows


def checkpoint_owner(ref, manifest, child, steps):
    """The dispatch watermark precedes its command. Delayed verdicts retain their own event."""
    event = manifest["event"]
    phase = manifest["changes"]["phase"]
    if phase == "dispatch":
        if child is None or child["event"] == event:
            return None, "unmatched_dispatch"
        target = child["event"]
        if target not in steps:
            return None, "reset_dispatch"
        work = (child.get("cognitive_progress") or {}).get("open", {}).get(target)
        if not work or "dispatch" not in work:
            return None, "dispatch_without_ingestion"
        require(work["dispatch"] == ref and work["before"] == event,
                "Checkpoint dispatch belongs to a different ordinary action")
        return steps[target], None
    if phase == "settled":
        closed = manifest["cognitive_progress"]["closed"]
        if not closed:
            return None, "reset" if event not in steps else "settled_without_new_verdict"
        if len(closed) != 1:
            return None, "shared_settlement"
        target = closed[0]["event"]
        require(target in steps and (event not in steps or steps[target] <= steps[event]),
                "Settlement charges an unknown or later action")
        return steps[target], None
    require(event in steps, "An ordinary checkpoint used a reset as its source")
    return steps[event], None


def action_index(public, event_ids, actions):
    previous = None
    events, steps = {}, {}
    for ref in event_ids:
        event = json.loads(read_public_file(public, Path("events") / (ref + ".json"))[0])
        check_event_names(event)
        require(ref not in events and event["event_id"] == ref and event["completion"] == "confirmed"
                and event["before_ref"] == previous and (previous is None or event["sequence"] > events[previous][0]),
                "Checkpoint costs require an ordered confirmed event chain")
        events[ref] = (event["sequence"], event["response_blob"], previous)
        if event["action"]["id"]:
            step = len(steps) + 1
            require(previous is not None and actions.get(previous) == (step, event["command_ref"]),
                    "Checkpoint costs changed an ordinary action or its dispatch predecessor")
            steps[ref] = step
        previous = ref
    require(events and len(steps) == len(actions), "Incomplete checkpoint action index")
    return events, steps


def recovery_links(public, rows):
    # Online receipts cite a committed recovery checkpoint. The offline
    # recovery summary only has a watermark and cannot identify one write.
    epochs = {row["manifest"]: row for row in rows}
    links, seen = [], set()
    for path in sorted((public / "learning/online-resumes").glob("*.json")):
        receipt = json.loads(read_public_file(public, path.relative_to(public))[0])
        ref = receipt["cognitive_manifest"]
        row = epochs.get(ref)
        require(row is not None and row["event"] == receipt["watermark"] and path.stem == receipt["command"]
                and ref not in seen,
                "Recovery marker changed its checkpoint or public watermark")
        seen.add(ref)
        if row["step"] is None:
            row["reason"] = "online_recovery"
        links.append(dict(manifest=ref, watermark=row["event"], phase=row["phase"], next_command=path.stem,
                          reprocessed=receipt["reprocessed"], continued=receipt.get("continued_interventions", [])))
    try:
        summary = json.loads(read_public_file(public, "learning/cognitive-recovery.json")[0])
    except FileNotFoundError:
        summary = None
    if summary is not None:
        require(summary["watermark"] in {row["event"] for row in rows},
                "Recovery summary is outside the checkpoint chain")
        summary = dict(watermark=summary["watermark"], reprocessed=summary["reprocessed"],
                       continued=summary.get("continued_interventions", []), manifest=None)
    return dict(online=links, linked_checkpoints=account([epochs[r] for r in seen]), last_watermark_only=summary)


def checked_checkpoint_costs(public, event_ids, actions):
    """Read the whole original archive, never a moving or partial dispatch prefix."""
    public = Path(public)
    pointer = read_public_file(public, ROOT)[0]
    ref = head = json.loads(pointer)["manifest"]
    events, steps = action_index(public, event_ids, actions)
    manifest = json.loads(public_blob(public, ref))
    producer = {"build": manifest["build"]}

    @lru_cache(maxsize=1)
    def clock():
        return public_cursor_clock(public, producer)

    require(manifest["event"] == event_ids[-1], "Checkpoint head is outside the complete confirmed archive")
    child = None
    seen, journals, publications = set(), {}, set()
    rows = []
    publication_ns = 0
    while ref is not None:
        event, phase = manifest["event"], manifest["changes"]["phase"]
        require(ref not in seen and phase in PHASES and manifest["schema_version"] == 3 and event in events
                and (manifest["sequence"], manifest["response"]) == events[event][:2],
                "Checkpoint ancestor changed the original receipt, phase or encoding")
        seen.add(ref)
        ancestor = manifest["parent"]
        parent = None if ancestor is None else json.loads(public_blob(public, ancestor))
        require(parent is not None or manifest.get("parent_timing") is None, "A root cannot seal an earlier checkpoint")
        require((parent is None and events[event][2] is None) or (parent is not None and
                parent["event"] in (event, events[event][2]) and manifest["build"] == parent["build"]),
                "Cognitive checkpoint skipped a receipt or changed build")
        pages = checked_pages(manifest["graph"], manifest["changes"], parent and parent["graph"])
        step, reason = checkpoint_owner(ref, manifest, child, steps)
        # Every (event, phase) has only one journal slot. The newest write
        # replaces earlier measurements, including during recovery.
        if child is None or child["event"] != event:
            journals.clear()
        superseded = phase in journals
        if not superseded:
            try:
                journals[phase] = json.loads(read_public_file(public, JOURNAL / f"{event}-{phase}.json")[0])
            except FileNotFoundError:
                journals[phase] = None
        timing, gap = measured_time(journals[phase], ref, (child or {}).get("parent_timing"), superseded=superseded)
        checked_cursor_clock(timing, manifest, parent, clock)
        diagnosis = manifest.get("self_diagnosis")
        prior = (parent or {}).get("self_diagnosis") or {}
        if diagnosis and diagnosis["record"] == prior.get("record"):
            require(diagnosis["publication_ns"] == prior["publication_ns"],
                    "An inherited diagnosis changed its publication time")
        elif diagnosis:
            record = diagnosis["record"]
            require(record not in publications and natural(diagnosis["publication_ns"])
                    and (timing is None or diagnosis["publication_ns"] <= timing["total_before_publication_ns"]),
                    "Repeated or invalid diagnosis publication")
            publications.add(record)
            publication_ns += diagnosis["publication_ns"]
        rows.append(dict(event=event, manifest=ref, phase=phase, step=step, reason=reason,
                         timing=timing, gap=gap, pages=pages))
        child, ref, manifest = manifest, ancestor, parent
    rows.reverse()
    recovery = recovery_links(public, rows)
    require(read_public_file(public, ROOT)[0] == pointer and
            {p.stem for p in (public / "events").glob("*.json")} == events.keys(),
            "Checkpoint archive moved or contains an unexamined event")
    windows = checkpoint_windows(rows, len(actions))
    outside = [row for row in rows if row["step"] is None]
    missing = [{k: row[k] for k in ("event", "manifest", "phase", "step", "gap")} for row in rows if row["gap"]]
    incomplete = [dict(manifest=row["manifest"], event=row["event"], phase=row["phase"], step=row["step"],
                       reason="head" if row["manifest"] == head else "no_successor_timing")
                  for row in rows if "publish_and_sync_ns" not in (row["timing"] or {})]
    return dict(version=1, head=head, ordinary_actions=len(actions), total=account(rows),
                by_phase=grouped(rows, "phase"), windows=windows,
                missing_windows=[w["start"] for w in windows if w["total_before_publication_ns"] is None],
                missing_sync_windows=[w["start"] for w in windows if w["publish_and_sync_ns"] is None],
                missing_sync=incomplete,
                missing=missing, unattributed=dict(by_reason=grouped(outside, "reason"), **account(outside)),
                recovery=recovery, diagnosis_publications=len(publications), nested_publication_ns=publication_ns,
                scope="committed_checkpoints", pages="manifest_directory_comparison", net_speedup=None)
