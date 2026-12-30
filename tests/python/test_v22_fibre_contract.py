from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v22_fibre_contract import (FILES, contract_at, contract_from_files, contract_for_launch, session_protocol,
                                         require_payment_version)


ROOT = Path(__file__).resolve().parents[2]
OLD = "6863a8f51db69f175b6e9803cd818c16ac7cc235"


class MethodVersion(unittest.TestCase):
    def test_old_build_and_incomplete_new_build(self):
        self.assertEqual(contract_at(OLD), 4)
        self.assertEqual(contract_for_launch({"commit": OLD}), 4)
        self.assertRaises(ValueError,contract_for_launch,{"commit": OLD,"fibre_invention_version": 1})
        self.assertRaises(ValueError,contract_at,OLD,"a"*64)
        files = {p:(ROOT/p).read_bytes() for p in FILES}
        self.assertEqual(contract_from_files(files),8)
        for p in FILES:
            self.assertRaises(ValueError,contract_from_files,{**files,p:b""})
        self.assertEqual(session_protocol(4,{"frozen":False}),4)
        self.assertEqual(session_protocol(8,{"frozen":False,"fibre_invention_version":1}),8)
        self.assertEqual(session_protocol(8,{"frozen":True,"fibre_invention_version":0}),0)
        self.assertRaises(ValueError,session_protocol,8,{"frozen":False})
        self.assertRaises(ValueError,session_protocol,4,{"frozen":False,"fibre_invention_version":1})

    def test_no_version_self_selection(self):
        with patch("scripts.v22_fibre_contract.contract_at",return_value=8):
            self.assertEqual(contract_for_launch({"commit": OLD,"fibre_invention_version":1}), 8)
            for v in (0,"1",True,None,2):
                self.assertRaises(ValueError,contract_for_launch,{"commit":OLD,"fibre_invention_version":v})
        plan = {"generated_methods":{"version":8}}
        require_payment_version(8,plan,plan)
        for v in (1,2,3,4,5,6,7,None,True):
            self.assertRaises(ValueError,require_payment_version,8,{"generated_methods":{"version":v}},plan)
        self.assertRaises(ValueError,require_payment_version,4,plan,plan)
        self.assertRaises(ValueError,require_payment_version,0,plan,plan)
        self.assertRaises(ValueError,require_payment_version,8,{}, {})
        require_payment_version(8,{"isolated_probe":{}},{})
