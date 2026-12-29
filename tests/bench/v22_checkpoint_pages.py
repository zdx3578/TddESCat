"""Rebuild the logical page digest independently. Arguments are EXPECTED_SHA256 and directories."""
from hashlib import sha256
import json
from pathlib import Path
import resource
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.v19_cognitive_pages import decoded_page


def verify(root):
    manifest = json.loads((root / 'graph.json').read_bytes())
    blocks = {}
    files = set()

    def get(key):
        body = (root / 'blobs' / key).read_bytes()
        if sha256(body).hexdigest() != key:
            raise ValueError('Changed checkpoint blob')
        files.add(key)
        return body

    get(manifest["types"])
    digest = sha256(b'[')
    start = perf_counter()
    total = 0
    for i, descriptor in enumerate(manifest['pages']):
        rows = decoded_page(descriptor, get, blocks)
        if len(rows) != min(manifest['page_size'], manifest['nodes'] - total):
            raise ValueError('Truncated checkpoint page')
        if i:
            digest.update(b',')
        data = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode()
        digest.update(data[1:-1])
        total += len(rows)
    digest.update(b']')
    report = dict(directory=str(root), nodes=total, pages=len(manifest['pages']), files=len(files),
                  digest=digest.hexdigest(), elapsed=perf_counter()-start,
                  peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    print(json.dumps(report, sort_keys=True), flush=True)
    return report['digest']


if __name__ == '__main__':
    observed = {verify(Path(path)) for path in sys.argv[2:]}
    if observed != {sys.argv[1]}:
        raise ValueError('Logical checkpoint changed')
