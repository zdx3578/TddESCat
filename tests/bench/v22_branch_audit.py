"""Independent column certificates. No induction, Trial, dataset cache or SDK calls."""
from itertools import combinations
import json

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_operational import digest, require


IDENTITY = "807e1a31fb58f9e46ab18d416549ff0c0cbedcec6b5a2e3a9b7044a8ea9deb3e"
RECORD = ROOT/"docs/changelog/2026-12-29-认知能力自主构建/evidence/49-branch-identity.json"


def fingerprints(rows,labels,query):
    """Independent renaming of each column and of previously observed answers."""
    def equality(values):
        return [[j for j,v in enumerate(values) if v==x] for x in values]
    return digest(dict(columns=[equality(c) for c in zip(*rows,query,strict=True)],target=equality(labels)))


def certificate(rows,y,raw,q,seen):
    """Collapse columns with the same equality partition. No projected table lookup.

    The fixed head is always present. A training-pair disagreement is the
    obligation every successful global key must cover. An early-return
    prefix need only cover incompatible pairs with its particular witness.
    Other branches can always read all columns afterwards when the full
    support is functional.
    """
    require(len(rows)==len(y)==len(raw)>1 and all(len(r)==len(q) for r in rows)
            and all(len(f)==len(seen) for f in raw), "truncated screen or unsupported training table")
    pairs = [(i,j) for i,j in combinations(range(len(y)),2) if y[i]!=y[j] and rows[i][0]==rows[j][0]]
    # A relation is represented by the first row equivalent to each row.
    # Include the query in every relation, except for unobservable columns.
    classes = {}
    legal = 0
    readable = 0
    for j,column in enumerate(zip(*[(*r,*f) for r,f in zip(rows,raw)],(*q,*seen),strict=True)):
        if j==0 or -1 in column[:-1]:
            continue
        legal += 1
        readable += int(column[-1]!=-1)
        p = j if j<len(q) else len(q)-1-j
        key = (column[-1]!=-1,tuple(column.index(v) for v in column))
        if key not in classes:
            classes[key] = [p,0]
        classes[key][1] += 1
    extendable = all(any(c[i]!=c[j] for _,c in classes) for i,j in pairs)
    support = []
    for i,r in enumerate(rows):
        if r[0]!=q[0]:
            continue
        e = [(c,p,n) for (available,c),(p,n) in classes.items() if available and c[i]==c[-1]]
        compatible = len(e)
        blockers = []
        positions = []
        for a,b in pairs:
            field = next((p for c,p,n in e if c[a]!=c[b]),None)
            if field is None:
                blockers.append([a,b])
            elif not blockers:
                positions.append(field)
        support.append(dict(row=i,label=y[i],classes=compatible,columns=sum(n for c,p,n in e),
                            matched=not blockers,prefix=extendable and not any(i in p for p in blockers),
                            blockers=blockers,distinctions=positions))
    return dict(legal=legal,readable=readable,classes=len(classes),pairs=pairs,support=support,
                global_values=sorted({r["label"] for r in support if r["matched"]}),
                prefix_values=sorted({r["label"] for r in support if r["prefix"]}))


def compare_witness(proof,fact):
    require(proof["answers"]==fact["global_values"] and list(map(tuple,proof["pairs"]))==fact["pairs"] and
            len(proof["witnesses"])==len(fact["support"]), "changed answer or incomplete maximal masks")
    for emitted,computed in zip(proof["witnesses"],fact["support"],strict=True):
        target = computed["blockers"][0] if computed["blockers"] else None
        require(emitted==dict(row=computed["row"],columns=computed["distinctions"],collision=target),
                "false separation or invalid collision witness")


def role_matrix(rows,raw,q,screen,ports):
    def read(row,f,p):
        return row[p] if p>=0 else f[-p-1]
    return [tuple(read(r,f,p) for p in (0,*ports)) for r,f in zip([*rows,q],[*raw,screen],strict=True)]


def fixed_read(matrix,labels,program):
    require(sorted(map(abs,program))==list(range(1,len(matrix[0]))) and program[-1]>0,
            "untyped or incomplete program")
    selected = {0}
    q = matrix[-1]
    for instruction in program:
        j = abs(instruction)
        selected.add(j)
        if q[j]==-1:
            return
        if instruction>0:
            alternatives = {y for r,y in zip(matrix[:-1],labels,strict=True)
                            if all(r[k]==q[k] for k in selected)}
            if len(alternatives)==1:
                return next(iter(alternatives))


def root_identity():
    require(file_digest(RECORD)==IDENTITY, "changed registered witnesses")
    evidence = json.loads(RECORD.read_bytes())
    out = []
    learned = evidence["method"]["body"]["rule"]["program"]
    for witness in evidence["proofs"]:
        proof = witness["source"]
        x = proof["origins"]
        q = proof["probe"]
        seen = bytes.fromhex(proof["visible"])
        raw = [bytes.fromhex(f) for f in proof["raw"]]
        rows,y = x["rows"],x["labels"]
        require(len(seen)==4096 and len(raw)==len(y)==len(rows) and
                len(set(x["events"]+[proof["verified"],proof["test"]]))==len(rows)+2,
                "incomplete or overlapping source rows")
        local = certificate(rows,y,[b""]*len(raw),q,b"")
        full = certificate(rows,y,raw,q,seen)
        compare_witness(witness["certificates"]["local"],local)
        compare_witness(witness["certificates"]["full"],full)
        matrix = role_matrix(rows,raw,q,seen,witness["fields"])
        expected = fixed_read(matrix,y,learned)
        require(expected==proof["actual"] and not local["global_values"] and
                fixed_read(matrix,y,(-1,2)) is None and proof["actual"] in full["prefix_values"],
                "unrecovered teacher")
        out.append(dict(full,actual=proof["actual"],dynamic=expected,local=local,site=witness["spec"],
                        query=matrix[-1],rows=matrix[:-1],labels=y,
                        signature=fingerprints(matrix[:-1],y,matrix[-1])))
    return out
