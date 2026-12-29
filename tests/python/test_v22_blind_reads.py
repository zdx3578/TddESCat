"""破坏离线对照，不给在线进程任何参考编号或答案。"""

from copy import deepcopy
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_blind_reads import Measurements, parse_table, resolution, trajectories


class BlindExperiments(unittest.TestCase):
    def test_manual_reference_is_not_imported_by_learning(self):
        root = Path(__file__).resolve().parents[2]
        for path in list((root/"julia/TddESCat/src").glob("Generated*.jl")) + [
            root/"scripts/v22_generated_reads.py", root/"scripts/v22_reader_branches.py",
            root/"scripts/v22_partial_roles.py", root/"tests/bench/v22_partial_roles.jl",
            root/"scripts/v22_transfer_scope.py", root/"scripts/v22_transfer_plan.py",
            *list((root/"tests/bench").glob("v22_transfer_*.jl"))
        ]:
            source = path.read_text()
            for forbidden in ("六十三个维度", "v22_blind_reads", "依赖图的可执行复算", "前提边"):
                self.assertNotIn(forbidden, source)

    def test_reversed_arrows_and_incomplete_tables_are_rejected(self):
        table = """## 1　One（视角）
| 维度与名称 | 直接前提 | 范畴组 | 构造 | 输出 |
| 01　A（甲） | 外部 | 01 | 试验 | 发生 |
| 02　B（乙） | 01 | 01 | 读出 | 计算 |
| 维度 | 直接消费者 | 触发 | 反馈到 | 测试 |
| 01　甲 | 02 | 域 | 02 | 交换 |
| 02　乙 | 尚无必需项 | 后果 | 01 | 删除 |
| 范畴组 | 名称 | 维度 |
| 01 | 组 | 01、02 |
"""
        ref = parse_table(table, sizes=(2, 1, 1, 1, 2))
        self.assertEqual(ref["dependencies"], {("甲", "乙")})
        self.assertEqual(ref["feedback"], {("甲", "乙"), ("乙", "甲")})
        for broken in (table.replace("外部", "02"), table.replace("02 | 域", "01 | 域"),
                       table.replace("01、02", "02"), table.replace("01 | 读出", "02 | 读出")):
            self.assertRaises(ValueError, parse_table, broken, sizes=(2, 1, 1, 1, 2))

    def test_archived_commitment_and_tail_window_survive_independently(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            rows = [dict(step=1, before="a", event="b", boundary="continuous", action=[1, -1, -1])]
            fingerprint = sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            totals = dict(game="unit", actions=1, partial=False, trusted_source="archived_dispatch_only",
                          commitments=fingerprint, windows=[dict(first=1, last=1, checked=1, tail=True)])
            (path/"steps.json").write_text(json.dumps(rows))
            (path/"summary.json").write_text(json.dumps(totals))
            _, files = trajectories(path)
            self.assertEqual(files[0]["game"], "unit")
            for edit in (dict(commitments="revoked"), dict(partial=True), dict(windows=[]),
                         dict(generated_reads={"reused": 1})):
                (path/"summary.json").write_text(json.dumps(dict(totals, **edit)))
                self.assertRaises(ValueError, trajectories, path)

    def test_alternative_is_not_a_mandatory_dependency(self):
        ledger = Measurements()
        source = dict(kind="pixel", lag=0, replacement="alias", direct_collision=False, loss="output",
                      source="u", conflict="v", id="claim", count=2)
        ledger.impact(source, {"game": "g", "event": "e"})
        key = ("属性生成", "抽象粗细")
        self.assertEqual(resolution(ledger.dependencies, key)["status"], "uncovered")
        self.assertEqual(resolution(ledger.dependencies, tuple(reversed(key)))["status"], "no_opportunity")
        ledger.impact(dict(source, replacement=None), {"game": "g", "event": "f"})
        self.assertEqual(resolution(ledger.dependencies, key)["status"], "equivalent")
        self.assertEqual(resolution(ledger.dependencies, key)["example"]["event"], "f")

    def test_distinguish_collision_trigger_from_key_deletion(self):
        ledger = Measurements()
        site = dict(kind="pixel", lag=1, replacement=None, direct_collision=False, loss="output", source="p",
                    conflict="q", id="claim", count=1, lag_origin=["first", "second"])
        where = {"game": "g", "event": "later"}
        ledger.impact(site, where)
        self.assertEqual(resolution(ledger.dimensions, "状态记忆")["status"], "partial")
        self.assertRaises(ValueError, ledger.impact, dict(site, lag_origin=None), where)
        ledger.impact(dict(site, direct_collision=True), where)
        self.assertEqual(resolution(ledger.dimensions, "状态记忆")["status"], "equivalent")

    def test_semantic_alignment_requires_different_measured_values(self):
        ledger = Measurements()
        source = dict(kind="pixel", lag=0, replacement=None, direct_collision=False, loss="output",
                      source="old", conflict="other", id="claim", count=1, measured=[1, 0], value=1,
                      priors=[2, 2], outputs=[3, 4], lost_supports=1, complete=True)
        where = dict(game="g", event="action", step=3)
        ledger.impact(source, where)
        self.assertEqual(resolution(ledger.dependencies, ("参照系", "属性生成"))["status"], "equivalent")
        self.assertEqual(resolution(ledger.dependencies, ("发生身份", "证据来源"))["status"], "equivalent")
        self.assertRaises(ValueError, ledger.impact, dict(source, measured=[1, 1]), where)
        self.assertRaises(ValueError, ledger.impact, dict(source, outputs=[3, 3]), where)
        self.assertRaises(ValueError, ledger.impact, dict(source, lost_supports=0), where)
        incomplete = Measurements()
        incomplete.impact(dict(source, complete=False), where)
        self.assertEqual(resolution(incomplete.dependencies, ("属性生成", "抽象粗细"))["status"], "partial")

    def test_ordered_pair_needs_one_endpoint_and_two_different_intermediates(self):
        ledger = Measurements()
        pair = dict(points=[[0, 0], [2, 0]], phase=1, prior=1, endpoint=1, observed=[2, 1])
        hidden = dict(point=[0, 0], phase=1, prior=1, endpoint=1, observed=2)
        case = dict(event="a", equal_frames=True, hidden=hidden, pair=pair)
        where = dict(game="g", event="a", step=1)
        ledger.window(case, where)
        self.assertEqual(resolution(ledger.dependencies, ("时序与相位", "组成尺度"))["status"], "equivalent")
        self.assertRaises(ValueError, ledger.window, dict(case, pair=dict(pair, observed=[1, 1])), where)
        self.assertRaises(ValueError, ledger.window, dict(case, event="later"), where)
        self.assertRaises(ValueError, ledger.window, dict(case, hidden=dict(hidden, endpoint=2)), where)

    def test_notification_needs_processing_and_later_use_at_another_prefix(self):
        feedback = dict(received=[dict(id="r", source="a", loss="b", scope="s", sites=[1])], processed=[], reused=[])
        revision = dict(received=[], processed=[dict(notice="r", loss="b", revision="v", processed="c",
                                                     guard=[0, 0, 1])], reused=[])
        use = dict(received=[], processed=[], reused=[dict(notice="r", loss="b", revision="v", processed="c",
                                                           event="d", actual=[1], sites=[1], without=2,
                                                           predicted=1, improved=1, regressed=0)])
        key = ("抽象粗细", "属性生成")
        ledger = Measurements()
        ledger.notice(feedback, dict(game="g", event="b", step=2))
        self.assertEqual(resolution(ledger.feedback, key)["status"], "partial")
        self.assertRaises(ValueError, ledger.notice, use, dict(game="g", event="d", step=4))
        ledger.notice(revision, dict(game="g", event="c", step=3))
        damaged = deepcopy(use)
        damaged["reused"][0]["without"] = 1
        self.assertRaises(ValueError, ledger.notice, damaged, dict(game="g", event="d", step=4))
        ledger.notice(use, dict(game="g", event="d", step=4))
        self.assertEqual(resolution(ledger.feedback, key)["status"], "equivalent")
        self.assertRaises(ValueError, ledger.notice, use, dict(game="g", event="d", step=4))


if __name__ == "__main__":
    unittest.main()
