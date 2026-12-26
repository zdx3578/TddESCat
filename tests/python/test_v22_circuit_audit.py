"""Run the diagnostic reader with exactly the public validator's import roots."""
from pathlib import Path
import subprocess
import sys
import unittest


class CircuitAudit(unittest.TestCase):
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
