"""Select the method protocol from the signed producer, before viewing its prediction."""
from functools import lru_cache
import json
import re

from scripts.v22_operational import require
from scripts.v22_phase_contract import _contracts_at, _producer, supervision


SRC = "julia/TddESCat/src/"
RUN = "scripts/run.jl"
REQUEST = SRC+"RevisionRequests.jl"
DRIVER = SRC+"OnlineDriver.jl"
ROUTES = {RUN:b'"fibre_invention_version"=>(frozen ? 0 : 1)',
          DRIVER:b'get(session_contract,"fibre_invention_version",0)',
          SRC+"RevisionRuntime.jl":b"settle_fibres!(",
          REQUEST:b"fibre=fibre_preview(",
          SRC+"RevisionGaps.jl":b"haskey(history,:fibre) ? 8",
          SRC+"CognitiveStore.jl":b"fibre_invention_version",
          SRC+"GeneratorPublication.jl":b'include("FibreRuntime.jl")'}
COMPONENTS = {SRC+"FibreInvention.jl":b"function induce(",
              SRC+"FibreAuthority.jl":b"function revise!(",
              SRC+"FibreRuntime.jl":b"function fibre_preview(",
              SRC+"FibreLessons.jl":b"function fibre_teach!(",
              "scripts/v22_fibre_runtime.py":b"class FibreReview:",
              "scripts/v22_fibre_invention.py":b"def induce(",
              "scripts/v22_generated_methods.py":b"self.fibre = FibreReview()"}
FILES = {**ROUTES, **COMPONENTS}


def contract_from_files(files):
    if any(term in files.get(path,b"") for path,term in ROUTES.items()):
        require(all(term in files.get(path,b"") for path,term in FILES.items()),
                "incomplete production method protocol")
        return 8
    source = files.get(REQUEST,b"")
    if not source:
        return 0
    if b"base=(;version=1,before" in source:
        return 1
    match = re.search(rb"version===([2-7]) *\|\| *isnothing\(version\)",source)
    require(match,"unrecognized original method protocol")
    return int(match[1])


@lru_cache(maxsize=32)
def _protocol(commit):
    from scripts.v22_capabilities import snapshot
    return contract_from_files(snapshot(commit,FILES))


def contract_at(commit,source=None):
    _contracts_at(commit,source)
    return _protocol(commit)


def contract_for_launch(launch):
    version = contract_at(launch["commit"],launch.get("launch_build",{}).get("source_sha256"))
    v = launch.get("fibre_invention_version")
    from scripts.v22_step_contract import declaration, experiment_declaration
    declaration(launch["commit"], launch)
    from scripts.v22_unified_search import declaration as search_declaration
    search_declaration(launch["commit"], launch, launch.get("launch_build", {}).get("source_sha256"))
    experiment_declaration(launch["commit"], launch)
    require((type(v) is int and v==1) if version==8 else "fibre_invention_version" not in launch,
            "changed method launch declaration")
    return version


def session_protocol(version,session):
    frozen = session["frozen"]
    require(type(frozen) is bool,"wrong session type")
    value = session.get("fibre_invention_version")
    require((type(value) is int and value==int(not frozen)) if version==8 else
            "fibre_invention_version" not in session,"changed method session")
    return 0 if frozen else version


def public_protocol(public,*,pin=None,commit=None,ledger=None):
    from scripts.v14_public_prefix import read_public_file
    from scripts.v22_step_contract import configure, declaration, experiment_declaration
    producer = _producer(supervision(public) if pin is None else pin, commit)
    version = contract_at(*producer)
    session = json.loads(read_public_file(public,"learning/session.json")[0])
    protocol = session_protocol(version,session)
    declaration(producer[0], session, session["frozen"])
    from scripts import v22_unified_search
    v22_unified_search.declaration(producer[0], session, producer[1], frozen=session["frozen"])
    experiment_declaration(producer[0], session, session["frozen"])
    if ledger is not None:
        ledger.method_protocol = protocol
        configure(ledger, producer[0], session=session, build=producer[1])
        v22_unified_search.configure(ledger, *producer, session)
    return protocol


def require_payment_version(expected,decision,check):
    if expected is None:
        return
    needed = expected!=0 and "isolated_probe" not in decision
    for section in (decision,check):
        require(("generated_methods" in section)==needed,"missing or unauthorized method protocol")
        if needed:
            value = section["generated_methods"].get("version")
            require(type(value) is int and expected==value,"different method protocol")
