"""Retrieve real chronological digest columns, or check a Julia repack independently."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob
from scripts.v18_numeric_dispatch import digest_column
from scripts.v19_cognitive_pages import decoded_page


def originals(public):
    root = json.loads((public/"learning/cognitive-current.json").read_bytes())["manifest"]
    chain = []
    seen = set()
    while root:
        if root in seen:
            raise ValueError("Cyclic history")
        seen.add(root)
        manifest = json.loads(public_blob(public,root))
        chain.append(manifest)
        root = manifest["parent"]
    for m in reversed(chain):
        graph = m["graph"]
        cache = {}
        for page in m["changes"]["changed_pages"]:
            rows = decoded_page(graph["pages"][page-1],lambda key:public_blob(public,key),cache)
            for i,row in enumerate(rows):
                if not isinstance(row,list) or not row or row[0] != "digest_pairs":
                    continue
                slot = (page-1)*graph["page_size"] + i + 1
                if not isinstance(row[2],str):
                    raise ValueError("Replay expects a flat baseline")
                yield dict(slot=slot, digest=row[2], rows=len(row[3]))


def check(public, report, path):
    def blob(key):
        data = (path/"blobs"/key).read_bytes()
        if sha256(data).hexdigest()!=key:
            raise ValueError("Damaged repacked blob")
        return data
    count = 0
    for col in report["columns"]:
        original = public_blob(public,col["digest"])
        restored = digest_column(col["owner"],col["n"],blob)
        if original != restored or len(original)!=64*col["n"]:
            raise ValueError("Original key column changed")
        count += col["n"]
    return dict(columns=len(report["columns"]), keys=count)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public",type=Path)
    parser.add_argument("path",type=Path)
    parser.add_argument("--verify",type=Path)
    a=parser.parse_args()
    if a.verify:
        print(check(a.public,json.loads(a.path.read_bytes()),a.verify))
    else:
        rows=list(originals(a.public))
        print(len(rows),len({r["digest"] for r in rows}))
        with a.path.open("x") as file:
            json.dump(rows,file)
