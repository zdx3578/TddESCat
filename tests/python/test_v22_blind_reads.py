"""破坏离线对照，不给在线进程任何参考编号或答案。"""

from copy import deepcopy
from pathlib import Path
import unittest

from scripts.v22_blind_reads import Measurements, parse_table, resolution


class BlindExperiments(unittest.TestCase):
    def test_manual_reference_is_not_imported_by_learning(self):
        root = Path(__file__).resolve().parents[2]
        for path in list((root/"julia/TddESCat/src").glob("Generated*.jl")) + [
            root/"scripts/v22_generated_reads.py", root/"scripts/v22_reader_branches.py"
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
