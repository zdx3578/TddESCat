"""Compile checked sum/product structures and train on grouped public observations."""

from collections import defaultdict
from functools import lru_cache
from itertools import product

import numpy as np
import hashlib
import json
import math

import torch
from cirkit.pipeline import PipelineContext
from cirkit.symbolic.circuit import Circuit
from cirkit.symbolic.initializers import NormalInitializer
from cirkit.symbolic.layers import CategoricalLayer, HadamardLayer, SumLayer
from cirkit.symbolic.parameters import ConstantParameter, Parameter, SoftmaxParameter, TensorParameter
from cirkit.utils.scope import Scope

from .service_work import measured_work


# The Torch reduction used by CirKit's log-space products can change its
# addition order with the number of rows. All requests against a frozen
# posterior must use the same shape, including one-row effects and receipts.
QUERY_WIDTH = 128


class QueryMass:
    """Plan physical CirKit calls without adding evidence or posterior draws."""

    def __init__(self, circuit, inputs):
        self.circuit = circuit
        if inputs is None:  # All variables integrated. No row axis.
            self.size, self.padding, self.blocks = 1, 0, ()
        else:
            self.size = len(inputs)
            self.padding = -self.size % QUERY_WIDTH
            if self.padding:
                inputs = torch.cat((inputs, inputs[-1:].expand(self.padding, -1)))
            self.blocks = inputs.split(QUERY_WIDTH)
        self.calls = len(self.blocks) or 1

    def __call__(self):
        work = measured_work.get()
        if work is not None:
            work["mass_calls"] = work.get("mass_calls", 0) + self.calls
            work["mass_blocks"] = work.get("mass_blocks", 0) + len(self.blocks)
            work["mass_values"] = work.get("mass_values", 0) + self.size
            work["mass_padding"] = work.get("mass_padding", 0) + self.padding
        if not self.blocks:
            return self.circuit().reshape(1)
        if len(self.blocks) == 1:
            return self.circuit(self.blocks[0]).reshape(QUERY_WIDTH)[:self.size]
        return torch.cat([self.circuit(block).reshape(QUERY_WIDTH) for block in self.blocks])[:self.size]


def normalized(shape):
    return Parameter.from_unary(
        SoftmaxParameter(shape),
        TensorParameter(*shape, initializer=NormalInitializer()),
    )


def product_structure(children):
    if not children:
        return {"kind": "one"}
    if len(children) == 1:
        return children[0]
    return {"kind": "product", "children": children}


def mixture_structure(dimensions, units):
    component = product_structure([{"kind": "category", "variable": i} for i in range(len(dimensions))])
    return component if units == 1 else {"kind": "sum", "children": [component] * units}


class Mixture:
    def __init__(self, dimensions, units, structure=None):
        self.frozen_query = False
        validate_shape(dimensions, units)
        self.dimensions = tuple(dimensions)
        self.units = units
        self.structure = structure if structure is not None else mixture_structure(dimensions, units)
        self.context = PipelineContext(backend="torch", semiring="lse-sum")
        self.active = [i for i, size in enumerate(dimensions) if size > 1]
        physical = {logical: i for i, logical in enumerate(self.active)}
        layers, edges, sharing = [], {}, {}

        def compile_node(node):
            kind = node.get("kind")
            if kind == "shared":
                if set(node) != {"kind", "id", "child"} or not isinstance(node["id"], str) or not node["id"]:
                    raise ValueError("A shared subdistribution requires a definition")
                key, child = node["id"], node["child"]
                if key in sharing:
                    original, built = sharing[key]
                    if child != original:
                        raise ValueError("Shared circuit definitions differ")
                    return built
                built = compile_node(child)
                sharing[key] = child, built
                return built
            if kind == "one" and set(node) == {"kind"}:
                return set(), None
            if kind in {"category", "indicator"}:
                fields = {"kind", "variable"} | ({"value"} if kind == "indicator" else set())
                i = node.get("variable")
                if set(node) != fields or type(i) is not int or not 0 <= i < len(dimensions):
                    raise ValueError("Invalid categorical variable")
                size = dimensions[i]
                probs = None
                if kind == "indicator":
                    v = node["value"]
                    if type(v) is not int or not 0 <= v < size:
                        raise ValueError("Indicator outside the declared domain")
                    if size > 1:
                        point = np.zeros((1, size), dtype=np.float32)
                        point[0, v] = 1
                        probs = Parameter.from_input(ConstantParameter(1, size, value=point))
                if size == 1:
                    return {i}, None
                layer = CategoricalLayer(Scope([physical[i]]), 1, num_categories=size, probs=probs)
                layers.append(layer)
                return {i}, layer
            if kind not in {"sum", "product"} or set(node) != {"kind", "children"}:
                raise ValueError("Unsupported circuit node")
            children = node["children"]
            if not isinstance(children, list) or len(children) < 2:
                raise ValueError("Sum and product require at least two operands")
            built = [compile_node(child) for child in children]
            scopes = [scope for scope, _ in built]
            union = set().union(*scopes)
            actual = [layer for _, layer in built if layer is not None]
            if kind == "sum":
                if not all(scope == union for scope in scopes):
                    raise ValueError("Sum operands have different scopes")
                if not actual:
                    return union, None
                layer = SumLayer(1, 1, arity=len(actual), weight=normalized((1, len(actual))))
            else:
                if not all(scopes) or sum(map(len, scopes)) != len(union):
                    raise ValueError("Product operands must be a partition")
                if len(actual) < 2:
                    return union, actual[0] if actual else None
                layer = HadamardLayer(1, arity=len(actual))
            layers.append(layer)
            edges[layer] = actual
            return union, layer

        scope, root = compile_node(self.structure)
        if scope != set(range(len(dimensions))):
            raise ValueError("The circuit root does not cover the variable schema")
        self.compiled = None if root is None else self.context.compile(Circuit(layers, edges, [root]))
        self.views = {(): self.compiled}

    def integrated(self, missing):
        circuit = self.views.get(missing)
        if circuit is None:
            circuit = self.context.integrate(self.compiled, scope=Scope(missing))
            # New integrated constants are compiled at the default dtype,
            # including when HMC has already converted the source to float64.
            parameter = next((p for p in self.compiled.parameters() if p.is_floating_point()), None)
            if parameter is not None:
                circuit.to(dtype=parameter.dtype)
            self.views[missing] = circuit
        return circuit

    def log_mass(self, rows):
        if not rows:
            return torch.empty(0, dtype=torch.float64)
        if self.compiled is None:
            return torch.zeros(len(rows), dtype=torch.float64)
        rows = [[row[i] for i in self.active] for row in rows]
        groups = defaultdict(list)
        for index, row in enumerate(rows):
            groups[tuple(col for col, value in enumerate(row) if value is None)].append(
                index
            )
        result = [None] * len(rows)
        for missing, indexes in groups.items():
            circuit = self.integrated(missing)
            inputs = None if len(missing) == len(self.active) else torch.tensor(
                [[0 if value is None else value for value in rows[index]] for index in indexes],
                dtype=torch.long,
            )
            if self.frozen_query:
                values = QueryMass(circuit, inputs)().expand(len(indexes))
            elif inputs is None:
                values = circuit().reshape(1).expand(len(indexes))
            else:
                values = circuit(inputs).reshape(-1)
            for index, value in zip(indexes, values, strict=True):
                result[index] = value
        return torch.stack(result)

    def mass(self, rows):
        return self.log_mass(rows).exp()

    def artifact(self):
        parameters = {
            name: value.detach().tolist()
            for name, value in (self.compiled.state_dict() if self.compiled is not None else {}).items()
        }
        return {
            "structure": self.structure,
            "format": "normalized-categorical-circuit-v2",
            "dimensions": list(self.dimensions),
            "units": self.units,
            "parameters": parameters,
        }

    @classmethod
    def restore(cls, artifact):
        validate_shape(artifact["dimensions"], artifact["units"])
        if artifact.get("format") != "normalized-categorical-circuit-v2":
            raise ValueError("Unknown circuit structure")
        model = cls(artifact["dimensions"], artifact["units"], artifact["structure"])
        expected = model.compiled.state_dict() if model.compiled is not None else {}
        data = artifact["parameters"]
        if set(data) != set(expected):
            raise ValueError("Circuit parameter layout mismatch")
        state = {
            name: torch.as_tensor(data[name], dtype=tensor.dtype)
            for name, tensor in expected.items()
        }
        if not all(
            torch.all(torch.isfinite(tensor)).item() for tensor in state.values()
        ):
            raise ValueError("Non-finite circuit parameter")
        trainable = {name for name, parameter in model.compiled.named_parameters() if parameter.requires_grad} if model.compiled is not None else set()
        for name, tensor in state.items():
            if tensor.shape != expected[name].shape:
                raise ValueError("Circuit parameter shape mismatch")
            if name not in trainable and not torch.equal(tensor, expected[name]):
                raise ValueError("Circuit artifact changes a fixed structural buffer")
        if model.compiled is not None:
            model.compiled.load_state_dict(state, strict=True)
        return model


def validate_shape(dimensions, units):
    if not isinstance(dimensions,(list, tuple)) or not all(
        type(size) is int and size >= 1 for size in dimensions
    ):
        raise ValueError("Each categorical domain must be nonempty")
    if type(units) is not int or units <= 0:
        raise ValueError("Invalid mixture width")


def checked_row(row, dimensions):
    if len(row) != len(dimensions):
        raise ValueError("Wrong categorical feature width")
    for value, size in zip(row, dimensions, strict=True):
        if value is not None and (type(value) is not int or not 0 <= value < size):
            raise ValueError("Illegal observed category")
    return tuple(row)


def encode_training(samples, dimensions):
    seen = {}
    for sample in samples:
        ref = sample["event"]
        row = checked_row(sample["values"], dimensions)
        if not isinstance(ref, str) or not ref:
            raise ValueError("Circuit sample lacks a confirmed event identity")
        if ref in seen and seen[ref] != row:
            raise ValueError("Conflicting sample encodings for one event")
        seen[ref] = row
    return seen


def numeric_state(value):
    if isinstance(value, torch.Tensor):
        return {"tensor": value.detach().tolist(), "dtype": str(value.dtype)}
    if isinstance(value, dict):
        return {str(key): numeric_state(val) for key, val in value.items()}
    if isinstance(value, (tuple, list)):
        return [numeric_state(item) for item in value]
    return value


def restore_optimizer(optimizer, snapshot):
    def unpack(value):
        if isinstance(value, dict) and set(value) == {"tensor", "dtype"}:
            dtypes = {
                "torch.float32": torch.float32,
                "torch.float64": torch.float64,
                "torch.int64": torch.int64,
                "torch.int32": torch.int32,
            }
            return torch.tensor(value["tensor"], dtype=dtypes[value["dtype"]])
        if isinstance(value, dict):
            return {key: unpack(item) for key, item in value.items()}
        if isinstance(value, list):
            return [unpack(item) for item in value]
        return value

    state = unpack(snapshot)
    state["state"] = {int(key): value for key, value in state["state"].items()}
    optimizer.load_state_dict(state)


def stable_bytes(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def supported_assignment(node, row):
    kind = node["kind"]
    if kind == "indicator":
        value = row[node["variable"]]
        return value is None or value == node["value"]
    if kind == "shared":
        return supported_assignment(node["child"], row)
    if kind == "sum":
        return any(supported_assignment(child, row) for child in node["children"])
    if kind == "product":
        return all(supported_assignment(child, row) for child in node["children"])
    return True


def train(payload):
    dimensions, units = payload["dimensions"], payload["units"]
    validate_shape(dimensions, units)
    seen = encode_training(payload["samples"], dimensions)
    rows = [row for row in seen.values() if any(value is not None for value in row)]
    if not rows and (dimensions or not seen):
        return {"status": "unknown", "reason": "no_observed_samples"}
    if not dimensions:
        rows = list(seen.values())
    steps = payload["steps"]
    if type(steps) is not int or steps <= 0:
        raise ValueError("Training requires a positive number of Adam steps")
    policy = payload.get("policy", {"optimizer":"adam","rate":0.05,"threads":1,"device":"cpu"})
    if set(policy) != {"optimizer","rate","threads","device"} or policy["optimizer"] != "adam" or policy["device"] != "cpu":
        raise ValueError("Unsupported circuit training policy")
    if type(policy["threads"]) is not int or policy["threads"] <= 0 or not math.isfinite(policy["rate"]) or policy["rate"] <= 0:
        raise ValueError("Invalid circuit training policy")
    seed = payload.get("seed",0)
    torch.manual_seed(seed)
    torch.set_num_threads(policy["threads"])
    structure = payload.get("structure", mixture_structure(dimensions, units))
    config = {"schema":payload.get("schema_sha256"),"structure":structure,"policy":policy,"seed":seed}
    prior = payload.get("resume")
    training = hashlib.sha256(stable_bytes([list(seen.items()),config])).hexdigest()
    if prior is None:
        model = Mixture(dimensions, units, structure)
    else:
        if prior["training_sha256"] != training:
            raise ValueError("A changed encoding requires a complete new fit")
        model = Mixture.restore(prior["artifact"])
        if model.dimensions != tuple(dimensions) or model.units != units or model.structure != structure:
            raise ValueError("Training resume geometry changed")
    refuted = [event for event, row in seen.items() if not supported_assignment(structure, row)]
    if refuted:
        return {"status": "conflict", "reason": "outside_declared_structural_support", "read_events": refuted}
    params = [] if model.compiled is None else [p for p in model.compiled.parameters() if p.requires_grad]
    optimizer = torch.optim.Adam(params, lr=policy["rate"]) if params else None
    if prior is not None and optimizer is not None:
        restore_optimizer(optimizer, prior["optimizer"])
    for _ in range(steps):
        if optimizer is not None:
            optimizer.zero_grad(set_to_none=True)
        likelihood = model.log_mass(rows)
        if not torch.all(torch.isfinite(likelihood)).item():
            return {"status": "unknown", "reason": "nonfinite_likelihood"}
        loss = -likelihood.mean()
        if optimizer is None:
            break
        loss.backward()
        optimizer.step()
    restored_artifact = model.artifact()
    normalization = float(model.mass([[None] * len(dimensions)])[0].detach())
    if not math.isclose(normalization, 1.0, rel_tol=1e-6):
        return {"status": "unknown", "reason": "normalization_failed"}
    return {
        "status": "fitted",
        "sample_count": len(seen),
        "events": list(seen),
        "training_sha256": training,
        "negative_log_likelihood": float(loss.detach()),
        "artifact": restored_artifact,
        "optimizer": numeric_state(optimizer.state_dict()) if optimizer is not None else {},
        "training_policy": config,
        "completed_steps": steps + (prior["completed_steps"] if prior is not None else 0),
        "normalization": normalization,
        "parameter_sha256": hashlib.sha256(stable_bytes(restored_artifact)).hexdigest(),
    }


def conditional_columns(row, target):
    targets = [target] if type(target) is int else target
    if not isinstance(targets, list) or not targets or any(
        type(i) is not int or not 0 <= i < len(row) or row[i] is not None for i in targets
    ) or len(set(targets)) != len(targets):
        raise ValueError("Conditional targets must be distinct unbound columns")
    return targets


def conditional(model, evidence, target):
    row = list(checked_row(evidence, model.dimensions))
    targets = conditional_columns(row, target)
    with torch.no_grad():
        if not supported_assignment(model.structure, row):
            return {"status": "out_of_domain", "reason": "structurally_unsupported_input"}
        denominator = float(model.log_mass([row])[0])
        if not math.isfinite(denominator):
            return {"status": "unknown", "reason": "nonfinite_input_log_mass"}
        assignments = []
        for values in product(*(range(model.dimensions[i]) for i in targets)):
            assignment = row.copy()
            for i, value in zip(targets, values, strict=True):
                assignment[i] = value
            assignments.append(assignment)
        structural = [supported_assignment(model.structure, a) for a in assignments]
        logs = model.log_mass(assignments).detach().double().tolist()
        return conditioned_values(denominator, structural, logs)


def conditioned_values(denominator, structural, logs):
    # CirKit may encode categorical indicator zeros with a finite log floor.
    # The compiled tree proves those zeros exactly. The remaining mass must
    # still independently normalize to one on the actual conditioning input.
    if any(admitted and not math.isfinite(logp) for admitted, logp in zip(structural, logs, strict=True)):
        return {"status": "unknown", "reason": "nonfinite_admissible_log_mass"}
    conditioned = [value - denominator if allowed else None for allowed, value in zip(structural, logs, strict=True)]
    probabilities = [math.exp(value) if value is not None else 0.0 for value in conditioned]
    total = sum(probabilities)
    if not math.isclose(total, 1.0, rel_tol=2e-5):
        return {"status": "unknown", "reason": "inconsistent_marginal"}
    # A representable log likelihood can have an unrepresentable linear mass.
    # Only the Boolean support certificate is evidence of a structural zero.
    return {
        "status": "supported",
        "probabilities": [value / total for value in probabilities],
        "log_probabilities": [value-math.log(total) if value is not None else None for value in conditioned],
        "structural_support": structural,
        "denominator": math.exp(denominator),
        "log_denominator": denominator,
    }


def checked_outcome_relation(observed, dimensions):
    if isinstance(observed, dict):
        if set(observed) != {"disjoint"} or not isinstance(observed["disjoint"], list):
            raise ValueError("An event relation requires a list of disjoint target assignments")
        alternatives = observed["disjoint"]
    else:
        alternatives = [observed]
    assignments = []
    for values in alternatives:
        if not isinstance(values, list) or len(values) != len(dimensions):
            raise ValueError("Observed event must follow the declared target order")
        assignments.append(checked_row(values, dimensions))
    for index, left in enumerate(assignments):
        if any(all(x is None or y is None or x == y for x, y in zip(left, right, strict=True))
               for right in assignments[:index]):
            raise ValueError("Observed event alternatives overlap")
    return assignments


def conditional_event(model, evidence, target, observed):
    """Reduce a conjunction or a disjoint union without enumerating the target carrier."""
    row = list(checked_row(evidence, model.dimensions))
    columns = conditional_columns(row, target)
    alternatives = checked_outcome_relation(observed, [model.dimensions[i] for i in columns])
    joints = []
    for values in alternatives:
        joint = row.copy()
        for i, value in zip(columns, values, strict=True):
            joint[i] = value
        joints.append(joint)
    if not supported_assignment(model.structure,row):
        return {"status":"out_of_domain","reason":"structurally_unsupported_input"}
    admitted = [joint for joint in joints if supported_assignment(model.structure, joint)]
    with torch.no_grad():
        masses = model.log_mass([row, *admitted]).detach().double()
        denominator = float(masses[0])
        if not math.isfinite(denominator):
            return {"status":"unknown","reason":"nonfinite_input_log_mass"}
        value = None
        if admitted:
            if not bool(torch.isfinite(masses[1:]).all()):
                return {"status":"unknown","reason":"nonfinite_admissible_log_mass"}
            log_ratio = float(torch.logsumexp(masses[1:], dim=0))-denominator
            if not math.isfinite(log_ratio) or log_ratio>math.log1p(2e-5):
                return {"status":"unknown","reason":"invalid_conditioned_event_mass"}
            value = min(0.0,log_ratio)
    return {"status":"supported","probabilities":[math.exp(value) if admitted else 0.0],
            "log_probabilities":[value],"structural_support":[bool(admitted)]}


def event_probability(forecast):
    if forecast["status"]!="supported":
        return forecast
    return {**{k:v for k,v in forecast.items() if k not in (
                "probabilities","log_probabilities","structural_support","parameter_information")},
            "event_probability":forecast["probabilities"][0],
            "event_log_probability":forecast["log_probabilities"][0],
            "event_supported":forecast["structural_support"][0]}


@lru_cache(maxsize=8)
def restored_model(encoded):
    return Mixture.restore(json.loads(encoded))


def design_conditioning(model, row, random_columns):
    if not isinstance(random_columns,list) or len(set(random_columns))!=len(random_columns) or any(
        type(i) is not int or not 0<=i<len(row) or row[i] is None for i in random_columns
    ):
        raise ValueError("Random evidence must be distinct measured covariates")
    if not random_columns:
        return 0.0
    fixed=[None if i in random_columns else value for i,value in enumerate(row)]
    if not supported_assignment(model.structure,fixed):
        return None
    with torch.no_grad():
        full, denominator=model.log_mass([row,fixed]).tolist()
    return full-denominator if math.isfinite(full) and math.isfinite(denominator) else None


def query_model(payload):
    model = restored_model(stable_bytes(payload["artifact"]))
    target = payload["target"]
    evidence = payload["evidence"]
    random = payload.get("random_evidence", [[] for _ in evidence])
    events = payload.get("outcome_evidence",[None for _ in evidence])
    result=[]
    for row, columns, observed in zip(evidence,random,events,strict=True):
        forecast=conditional(model,row,target) if observed is None else conditional_event(model,row,target,observed)
        if forecast["status"]=="out_of_domain" and columns:
            fixed=[None if i in columns else value for i,value in enumerate(row)]
            if supported_assignment(model.structure,fixed):
                forecast={"status":"excluded_by_evidence","reason":"structurally_impossible_random_evidence"}
        if forecast["status"]=="supported":
            weight=design_conditioning(model,row,columns)
            if weight is None:
                forecast={"status":"unknown","reason":"random_evidence_mass_unavailable"}
            else:
                forecast["log_evidence"]=weight
        result.append(forecast if observed is None else event_probability(forecast))
    return {"status":"supported","rows":result}
