"""Exact finite sums for independent audits of large categorical circuits.

Every leaf contributes its entire finite table. Disjoint product scopes and
equal sum scopes are checked again before distributing a sum over them.
No calls to the solver's query, integration or sampling routines.
"""
import math
from itertools import batched, product


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _plan(net, active, dims):
    from cirkit.backend.torch.layers.inner import TorchHadamardLayer, TorchSumLayer
    from cirkit.backend.torch.layers.input import TorchCategoricalLayer

    scopes, steps = {}, []
    for node in net.topological_ordering():
        children = tuple(net.layer_inputs(node))
        require(node.num_folds == node.num_output_units == 1, "Unexpected folded circuit")
        if isinstance(node, TorchCategoricalLayer):
            require(not children and node.scope_idx.numel() == 1, "Malformed categorical input")
            pos = node.scope_idx.item()
            require(type(pos) is int and 0 <= pos < len(active), "Wrong physical variable")
            axis = active[pos]
            require(node.num_categories == dims[axis] and node.probs is not None, "Wrong categorical axis")
            scope = {axis}
            steps.append((node, axis, (), node.probs))
        else:
            parts = [scopes[c] for c in children]
            require(len(parts) >= 2 and len(parts) == node.arity, "Wrong circuit arity")
            scope = set.union(*parts)
            if isinstance(node, TorchHadamardLayer):
                require(len(scope) == sum(map(len, parts)), "Product scopes overlap")
                weight = None
            else:
                require(isinstance(node, TorchSumLayer) and all(s == scope for s in parts),
                        "Sum scopes differ")
                weight = node.weight
            steps.append((node, None, children, weight))
        scopes[node] = scope
    root, = net.outputs
    require(scopes[root] == set(active), "Incomplete circuit scope")
    return steps, root


def _bound_layout(net, chain, draws):
    if len(draws) == 1 and draws[0] is None:
        return {}, 0
    offsets, at = {}, 0
    expected = []
    for name, param in net.named_parameters():
        if not param.requires_grad:
            continue
        size = param.shape[-1] - 1
        require(list(param.shape) == [1, 1, size+1], "Wrong categorical posterior shape")
        expected.append(dict(parameter=name, shape=list(param.shape), reference=size))
        offsets[param] = slice(at, at+size)
        at += size
    require(chain["layout"] == expected and all(
        type(item["reference"]) is int and all(type(n) is int for n in item["shape"])
        for item in chain["layout"]) and all(len(d) == at for d in draws), "HMC layout differs")
    return offsets, at


def _table(torch, param, count, offsets, sample):
    """The last category is the fixed reference in each posterior draw."""
    source, = param.parameters()
    if source in offsets:
        values = sample[:, offsets[source]]
        require(values.shape[1] == count-1, "Wrong HMC domain")
        probabilities = torch.softmax(torch.nn.functional.pad(values, (0, 1)), dim=1)
    else:
        probabilities = param().double().reshape(1, count)
    if source.requires_grad:
        require((probabilities > 0).all().item(), "Missing mass for a possible category")
    else:
        require(((probabilities == 0) | (probabilities == 1)).all().item(), "Changed indicator")
    totals = probabilities.sum(dim=1)
    require(torch.isfinite(totals).all().item() and (totals-1).abs().max().item() <= 2e-6,
            "Invalid local circuit normalization")
    return probabilities.log()


def _contract(torch, plan, dims, offsets, sample, columns):
    steps, root = plan
    values = {}
    for node, axis, children, param in steps:
        if axis is not None:
            table = _table(torch, param, dims[axis], offsets, sample)
            # The final column sums all categories for this axis, including
            # impossible indicator cells with exactly zero mass.
            totals = torch.logsumexp(table, dim=1, keepdim=True)
            values[node] = torch.cat((table, totals), dim=1)[:, columns[axis]]
        elif param is None:
            value = values[children[0]]
            for child in children[1:]:
                value = value + values[child]
            values[node] = value
        else:
            weights = _table(torch, param, len(children), offsets, sample)
            value = values[children[0]] + weights[:, :1]
            for i, child in enumerate(children[1:], 1):
                value = torch.logaddexp(value, values[child] + weights[:, i:i+1])
            values[node] = value
    return values[root]


def finite_sums(torch, model, chain, draws, evidence, targets, fixed, admitted):
    """Return a full marginal per target value, and the conditioning mass per draw."""
    dims = model.dimensions
    require(len(evidence) == len(fixed) == len(dims)
            and all(v is None or type(v) is int and 0 <= v < d for v, d in zip(evidence, dims, strict=True))
            and len(set(targets)) == len(targets)
            and all(type(i) is int and 0 <= i < len(dims) and evidence[i] is None for i in targets),
            "Invalid categorical evidence or target")
    net = model.compiled
    plan = _plan(net, model.active, dims)
    offsets, width = _bound_layout(net, chain, draws)
    cells = math.prod(dims[i] for i in targets)
    supported = []
    output = [[] for _ in draws]
    base = [None] * len(draws)
    # Keep temporary numeric tables bounded independently of virtual domain
    # size. Draws and output cells are never sampled or truncated.
    limit = max(1, 4194304 // (len(plan[0]) + len(dims)))
    panel = min(cells, 16384, max(1, int(limit**0.5)))
    portion = max(1, min(limit // (panel+2), 4194304 // max(width, 1)))
    points = product(*(range(dims[i]) for i in targets))
    with torch.no_grad():
        for block in batched(points, panel):
            rows = [[None]*len(dims), fixed]
            for p in block:
                row = list(evidence)
                for i, v in zip(targets, p, strict=True):
                    row[i] = v
                rows.append(row)
            valid = [admitted(model.structure, row) for row in rows]
            supported.extend(valid[2:])
            possible = torch.tensor(valid, dtype=torch.bool)
            columns = {i: torch.tensor([dims[i] if row[i] is None else row[i] for row in rows],
                                       dtype=torch.long) for i in model.active}
            for start in range(0, len(draws), portion):
                group = draws[start:start+portion]
                sample = torch.tensor(group, dtype=torch.float64) if offsets else None
                values = _contract(torch, plan, dims, offsets, sample, columns).expand(len(group), -1)
                require(torch.isfinite(values[:, possible]).all().item()
                        and torch.isneginf(values[:, ~possible]).all().item(), "Wrong structural support")
                require(values[:, 0].abs().max().item() <= 2e-6, "Complete circuit assignments do not normalize")
                for i, row in enumerate(values.tolist(), start):
                    base[i] = row[1]
                    output[i].extend(row[2:])
    return supported, list(zip(output, base, strict=True))
