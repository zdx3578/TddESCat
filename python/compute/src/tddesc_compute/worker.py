"""Execute compute/v1 requests over a private line-delimited channel."""

import json
from importlib.metadata import PackageNotFoundError, version
import sys

from . import solver_adapter

PROTOCOL = "compute/v1"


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
            "artifact": "categorical-product-mixture-v1",
        }
    except PackageNotFoundError:
        pass
    else:
        supported["operations"].extend(("train_circuit", "query_circuit"))
    try:
        supported["aalpy"] = {
            "version": version("aalpy"),
            "domain": "confirmed_mealy_prefixes",
            "unseen_edges": "unknown",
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
    "query_circuit": "Probability",
    "learn_history": "Candidate",
}


def semantic_status(operation, value):
    status = value.get("status")
    if status in ("unknown", "conflict"):
        return status
    if operation == "solve":
        return {"sat": "true", "unsat": "false"}[status]
    if operation in ("train_circuit", "query_circuit"):
        return "model_result"
    return "available"


def handle(request):
    identity = {
        "protocol": PROTOCOL,
        "request_id": request.get("request_id"),
        "snapshot": request.get("snapshot"),
    }
    operation = request.get("operation")
    scope = {**identity, "operation": operation}
    identity["requested_scope"] = scope
    identity["result_kind"] = (
        RESULT_KINDS.get(operation, "Acknowledgement") if isinstance(operation, str) else "Acknowledgement"
    )
    try:
        if (
            not isinstance(operation, str)
            or set(request)
            - {"protocol", "request_id", "snapshot", "operation", "payload"}
            or request.get("protocol") != PROTOCOL
            or type(request.get("request_id")) is not int
            or request["request_id"] < 0
            or not isinstance(request.get("snapshot"), str)
            or not request["snapshot"]
        ):
            raise ValueError("Invalid request envelope")
        value = dispatch(request["operation"], request.get("payload", {}))
        return {
            **identity,
            "execution_status": "completed",
            "semantic_status": semantic_status(operation, value),
            "covered_scope": scope,
            "completeness": "complete",
            "read_dependencies": [scope],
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
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if type(request) is not dict:
                raise ValueError("Expected a JSON object")
        except ValueError:
            request = {}
        print(
            json.dumps(handle(request), ensure_ascii=False, allow_nan=False), flush=True
        )


if __name__ == "__main__":
    main()
