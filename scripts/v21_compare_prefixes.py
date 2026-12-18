"""Compare independently verified native prefixes up to the first distinct public input or consequence."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob
from scripts.v19_action_coverage import legal_key
from scripts.v20_target_audit import require
from scripts.v21_command_windows import audit_session


def observation(public, ref, game, action):
    raw = json.loads(public_blob(public, ref))
    entered = raw["action_input"]
    require(raw["game_id"] == game and entered["id"] == action["id"] and
            all(entered["data"][k] == v for k, v in action.items() if k != "id"),
            "Verified response belongs to another game or action")
    # Session identifiers vary. Every public frame, including a transient
    # frame later undone, and the next legal menu affect prefix equality.
    visible = {k: raw[k] for k in ("game_id", "frame", "levels_completed", "state",
                                   "full_reset", "available_actions", "win_levels")}
    return sha256(json.dumps(visible, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def transitions(session):
    public = Path(session["source"])
    game = session["game"]
    resets = iter(session["resets"])
    last = None
    for row, line in zip(session["trace"], session["query_lineage"]["steps"], strict=True):
        require(row["event"] == line["event"], "Question lineage differs from the verified trace")
        reset = []
        while row["before"] != last:
            r = next(resets, None)
            require(r, "Missing public reset before ordinary intervention")
            reset.append(observation(public, r["response_sha256"], game, {"id": 0}))
            last = r["event"]
        key = list(legal_key(row["action"], row["menu"]))
        require(key == row["key"], "Changed complete published command")
        outcome = observation(public, row["response"], game, row["action"])
        yield dict(step=row["step"], reset=reset, command=key, outcome=outcome,
                   attempts=len(line["attempts"]), local_effect=row["local_effect"],
                   service=bool(line["services"]), changed=row["query_changed"], control=row["control"],
                   baseline=row["query_baseline"], level=row["after_level"])
        last = row["event"]


def compare(left, right):
    """Both arguments come from audit_session. A later matching image never rejoins a divergent prefix."""
    require(left["game"] == right["game"] and all(left["origin"][k] == right["origin"][k] for k in
            ("official", "agent_template", "diagnostic_overrides")), "Incompatible diagnostics")
    require(left["chain"] != right["chain"], "Repeated capture does not provide a second run")
    common = []
    divergence = None
    for a, b in zip(transitions(left), transitions(right)):
        require(a["step"] == b["step"] == len(common) + 1, "Missing ordinary step")
        field = next((k for k in ("reset", "command", "outcome") if a[k] != b[k]), None)
        if field:
            divergence = dict(step=a["step"], field=field, left=a[field], right=b[field])
            break
        common.append(dict(step=a["step"], command=a["command"], reset=a["reset"], outcome=a["outcome"],
                           level=a["level"], **{k: [a[k], b[k]] for k in
                           ("attempts", "local_effect", "service", "changed", "control", "baseline")}))
    runs = [dict(commit=s["origin"]["commit"], build=s["origin"]["source_sha256"], chain=s["chain"],
                 budget=s["budget"], ordinary=s["ordinary"], resets=len(s["resets"]),
                 earlier_charges=s["origin"]["earlier_charges"], win=s["win"],
                 unpaired=s["ordinary"] - len(common)) for s in (left, right)]
    totals = {k: [sum(r[k][i] for r in common) for i in (0, 1)] for k in
              ("attempts", "local_effect", "service", "changed", "control")}
    return dict(game=left["game"], runs=runs, paired=len(common), totals=totals,
                divergence=divergence, trace=common)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("--games", required=True, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    roots = args.left.resolve(), args.right.resolve()
    require(len(set(args.games)) == len(args.games) and all(
        Path(g).name == g and g not in ("", "..") for g in args.games), "Invalid or repeated game")
    require(all(not args.output.resolve().is_relative_to(root) for root in roots), "Output inside capture")
    reports = [compare(*(audit_session(root / game, lineage=True) for root in roots)) for game in args.games]
    with args.output.open("x") as file:
        json.dump(dict(schema=1, scope="bounded_common_prefix", games=reports), file, indent=2)
        file.write("\n")


if __name__ == "__main__":
    main()
