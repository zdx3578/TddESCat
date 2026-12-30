"""One fresh, fully supervised transfer target, using the ordinary public collector."""
from pathlib import Path
import json
import re
import tomllib
import traceback

from scripts.v21_capture_identity import COMMON_AGENT, file_digest, original_case, require_original
from scripts.v21_collect import collect_one, save
from scripts.v21_public25 import inspect_case
from scripts.v22_operational import require
from scripts.v22_receipts import inspect
from tddesc_tools.public_run import absolute_compute_settings, compute_paths
from tests.bench.v22_transfer_evidence import terminal
from tests.bench.v22_transfer_receipts import audit_target


def agent_text(path, checksum):
    """Relocate the common profile without changing the solver or search budget."""
    raw = COMMON_AGENT.read_text()
    profile = tomllib.loads(raw)
    require("prior_evidence" not in profile["learning"] and not profile["execution"].get("frozen_evaluation")
            and path.is_absolute() and not path.is_symlink() and file_digest(path) == checksum,
            "missing or changed launch source")
    text = absolute_compute_settings(COMMON_AGENT, profile, raw)
    for key in ("engine", "policy_file"):
        absolute = (COMMON_AGENT.parent / profile["learning"][key]).resolve()
        text, replacements = re.subn(rf"(?m)^{key} = .*$", f"{key} = {json.dumps(str(absolute))}", text)
        require(replacements == 1, "missing common solver path")
        profile["learning"][key] = str(absolute)
    settings = dict(v22_transfer_file=str(path), v22_transfer_sha256=checksum)
    profile["compute"] = {k: str(v) for k, v in compute_paths(COMMON_AGENT, profile).items()}
    profile["execution"].update(settings)
    fields = "".join(f"{k} = {json.dumps(v)}\n" for k, v in settings.items())
    text = text.replace("[execution]\n", "[execution]\n"+fields)
    require(tomllib.loads(text) == profile, "unregistered solver configuration change")
    return text


def prepare_target(root, game, arm, publication, launch):
    directory = root/arm
    cases = directory/"captures"
    checks = directory/"checks"
    profiles = directory/"profiles"/game
    for folder in (cases, checks):
        folder.mkdir(parents=True, exist_ok=True)
    profiles.mkdir(parents=True, exist_ok=False)
    packet = root/"sources"/(game+"-"+arm+".json")
    checksum = publication["packets"][game][arm]
    agent = profiles/COMMON_AGENT.name
    agent.write_text(agent_text(packet, checksum))
    seal = dict(launch, agent=file_digest(agent), transfer=dict(library=checksum, arm=arm))
    save(profiles/"launch.json", seal)
    return dict(game=game, arm=arm, agent=agent, packet=packet, checksum=checksum, seal=seal,
                cases=cases, checks=checks)


def check_case(job, status):
    game = job["game"]
    primary = job["cases"]/game
    sealed = job["seal"]
    require(job["agent"].read_text() == agent_text(job["packet"], job["checksum"])
            and file_digest(job["agent"]) == sealed["agent"], "target profile changed while running")
    original = original_case(primary, game, sealed)
    require_original(original, game, sealed["budget"], status)
    from scripts.v22_unified_search import verify_launch
    for attempt in original["attempts"]:
        prefix = "" if attempt["attempt"] == "initial" else attempt["attempt"]
        verify_launch(primary/game/prefix/"public", sealed)
    public = primary/game/("transport-retry" if original["selected"] == "transport-retry" else "")/"public"
    require(Path(status["public"]).resolve() == public.resolve(), "target attempt substituted")
    return public


def run_target(job, bundle):
    game, arm = job["game"], job["arm"]
    status = collect_one(game, job["cases"], job["checks"], bundle, seal=job["seal"], agent=job["agent"])
    report = job["checks"]/game
    try:
        public = check_case(job, status)
        audit = audit_target(public, game, job["packet"], job["checksum"])
        save(report/"transfer.json", audit)
        standard = inspect(public, report/"receipts", require_projections=True, require_native=True,
                           strict_regions=True, strict_projection=True, strict_availability=True)
        require(standard["game"] == game and standard["actions"] == audit["counts"]["actions"]
                and standard["peak"] == audit["peak"], "inconsistent independent target audits")
        census = inspect_case(job["cases"]/game, game)
        require(census["state"] == audit["terminal"] and census["actions"] == standard["actions"]
                and census["peak"] == standard["peak"] and census["template"] == job["seal"]["agent"],
                "different official outcome in selected attempt")
        terminal(public, status["original"], census, game, job["seal"]["budget"])
        save(report/"census.json", census)
        status.update(arm=arm, census=file_digest(report/"census.json"), receipts=standard,
                      review=file_digest(report/"transfer.json"),
                      summary={k: v for k, v in audit.items() if k != "rows"})
        return status
    except BaseException:
        status.update(arm=arm, transfer_error=traceback.format_exc())
        raise
    finally:
        save(report/"target.json", status)
