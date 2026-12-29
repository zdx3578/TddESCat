"""Compile one frozen HMC likelihood without changing its public coordinates."""
from collections import defaultdict

from cirkit.pipeline import PipelineContext
from cirkit.symbolic.layers import SumLayer
from cirkit.symbolic.parameters import TensorParameter
import torch


def folded_coordinates(model, parameters, dimension):
    """Fold independent CirKit layers, keeping the original free-logit order.

    The circuit artifact, continuation positions, random draws, prior and
    Hamiltonian all use the unfolded order. A permutation is allowed only at
    the parameter/gradient boundary. Neither matching tensor shapes nor the
    traversal order of a folded graph identify a parameter.
    """
    source = model.context
    graph = source.get_symbolic_circuit(model.compiled)
    # Preserve the original reduction graph for shared subcircuits and nested
    # mixtures. In a tree with at most one sum, the only parallel arithmetic is
    # per-leaf normalization/selection and disjoint Hadamard products.
    if (len({p.shape for _, p in parameters}) == len(parameters)
            or sum(isinstance(layer, SumLayer) for layer in graph.layers) > 1
            or any(len(graph.layer_outputs(layer)) > 1 for layer in graph.layers)):
        return parameters, None
    context = PipelineContext(backend="torch", semiring="lse-sum", fold=True)
    # Compiling a second representation must not advance the worker's RNG.
    with torch.random.fork_rng(devices=[]):
        compiled = context.compile(graph).double()
    folded = [(name, v) for name, v in compiled.named_parameters() if v.requires_grad]
    offset = 0
    offsets = {}
    for _, tensor in parameters:
        offsets[id(tensor)] = offset
        offset += tensor[..., :-1].numel()
    slots = {id(p): torch.full(p[..., :-1].shape, -1, dtype=torch.long) for _, p in folded}
    # The pinned PipelineContext exposes the symbolic-to-physical map on its
    # TorchCompilerState. Resolve both compilations against the same node.
    for layer in graph.layers:
        for expression in layer.params.values():
            for node in expression.nodes:
                if not isinstance(node, TensorParameter):
                    continue
                old, i = source._compiler.state.retrieve_compiled_parameter(node)
                new, j = context._compiler.state.retrieve_compiled_parameter(node)
                original, = old.parameters()
                target, = new.parameters()
                if not original.requires_grad:
                    continue
                if i != 0 or original.shape[0] != 1 or original.shape[1:] != target.shape[1:]:
                    raise ValueError("Unexpected posterior parameter folding")
                start = offsets[id(original)]
                block = slots[id(target)][j]
                block.copy_(torch.arange(start, start+block.numel()).reshape(block.shape))
    order = torch.cat([slots[id(v)].reshape(-1) for _, v in folded])
    sorted_slots, inverse = torch.sort(order)
    if not torch.equal(sorted_slots, torch.arange(dimension)):
        raise ValueError("Posterior folds do not cover the original free coordinates exactly once")
    model.context = context
    model.compiled = compiled
    model.views = {(): compiled}
    return folded, (order, inverse)


class MassPlan:
    """Bind missing-variable groups once per request. Values are never cached."""

    def __init__(self, model, rows):
        groups = defaultdict(list)
        for index, row in enumerate(rows):
            active = [row[i] for i in model.active]
            missing = tuple(i for i, v in enumerate(active) if v is None)
            groups[missing].append((index, active))
        self.groups = []
        order = []
        for missing, group in groups.items():
            order.extend(i for i, _ in group)
            inputs = None if len(missing) == len(model.active) else torch.tensor(
                [[0 if v is None else v for v in row] for _, row in group], dtype=torch.long)
            self.groups.append((model.integrated(missing), inputs, len(group)))
        self.inverse = None if order == list(range(len(rows))) else torch.argsort(torch.tensor(order))

    def __call__(self):
        # Exactly one mass per original event, including repeated observations.
        parts = [
            circuit().reshape(1).expand(n) if inputs is None else circuit(inputs).reshape(-1)
            for circuit, inputs, n in self.groups
        ]
        result = parts[0] if len(parts) == 1 else torch.cat(parts)
        return result if self.inverse is None else result.index_select(0, self.inverse)
