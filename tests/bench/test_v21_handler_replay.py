import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_handler_replay import check_code, check_signature, decide, digest, CONDITIONS, verify


class HandlerContract(unittest.TestCase):
    def test_illegal_program(self):
        for code in ([dict(test="closed", left=1, right=1)], [dict(test="execute", left=0, right=0)],
                     [dict(test="yes", left=0, right=1)], []):
            with self.assertRaises(ValueError):
                decide(code, CONDITIONS[0], 1, "end")

    @unittest.skipUnless(os.getenv("TDDE_HANDLER_REPLAY"), "Requires original public path queries")
    def test_public_inputs(self):
        public, source, result = map(Path, os.environ["TDDE_HANDLER_REPLAY"].split(":"))
        data = json.loads(result.read_bytes())
        stats = verify(public, source, data)
        self.assertGreater(stats["later"]["short"], 0)
        evidence = data["evidence"]
        trial = evidence["rejected"][0]
        trial["actual"] = trial["witness"]["reply"]
        with self.assertRaises(ValueError):
            check_code(evidence)
        signature = evidence["signature"]
        signature["category"] = "shared_reply"
        with self.assertRaises(ValueError):
            check_signature(signature, {x["base"][0] for x in signature["calls"]})
        evidence = json.loads(result.read_bytes())["evidence"]
        program = evidence["program"]
        program.pop("definition")
        program["plan"]["remove"] = "ignore"
        program["definition"] = digest(program)
        with self.assertRaises(ValueError):
            check_code(evidence)


if __name__ == "__main__":
    unittest.main()
