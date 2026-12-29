"""Run the diagnostic reader with exactly the public validator's import roots."""
from pathlib import Path
import subprocess
import sys
import unittest


class CircuitAudit(unittest.TestCase):
    def test_all_draws_and_every_assignment_in_one_panel(self):
        root = Path(__file__).resolve().parents[2]
        body = """
from pathlib import Path
import math, random, sys, copy
root = Path.cwd()
sys.path[:0]=[str(root/"python/src"),str(root)]
from tests.bench.v14_computation_process import enumerated, design_panel
from tddesc_compute.circuit_adapter import Mixture
random.seed(28)
# Mix repeated variables in disjoint summands with deterministic indicators,
# a singleton axis and non-monotone target order.
def atom(i):
    return dict(kind="category",variable=i)
def point(i,v):
    return dict(kind="indicator",variable=i,value=v)
def seq(*terms):
    return dict(kind="product",children=list(terms))
def add(*terms):
    return dict(kind="sum",children=list(terms))
shared=dict(kind="shared",id="x",child=atom(0))
dims=[3,2,1,3,2]
roots=[None, add(seq(shared,atom(1),atom(2),point(3,1),atom(4)),
                 seq(shared,atom(1),atom(2),point(3,2),point(4,0)))]
for structure in roots:
    m=Mixture(dims,2,structure)
    art=m.artifact()
    layout=[]
    size=0
    for name,t in m.compiled.named_parameters():
        if t.requires_grad:
            size+=t[..., :-1].numel()
            layout.append(dict(parameter=name,reference=t.shape[-1]-1,shape=list(t.shape)))
    fixtures=dict(layout=layout,chains=[dict(draws=[[random.uniform(-3,3) for _ in range(size)]
                                                      for _ in range(n)]) for n in (3,4)])
    for targets,missing in [((4,3),False),((3,),True),((3,2,4),True),((1,3),True)]:
        evidence=[(i,None if missing else 0,None,None,None) for i in range(dims[0])]
        keys=[("a","post",ev,targets,()) for ev in evidence]
        panel=dict(design_panel(art,fixtures,keys))
        assert set(panel)==set(keys)
        for key in keys:
            expected=enumerated(art,fixtures,list(key[2]),list(targets),[])
            result=panel[key]
            assert result[4:]==expected[4:]
            for a,b in zip([*result[0],result[1],result[2],*result[3]],
                           [*expected[0],expected[1],expected[2],*expected[3]],strict=True):
                assert math.isclose(a,b,abs_tol=1e-12,rel_tol=1e-12),(a,b)
        assert dict(design_panel(art,fixtures,list(reversed(keys))))==panel
    for mutation in ("reference","dimension"):
        invalid=copy.deepcopy(fixtures)
        if mutation=="reference":
            invalid["layout"][0]["reference"]+=1
        else:
            for c in invalid["chains"]:
                for draw in c["draws"]: draw.append(0.)
        try:
            list(design_panel(art,invalid,keys))
        except ValueError:
            pass
        else:
            raise AssertionError("accepted changed draw")
# Exercise the complete normalization pass, including support masks,
# randomized evidence, quotient and two projected subdomains.
from unittest.mock import patch
from tests.bench import v14_computation_process as audit
def compare(a,b):
    if isinstance(a,(list,tuple)):
        assert type(a)==type(b) and len(a)==len(b)
        for x,y in zip(a,b,strict=True):compare(x,y)
    elif isinstance(a,dict):
        assert set(a)==set(b)
        for k,v in a.items():compare(v,b[k])
    elif isinstance(a,float):
        assert math.isclose(a,b,abs_tol=1e-12,rel_tol=1e-12),(a,b)
    else:
        assert a==b
dims=[8,8,1,3,2]
model=Mixture(dims,2,roots[-1])
art=model.artifact()
layout=[]
size=0
for name,t in model.compiled.named_parameters():
    if t.requires_grad:
        size+=t[..., :-1].numel()
        layout.append(dict(parameter=name,reference=t.shape[-1]-1,shape=list(t.shape)))
post=dict(layout=layout,chains=[dict(draws=[[random.uniform(-3,3) for _ in range(size)] for _ in range(4)])])
for full in (False,True):
    for evidence,randomized in [([None,None,None,None,None],[]),([4,2,0,None,None],[1]),([2,6,0,None,None],[])]:
        args=art,post,evidence,[4,3],randomized
        kw=dict(verify_full_mass=full,quotient=(0,(0,1)),coordinate_projections=((0,),(1,0)),
                query_fibres=(((0,1,2),(3,4,5)),))
        with patch.object(audit,"assignment_plan",return_value=None):
            expected=enumerated(*args,**kw)
        actual=enumerated(*args,**kw)
        compare(actual,expected)
        with (patch.object(audit,"factor_large_domain",return_value=True),
              patch.object(Mixture,"integrated",side_effect=AssertionError("unexpected solver marginal"))):
            compare(enumerated(*args,**kw),expected)
# The exact distributive calculation also supplies event updates and
# repeated predictions, even if some outcomes are structurally impossible.
post["policy"]=dict(min_ess=1,max_probability_mcse=1.,max_rhat=20.)
for obs in ([4,2,0,None,None],[None,7,None,None,None]):
    args=art,post,obs,[4,3],[1]
    for observed in ([2,4],[0]):
        options=dict(event_cells=observed,repeat_prediction=True,verify_full_mass=True)
        baseline=enumerated(*args,**options)
        with patch.object(audit,"factor_large_domain",return_value=True):
            compare(enumerated(*args,**options),baseline)
# With 2^39 assignments, an unobserved independent axis has total mass 1.
# The last physical input is fixed by an indicator, rather than by the
# solver's reported support. Two targets in reverse order, one shared
# family, and two competing product terms exercise both circuit laws.
wide=[2]*40
shared=dict(kind="shared",id="context",child=seq(*[atom(i) for i in range(1,39)]))
shape=add(seq(atom(0),shared,point(39,0)),seq(atom(0),shared,point(39,0)))
m=Mixture(wide,2,shape)
table=m.artifact()
layout=[]
size=0
for name,t in m.compiled.named_parameters():
    if t.requires_grad:
        size+=t[..., :-1].numel()
        layout.append(dict(parameter=name,reference=t.shape[-1]-1,shape=list(t.shape)))
widepost=dict(layout=layout,chains=[dict(draws=[[0.]*size for _ in range(n)]) for n in (3,4)])
args=table,widepost,[1]+[None]*39,[39,1],[0]
with (patch.object(Mixture,"log_mass",side_effect=AssertionError("expanded complete product")),
      patch.object(Mixture,"integrated",side_effect=AssertionError("called production integral"))):
    row=enumerated(*args,verify_full_mass=True)
    compare(row[0],[.5,.5,0.,0.])
    compare(row[1],0.)
    compare(row[2],-math.log(2))
    assert row[4]==[True,True,False,False]
    for mutation in ("size","alias","shape","reference","omit","nan","zero"):
        invalid=copy.deepcopy(widepost)
        if mutation=="alias":invalid["layout"][1]=invalid["layout"][0].copy()
        if mutation=="size":invalid["chains"][1]["draws"][0].append(0.)
        if mutation=="shape":invalid["layout"][1]["shape"]=[2]
        if mutation=="reference":invalid["layout"][1]["reference"]=True
        if mutation=="omit":invalid["layout"].pop()
        if mutation=="nan":invalid["chains"][0]["draws"][1][0]=math.nan
        if mutation=="zero":invalid["chains"][0]["draws"][1][0]=-10000.
        try:
            enumerated(table,invalid,*args[2:])
        except ValueError:
            pass
        else:
            raise AssertionError("accepted broken sample "+mutation)
# A large uniform joint also admits an analytic conditioning check without
# posterior draws. Both categories remain possible for every unbound axis.
import torch
base=Mixture([2]*20,1)
with torch.no_grad():
    for param in base.compiled.parameters():
        if param.requires_grad:param.fill_(0.)
compare(enumerated(base.artifact(),None,[None]*20,[4,2],[],verify_full_mass=True)[0],[.25]*4)
# An impossible indicator cell still has a checked numeric value.
x,support=audit.assignment_inputs(torch,model,art,[[1,1,0,0,1]])
assert not support.any()
try:
    audit.checked_mass(torch,lambda inputs: torch.zeros(1),x,support)
except ValueError as e:
    assert "Impossible" in str(e)
else:
    raise AssertionError("ignored non-negligible impossible mass")
"""
        check = subprocess.run([sys.executable, "-I", "-B", "-c", body], cwd=root, capture_output=True,
                               text=True, timeout=150)
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_native_reader_without_compute_daemon_or_pythonpath(self):
        root = Path(__file__).resolve().parents[2]
        body = """
from pathlib import Path
import sys
root=Path.cwd()
sys.path[:0]=[str(root/"python/src"),str(root)]
from scripts.v14_public_validation import audit_game
from tests.bench.v14_computation_process import enumerated
assert "torch" not in sys.modules
from tddesc_compute import circuit_adapter as adapter
assert Path(adapter.__file__).resolve().parent == root/"python/compute/src/tddesc_compute"
artifact=adapter.Mixture([2,2],2).artifact()
values=enumerated(artifact, None, [0,None], [1], [])
assert len(values)==6 and len(values[0])==2 and abs(sum(values[0])-1)<1e-6 and all(values[4])
from tests.bench.v14_computation_process import public_phase_contract, design_information, digest
import hashlib,json
schema=[dict(phase="before"),dict(phase="receipt")]
phase=public_phase_contract(schema)
policy=dict(prior="test",prior_scale=1)
samples=[dict(event="source",values=[0,1])]
job=dict(schema=schema,targets=[2],posterior_contract=phase,schema_digest="schema",
         samples=samples,fitting=dict(posterior=policy,backend=dict(threads=1)))
payload=dict(artifact=artifact,samples=samples,contract=phase,schema_sha256="schema",
             prior=policy,format="conditional-pc-hmc/v2")
target=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
post=dict(contract=phase,format=payload["format"],schema_sha256="schema",target=target,
          sample_events=["source"],observed_events=["source"],threads=1,policy=policy,status="qualified",chains=[])
model=dict(job=job,members={"a":dict(artifact="art",posterior="post",parameter_status="qualified")})
blobs=dict(model=model,post=post,art={"artifact":artifact})
members=[dict(id="a",posterior_ref="post",weight=1.0)]
axes=dict(scope="x",metric="structure_and_parameter_information",targets=[2],covered_members=members)
design=dict(**axes,comparison_domain=digest(axes),conditions=[0],random=[],posterior_contract=phase,
            model_ref="model",unit="nats",qualification="model_domain_estimate",unresolved=False,
            declared_model_information=0.,value=0.)
cache={}
assert design_information(design,blobs.__getitem__,cache)==0.
assert design_information(design,blobs.__getitem__,cache)==0. and len(cache)==1
key=next(iter(cache))
cache[key]=(*cache[key][:-1],[[0]])
try:
    design_information(design,blobs.__getitem__,cache)
except ValueError as exc:
    assert "Projected posterior" in str(exc)
else:
    raise AssertionError("cross-projection credit")
"""
        check = subprocess.run([sys.executable, "-I", "-B", "-c", body], cwd=root, capture_output=True,
                               text=True, timeout=150)
        self.assertEqual(check.returncode, 0, check.stderr)
