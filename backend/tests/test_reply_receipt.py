"""办件答复回执场景测试：覆盖原号查询、补发去重、回执延迟、跨窗口领取与办件隔离。

用 stdlib unittest 编写，每个用例使用独立临时 SQLite 库，不依赖外部服务。
运行：WORKBENCH_DB 由用例自动指向临时文件，直接 `python -m unittest discover` 即可。
"""
from __future__ import annotations

import os
import tempfile
import unittest

# 必须在导入 app.store（模块加载即建库）之前指定隔离的临时数据库目录。
_TMP_DB_DIR = tempfile.mkdtemp(prefix="workbench_test_")
os.environ["WORKBENCH_DB"] = os.path.join(_TMP_DB_DIR, "test.sqlite3")

from app.services.hydrology_archive import HydrologyArchiveService  # noqa: E402
from app.services.public_service import PublicServiceService  # noqa: E402
from app.store import store  # noqa: E402

A_NO = "BJ-2026-STAT003-A01"
B_NO = "BJ-2026-STAT003-B01"
STATION = "STAT-003"
YEAR = "2026"
CASE_A = 9
CASE_B = 10


class ReplyReceiptTestCase(unittest.TestCase):
    def setUp(self) -> None:
        # 每个用例重置到只含种子数据的干净库
        path = os.path.join(_TMP_DB_DIR, f"{self._testMethodName}.sqlite3")
        if os.path.exists(path):
            os.remove(path)
        os.environ["WORKBENCH_DB"] = path
        # store 是模块级单例，重定向其路径并重建表与种子
        store.path = type(store.path)(path)
        import sqlite3
        from contextlib import closing
        from app.seed import SEED_ROWS
        import json
        with closing(store.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)")
            db.execute("DELETE FROM modules")
            db.executemany(
                "INSERT INTO modules VALUES (?,?)",
                [(name, json.dumps(rows, ensure_ascii=False)) for name, rows in SEED_ROWS.items()],
            )
        self.ps = PublicServiceService()
        self.ha = HydrologyArchiveService()

    # ---- 查询入口 ----
    def test_lookup_by_original_reply_no_returns_original_form(self) -> None:
        result = self.ps.lookup_by_reply_no(A_NO)
        self.assertTrue(result["found"])
        # 原送达号总能取得当时所发的表号和版本
        self.assertEqual(result["original"]["表号"], "SZ-2026-07")
        self.assertEqual(result["original"]["版本"], "V1.0")

    def test_unknown_reply_no_not_found(self) -> None:
        result = self.ps.lookup_by_reply_no("BJ-NOPE-X99")
        self.assertFalse(result["found"])

    # ---- 补发：同版只记一份 ----
    def test_reissue_same_version_recorded_once(self) -> None:
        entry, msg = self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V2.0")
        self.assertIsNotNone(entry, msg)
        self.assertEqual(entry["补发号"], "BJ-2026-STAT003-A02")
        self.assertFalse(entry["送达回执"])  # 第一次送达确认未返回
        # 同一版档案在同一办件只记一份可查处置
        again, _ = self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V2.0")
        self.assertIsNone(again)
        # 不同版本可再补发，序号递增
        third, _ = self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V3.0")
        self.assertEqual(third["补发号"], "BJ-2026-STAT003-A03")

    # ---- 回执未返回时，另一窗口凭原号继续处理 ----
    def test_pickup_without_pending_receipt_allowed_at_another_window(self) -> None:
        self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V2.0")
        record, msg = self.ps.pickup_by_reply_no(A_NO, window="二号窗口")
        self.assertIsNotNone(record, msg)
        self.assertEqual(record["待确认补发数"], 1)  # 补发回执未返回
        self.assertTrue(record["领取凭据"].endswith("L01-二号窗口"))
        # 同窗口重复领取幂等，不重复记账
        again, _ = self.ps.pickup_by_reply_no(A_NO, window="二号窗口")
        self.assertEqual(again["领取凭据"], record["领取凭据"])
        # 另一窗口生成新凭据，序号接续
        other, _ = self.ps.pickup_by_reply_no(A_NO, window="三号窗口")
        self.assertTrue(other["领取凭据"].endswith("L02-三号窗口"))

    def test_pickup_by_reissue_no_rejected(self) -> None:
        entry, _ = self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V2.0")
        record, _ = self.ps.pickup_by_reply_no(entry["补发号"], window="三号窗口")
        self.assertIsNone(record)

    def test_next_credential_never_collides_with_issued(self) -> None:
        self.ps.pickup_by_reply_no(A_NO, window="二号窗口")
        info = self.ps.next_pickup_credential(A_NO)
        self.assertEqual(info["已领取次数"], 1)
        self.assertEqual(info["下一次序号"], 2)
        self.assertTrue(info["下一次凭据"].endswith("L02-二号窗口"))

    # ---- 送达回执可延迟、幂等 ----
    def test_late_receipt_is_idempotent(self) -> None:
        entry, _ = self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V2.0")
        ok, _ = self.ps.confirm_receipt(CASE_A, entry["补发号"])
        self.assertTrue(ok["送达回执"])
        again, msg = self.ps.confirm_receipt(CASE_A, entry["补发号"])
        self.assertIn("重复回执", msg)

    # ---- 办件 A / B 隔离 ----
    def test_case_b_independent_and_cannot_reference_a(self) -> None:
        result = self.ps.lookup_by_reply_no(B_NO)
        self.assertEqual(result["case"]["id"], CASE_B)
        self.assertTrue(all(d["答复号"] != A_NO for d in result["dispatches"]))
        # B 的独立办件材料不能作为 A 的已发答复（反向：B 引用 A 的号被拒）
        entry, msg = self.ha.link_case_index(11, CASE_B, A_NO, reference_kind="original")
        self.assertIsNone(entry)
        self.assertIn("不能引用其他办件材料", msg)

    # ---- 整编引用区分原件 / 勘误 ----
    def test_archive_reference_distinguishes_original_and_corrected(self) -> None:
        self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V2.0")
        archive, msg = self.ha.link_case_index(10, CASE_A, A_NO, reference_kind="corrected")
        self.assertIsNotNone(archive, msg)
        self.assertEqual(archive["引用类别"], "勘误后的材料")
        # 无勘误材料时不能登记 corrected
        bad, _ = self.ha.link_case_index(11, CASE_B, B_NO, reference_kind="corrected")
        self.assertIsNone(bad)
        # 重复引用幂等
        dup, msg2 = self.ha.link_case_index(10, CASE_A, A_NO, reference_kind="corrected")
        self.assertIsNotNone(dup)
        self.assertIn("不重复", msg2)
        refs = self.ps.lookup_by_reply_no(A_NO)["archive_refs"]
        self.assertEqual([r["引用类别"] for r in refs], ["corrected"])

    # ---- 首次发送编号不撞号 ----
    def test_runtime_dispatch_numbering_does_not_collide_with_seed(self) -> None:
        entry, msg = self.ps.register_dispatch(
            3, station_code=STATION, year=YEAR, form_no="Z-1", version="V1.0"
        )
        self.assertIsNotNone(entry, msg)
        # 种子已占用 A01、B01，新办件应分配 C01，绝不与 A01 撞号
        self.assertEqual(entry["原答复号"], "BJ-2026-STAT003-C01")
        self.assertNotEqual(entry["原答复号"], A_NO)
        # 同办件不可重复首次发送
        again, _ = self.ps.register_dispatch(
            3, station_code=STATION, year=YEAR, form_no="Z-1", version="V1.0"
        )
        self.assertIsNone(again)

    def test_dispatch_missing_fields_rejected(self) -> None:
        entry, _ = self.ps.register_dispatch(
            4, station_code="", year=YEAR, form_no="Z", version="V1"
        )
        self.assertIsNone(entry)

    # ---- 整编索引中 B 始终照常可查 ----
    def test_archive_index_keeps_case_b_queryable(self) -> None:
        self.ps.issue_reissue(CASE_A, A_NO, form_no="SZ-2026-07", version="V2.0")
        overview = self.ha.case_index_overview()
        ids = {item["办件ID"] for item in overview}
        self.assertIn(CASE_A, ids)
        self.assertIn(CASE_B, ids)
        b_item = next(item for item in overview if item["办件ID"] == CASE_B)
        self.assertTrue(all(f["材料类别"] == "原件" for f in b_item["发送事实"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
