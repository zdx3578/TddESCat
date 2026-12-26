"""Execute compute/v2 requests over a private line-delimited channel."""

import base64
import hashlib
import os
import json
import struct
from functools import cache
from importlib.metadata import distribution
from pathlib import Path
from importlib.metadata import PackageNotFoundError, version
import sys
from time import perf_counter_ns

if __name__ == "__main__" and (sys.prefix != sys.base_prefix or any(
    p.name in ("venv", ".venv") or (p / "pyvenv.cfg").is_file() or (p / "conda-meta/history").is_file()
    for p in Path(sys.executable).parents
)):
    raise SystemExit("The compute worker requires the configured native host Python")

from . import solver_adapter
from .service_work import measured_work

PROTOCOL = "compute/v2"


def wire_bytes(value):
    if value is None:
        return b"n"
    if type(value) is bool:
        return b"t" if value else b"f"
    if type(value) is int:
        return f"i{value};".encode()
    if type(value) is float:
        return b"d" + struct.pack(">d", value).hex().encode() + b";"
    if isinstance(value, str):
        data = value.encode()
        return f"s{len(data)}:".encode() + data
    if isinstance(value, list):
        return b"[" + b"".join(map(wire_bytes, value)) + b"]"
    if isinstance(value, dict):
        return b"{" + b"".join(wire_bytes(k) + wire_bytes(value[k]) for k in sorted(value)) + b"}"
    raise ValueError("Unsupported compute input")


def digest(value):
    return hashlib.sha256(wire_bytes(value)).hexdigest()


def native_helper_digest(path, item):
    """This extensionless executable is required even for a CPU-only import."""
    if not path.is_file() or not os.access(path, os.X_OK):
        raise RuntimeError(f"Missing or non-executable native computation dependency: {path}")
    with path.open("rb") as stream:
        result = hashlib.file_digest(stream, "sha256")
    if item.hash and item.hash.mode == "sha256":
        encoded = base64.urlsafe_b64encode(result.digest()).decode().rstrip("=")
        if item.hash.value != encoded:
            raise RuntimeError(f"Native computation dependency differs from its package RECORD: {path}")
    return result.hexdigest()


@cache
def backend_pin():
    directory = Path(__file__).resolve().parent
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.glob("*.py"))}
    for name in ("cvc5", "libcirkit", "aalpy", "torch", "numpy"):
        try:
            package = distribution(name)
        except PackageNotFoundError:
            continue
        members = {"version": package.version}
        for item in package.files or ():
            if name == "torch" and str(item) == "torch/bin/torch_shm_manager":
                members[str(item)] = native_helper_digest(package.locate_file(item), item)
                continue
            if item.suffix not in {".py", ".so", ".pyd", ".dylib", ".dll"} and ".so." not in item.name:
                continue
            with package.locate_file(item).open("rb") as stream:
                members[str(item)] = hashlib.file_digest(stream, "sha256").hexdigest()
        files[name] = digest(members)
    with Path(sys.executable).open("rb") as interpreter:
        files["interpreter"] = hashlib.file_digest(interpreter, "sha256").hexdigest()
    return digest(files)


def dependencies(payload):
    return [{"field": key, "sha256": digest(value)} for key, value in sorted(payload.items())]


PAYLOAD_FIELDS = {
    "capabilities": (set(), set()),
    "solve": ({"variables", "assertions"}, set()),
    "synthesize_guard": ({"features", "samples"}, set()),
    "learn_history": ({"episodes"}, {"counterexamples", "prospective_tests"}),
    "query_circuit": ({"artifact", "target", "evidence"}, {"posterior","random_evidence","contract","schema_sha256",
                        "outcome_evidence","projections","predict_after_outcome"}),
    "sample_circuit": ({"artifact", "samples", "contract", "schema_sha256", "policy", "threads"}, {"resume"}),
    "train_circuit": ({"dimensions", "units", "steps", "samples"}, {"seed", "resume", "structure", "policy", "schema_sha256"}),
}


def capabilities():
    supported = {
        "backend": "cvc5",
        "version": version("cvc5"),
        "algebra": "typed_scalar_ast",
        "numeric": "exact",
        "operations": ["capabilities", "solve", "synthesize_guard"],
    }
    try:
        supported["cirkit"] = {
            "version": version("libcirkit"),
            "runtime": version("torch"),
            "domain": "finite_categorical_partial_observations",
            "numeric": "normalized_float",
            "artifact": "normalized-categorical-circuit-v2",
            "event_carrier": "disjoint_partial_assignments",
            "output_projections": "categorical_axes_quotients_and_finite_partitions",
            "outcome_prediction": "same_input_parameter_conditioning",
        }
    except PackageNotFoundError:
        pass
    else:
        supported["operations"].extend(("train_circuit", "query_circuit", "sample_circuit"))
    try:
        supported["aalpy"] = {
            "version": version("aalpy"),
            "domain": "confirmed_mealy_prefixes",
            "unseen_edges": "unknown",
            "spectral_research": "controlled-empirical-hankel-svd",
            "spectral_numeric": version("numpy"),
        }
    except PackageNotFoundError:
        pass
    else:
        supported["operations"].append("learn_history")
    return supported


def dispatch(operation, payload):
    if operation == "capabilities":
        return capabilities()
    if operation == "solve":
        return solver_adapter.solve(payload)
    if operation == "synthesize_guard":
        return solver_adapter.synthesize_guard(payload)
    if operation == "sample_circuit" or (operation == "query_circuit" and "posterior" in payload):
        from . import posterior
        return posterior.sample(payload) if operation == "sample_circuit" else posterior.query(payload)
    if operation == "query_circuit" and any(k in payload for k in ("contract","schema_sha256","projections","predict_after_outcome")):
        raise ValueError("A joint receipt phase contract requires an identified posterior")
    if operation in ("train_circuit", "query_circuit"):
        from . import circuit_adapter

        return (
            circuit_adapter.train(payload)
            if operation == "train_circuit"
            else circuit_adapter.query_model(payload)
        )
    if operation == "learn_history":
        try:
            from . import history_adapter
        except ModuleNotFoundError as error:
            if error.name != "aalpy":
                raise
            raise NotImplementedError("History extra is unavailable") from error
        return history_adapter.learn_history(payload)
    raise NotImplementedError(f"Unsupported operation {operation}")


RESULT_KINDS = {
    "capabilities": "Capabilities",
    "solve": "Boolean",
    "synthesize_guard": "Candidate",
    "train_circuit": "Artifact",
    "sample_circuit": "Artifact",
    "query_circuit": "Probability",
    "learn_history": "Candidate",
}


def semantic_status(operation, value):
    status = value.get("status")
    if status in ("unknown", "conflict"):
        return status
    if operation == "solve":
        return {"sat": "true", "unsat": "false"}[status]
    if operation in ("train_circuit", "query_circuit", "sample_circuit"):
        return "model_result"
    return "available"


def handle(request):
    identity = {
        "protocol": PROTOCOL,
        "request_id": request.get("request_id"),
        "snapshot": request.get("snapshot"),
    }
    operation = request.get("operation")
    fields = ("backend_pin", "input_digest", "config_digest", "evidence_cutoff")
    scope = {**identity, "operation": operation, **{k: request.get(k) for k in fields}}
    identity["requested_scope"] = scope
    identity["result_kind"] = (
        RESULT_KINDS.get(operation, "Acknowledgement") if isinstance(operation, str) else "Acknowledgement"
    )
    try:
        if (
            not isinstance(operation, str)
            or set(request)
            - {"protocol", "request_id", "snapshot", "operation", "payload", *fields}
            or request.get("protocol") != PROTOCOL
            or type(request.get("request_id")) is not int
            or request["request_id"] < 0
            or not isinstance(request.get("snapshot"), str)
            or not request["snapshot"]
        ):
            raise ValueError("Invalid request envelope")
        payload = request.get("payload", {})
        config = scope["config_digest"]
        if (not isinstance(payload, dict) or scope["backend_pin"] != backend_pin()
                or scope["input_digest"] != digest(payload)
                or not isinstance(config, str) or len(config) != 64 or any(c not in "0123456789abcdef" for c in config)
                or not isinstance(scope["evidence_cutoff"], str) or not scope["evidence_cutoff"]):
            raise ValueError("Frozen compute identity mismatch")
        if operation not in PAYLOAD_FIELDS:
            raise NotImplementedError(f"Unsupported operation {operation}")
        required, optional = PAYLOAD_FIELDS[operation]
        if not required <= payload.keys() <= required | optional:
            raise ValueError("Invalid fields for compute operation")
        value = dispatch(operation, payload)
        return {
            **identity,
            "execution_status": "completed",
            "semantic_status": semantic_status(operation, value),
            "covered_scope": scope,
            "completeness": "complete",
            "read_dependencies": dependencies(payload),
            "remaining_work": [],
            "value": value,
            "detail": None,
        }
    except (
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        NotImplementedError,
    ) as error:
        status = "invalid_input"
        if isinstance(error, NotImplementedError):
            status = "unsupported"
        elif isinstance(error, RuntimeError):
            status = "failed"
        return {
            **identity,
            "execution_status": status,
            "semantic_status": "unknown",
            "covered_scope": None,
            "completeness": "unavailable",
            "read_dependencies": [],
            "remaining_work": [scope],
            "value": None,
            "detail": str(error),
        }


def main():
    if sys.argv[1:] == ["--identity"]:
        print(backend_pin())
        return
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if type(request) is not dict:
                raise ValueError("Expected a JSON object")
        except ValueError:
            request = {}
        # Only the transport envelope contains timing. Never change the
        # model, the scope digest or any value returned by handle().
        started = perf_counter_ns()
        work = {}
        token = measured_work.set(work)
        try:
            response = handle(request)
        finally:
            measured_work.reset(token)
        response["service_ns"] = perf_counter_ns() - started
        if work:
            response["service_work"] = work
        print(json.dumps(response, ensure_ascii=False, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
