"""Bind each bounded solver to the search choice of its opening manifest."""
from hashlib import sha256
import json

CONTROLS = ("no_failure", "no_opportunity", "no_discovery", "no_retention")


def select(profile, stage, control=None):
    if profile.get("unified_search_mode") != "full":
        raise ValueError("The public profile must use full search")
    if control is None:
        return profile["unified_search_mode"]
    if stage != "public50" or control not in CONTROLS:
        raise ValueError("Unregistered control or budget")
    return control


def location(capture, agent, seal):
    return agent.with_name("launch.json") if "transfer" in seal else capture.parent/"collection-start.json"


def fingerprint(seal):
    return sha256(json.dumps(seal, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def arguments(capture, agent, seal):
    if not seal or "search_config_version" not in seal:
        return []
    return ["--search-manifest", str(location(capture, agent, seal)), "--search-digest", fingerprint(seal)]


def bind(seal, identity):
    version = seal.get("search_config_version")
    mode = seal.get("unified_search_mode")
    if (type(version) is not int or version != 1 or mode not in ("full", *CONTROLS)
            or mode != seal.get("search_experiment_mode")
            or identity["game"] not in seal["games"] or identity["ordinary_action_budget"] != seal["budget"]
            or identity["git_commit"] != seal["commit"] or identity["agent_template"] != seal["agent"]
            or identity["solver_sources"] != seal["launch_build"]["source_sha256"]):
        raise ValueError("Search configuration does not match the selected game and build")
    return dict(mode=mode, manifest_sha256=fingerprint(seal))


def read_pin(path, expected, capture, agent, identity):
    if path is None or expected is None:
        raise ValueError("Incomplete search configuration")
    seal = json.loads(path.read_bytes())
    if (path.resolve(strict=True) != location(capture, agent, seal).resolve() or capture.name != identity["game"]
            or fingerprint(seal) != expected):
        raise ValueError("Foreign search manifest")
    return bind(seal, identity)


def check_pin(seal, identity):
    if "search_config_version" not in seal:
        if "search_configuration" in identity:
            raise ValueError("Unexpected search configuration")
    elif identity.get("search_configuration") != bind(seal, identity):
        raise ValueError("Missing or changed per-game search configuration")
