"""Bind ordered-reader checks to the original producer before looking at predictions."""
from functools import lru_cache
from hashlib import sha256
import json
import re
import subprocess

from scripts.v22_operational import require

INCLUDE = "julia/TddESCat/src/GeneratedReads.jl"
SETTLE = "julia/TddESCat/src/GeneratedReadSettlement.jl"
PROGRAM = "julia/TddESCat/src/GeneratedPhaseRegions.jl"


def contract_from_files(files):
    """Reject a partial implementation instead of qualifying a legacy omission."""
    include = files.get(INCLUDE, b"")
    settle = files.get(SETTLE, b"")
    parts = (b'include("GeneratedPhaseRegions.jl")' in include, PROGRAM in files,
             b"function phase_region(" in files.get(PROGRAM, b""),
             b"region=phase_region(" in settle, b"region=phase_settlement!(" in settle,
             b"phase_permissions(plan," in settle)
    require(all(parts) or not any(parts), "partial ordered reader in original build")
    return all(parts)


@lru_cache(maxsize=16)
def _source(commit, full):
    # Historical material is read as data. Never import or execute that build.
    from scripts.v22_capabilities import snapshot
    if full:
        from tddesc_tools.run import SOURCE_ROOTS
    try:
        files = snapshot(commit, SOURCE_ROOTS if full else (INCLUDE, SETTLE, PROGRAM))
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError("missing original ordered-reader build") from error
    checksum = sha256()
    if full:
        for name in sorted(files):
            checksum.update(name.encode()+b"\0"+sha256(files[name]).digest())
    return contract_from_files(files), checksum.hexdigest()


def contract_at(commit, source=None):
    require(isinstance(commit, str) and re.fullmatch("[0-9a-f]{40}", commit), "unverified ordered-reader producer")
    strict, checksum = _source(commit, source is not None)
    require(source is None or checksum == source, "changed ordered-reader source")
    return strict


def contract_for_launch(launch):
    strict = contract_at(launch["commit"], launch.get("launch_build", {}).get("source_sha256"))
    return verify_version(launch, strict)


def verify_version(launch, strict, *, field="phase_region_version"):
    require(type(strict) is bool, "invalid ordered reading contract")
    version = launch.get(field)
    require((type(version) is int and version == 1) if strict else field not in launch,
            "unbound ordered reading version")
    return strict


def supervision(public):
    from scripts.v14_public_prefix import read_public_file
    return json.loads(read_public_file(public, "supervision.json")[0])


def public_contract(public, commit=None):
    """For standalone prefix review use the original public process metadata."""
    return producer_contract(supervision(public), commit)


def producer_contract(pin, commit=None):
    source = pin["learning_build"]["source_sha256"]
    require(pin["implementation_status"] == "verified" and pin["solver_source_sha256"] == source
            and isinstance(source, str) and re.fullmatch("[0-9a-f]{64}", source)
            and (commit is None or commit == pin["implementation_commit"]), "changed original producer")
    return contract_at(pin["implementation_commit"], source)
