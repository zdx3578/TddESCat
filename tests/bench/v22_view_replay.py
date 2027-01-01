"""An exclusion index changes scoring only. No program crosses a file boundary."""
from collections import Counter, defaultdict
import json
import sys
from pathlib import Path
from tests.bench.v22_view_construction import grade, external_inputs


def replay_all(index, root):
    order = ("final", "binding", "first", "second", "third", "relative")
    prior = set()
    combined = defaultdict(Counter)
    batches = {}
    for batch in order:
        catalog = index[batch]
        folder = root / catalog["directory"]
        result = grade(folder, catalog, prior)
        prior.update(external_inputs(folder, catalog))
        for group, counts in result["records"].items():
            combined[group].update(counts)
        batches[batch] = result
        print(batch, result["records"]["new/combined"], file=sys.stderr, flush=True)
    return dict(order=order, batches=batches, total=combined, unique_inputs=len(prior))


if __name__ == "__main__":
    print(json.dumps(replay_all(json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])),
                     sort_keys=True, separators=(",", ":")))
