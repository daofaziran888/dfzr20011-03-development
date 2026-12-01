"""岸线补测测试：旧点快照、双点替代、定位精度、迟到照片归位、
复测回执采用与河段完成量去重、断网回放、巡护交接。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def fresh_store(suffix: str):
    db_path = tempfile.mktemp(suffix=f"_{suffix}.sqlite3")
    Path(db_path).unlink(missing_ok=True)
    os.environ["WORKBENCH_DB"] = db_path
    import app.store as sm
    sm.store.path = Path(db_path)
    sm.store.__init__()
    return sm.store, db_path


from app.services.bankline_supplement import BanklineSupplementService
from app.services.offline_sync import OfflineSyncService
from app.store import store


def approved_card(svc, reach, ref, accuracy="±20m", up=40, down=50, verify=True, owner="张巡护"):
    card, missing = svc.create_card({
        "所属河段": reach, "原岸线记录编号": ref,
        "定位精度": accuracy, "负责人": owner,
        "旧点不可达原因": "堤脚封闭",
    })
    assert card is not None, missing
    entry, message = svc.approve_alternatives(card["id"], [
        {"观测方向": "上游", "距旧点距离": f"{up}m", "观测点位": f"{ref}上游{up}米"},
        {"观测方向": "下游", "距旧点距离": f"{down}m", "观测点位": f"{ref}下游{down}米"},
    ])
    assert entry is not None, message
    observations = [
        row for row in store.rows("bankline_observation")
        if row.get("补测卡号") == card["补测卡号"]
    ]
    if verify:
        for observation in observations:
            svc.verify_observation(observation["id"], owner)
    return card, observations


class TestCardSnapshot(unittest.TestCase):
    """旧点观测位置与拍摄日期在补测卡上冻结。"""

    @classmethod
    def setUpClass(cls):
        cls.store, cls.db_path = fresh_store("snapshot")
        cls.svc = BanklineSupplementService()

    @classmethod
    def tearDownClass(cls):
        Path(cls.db_path).unlink(missing_ok=True)

    def test_01_card_freezes_original_point_and_date(self):
        card, missing = self.svc.create_card({
            "所属河段": "淠河中段", "原岸线记录编号": "BANK-0001",
        })
        self.assertEqual(missing, [])
        self.assertEqual(card["原观测点位"], "淠河中游大桥东岸")
        self.assertEqual(card["原拍摄日期"], "2026-09-15")

    def test_02_snapshot_survives_rename_and_move(self):
        card, _ = self.svc.create_card({
            "所属河段": "淠河中段", "原岸线记录编号": "BANK-0001",
        })
        with store.edit("bankline"):
            for row in store.rows("bankline"):
                if row["id"] == 1:
                    row["观测点位"] = "东风岸（坐标已更新）"
                    row["记录日期"] = "2026-12-05"
        detail = self.svc.card_detail(card["id"])
        self.assertEqual(detail["原位置快照"]["观测点位"], "淠河中游大桥东岸")
        self.assertEqual(detail["原位置快照"]["拍摄日期"], "2026-09-15")
        self.assertTrue(detail["原记录已改名或移动"])

    def test_03_unknown_source_record_rejected(self):
        card, missing = self.svc.create_card({
            "所属河段": "淠河中段", "原岸线记录编号": "BANK-9999",
        })
        self.assertIsNone(card)
        self.assertTrue(missing)


class TestTwoAlternatives(unittest.TestCase):
    """一上游一下游两个替代点，缺一不可。"""

    @classmethod
    def setUpClass(cls):
        cls.store, cls.db_path = fresh_store("alternatives")
        cls.svc = BanklineSupplementService()

    @classmethod
    def tearDownClass(cls):
        Path(cls.db_path).unlink(missing_ok=True)

    def test_04_requires_one_upstream_one_downstream(self):
        card, _ = self.svc.create_card({"所属河段": "淠河中段", "原岸线记录编号": "BANK-0001"})
        entry, message = self.svc.approve_alternatives(card["id"], [
            {"观测方向": "上游", "距旧点距离": "40m", "观测点位": "上游40米"},
            {"观测方向": "上游", "距旧点距离": "50m", "观测点位": "上游50米"},
        ])
        self.assertIsNone(entry)
        self.assertIn("上游与下游", message)

    def test_05_two_distinct_approved_points(self):
        card, _ = self.svc.create_card({"所属河段": "淠河中段", "原岸线记录编号": "BANK-0001"})
        entry, _ = self.svc.approve_alternatives(card["id"], [
            {"观测方向": "上游", "距旧点距离": "40m", "观测点位": "上游40米"},
            {"观测方向": "下游", "距旧点距离": "50m", "观测点位": "下游50米"},
        ])
        observations = [
            row for row in store.rows("bankline_observation")
            if row.get("补测卡号") == card["补测卡号"]
        ]
        self.assertEqual(len(observations), 2)
        self.assertEqual({row["观测方向"] for row in observations}, {"上游", "下游"})
        self.assertEqual(entry["status"], "已批准")


class TestPositionAccuracy(unittest.TestCase):
    """定位只展示真实精度，绝不自动判定到达。"""

    @classmethod
    def setUpClass(cls):
        cls.store, cls.db_path = fresh_store("position")
        cls.svc = BanklineSupplementService()

    @classmethod
    def tearDownClass(cls):
        Path(cls.db_path).unlink(missing_ok=True)

    def test_06_accuracy_wider_than_separation_reported_truthfully(self):
        card, _ = approved_card(
            self.svc, "淠河中段", "BANK-0001", accuracy="±120m", verify=False
        )
        reading = self.svc.position_reading(card["id"])
        self.assertEqual(reading["定位精度"], "±120m")
        self.assertFalse(reading["定位可分"])
        self.assertEqual(reading["自动判定"], "不支持")
        self.assertIn("不会自动判定到达", reading["说明"])

    def test_07_map_shows_old_point_and_two_alternatives(self):
        card, observations = approved_card(
            self.svc, "淠河中段", "BANK-0001", accuracy="±20m", verify=False
        )
        payload = self.svc.map_payload(card["id"])
        self.assertEqual(payload["旧点"]["观测点位"], "淠河中游大桥东岸")
        self.assertEqual(len(payload["替代点"]), 2)
        self.assertEqual(payload["旧点"]["x"], 0)
        self.assertEqual(
            {point["x"] for point in payload["替代点"]},
            {-40.0, 50.0},
        )

    def test_08_verification_is_explicit_and_per_point(self):
        card, observations = approved_card(
            self.svc, "淠河中段", "BANK-0001", verify=False
        )
        first = observations[0]
        entry, message = self.svc.verify_observation(first["id"], "张巡护")
        self.assertEqual(entry["status"], "已核实")
        self.assertEqual(store.find("bankline_observation", observations[1]["id"])["status"], "已批准")
        self.assertIn("第 1 个", message)
        second, message = self.svc.verify_observation(observations[1]["id"], "张巡护")
        self.assertEqual(second["status"], "已核实")
        self.assertIn("按点保存", message)

    def test_09_verification_requires_verifier(self):
        card, observations = approved_card(
            self.svc, "淠河中段", "BANK-0001", verify=False
        )
        entry, message = self.svc.verify_observation(observations[0]["id"], "")
        self.assertIsNone(entry)
        self.assertIn("核实人", message)


class TestLatePhoto(unittest.TestCase):
    """迟到旧照片只归原位置。"""

    @classmethod
    def setUpClass(cls):
        cls.store, cls.db_path = fresh_store("late_photo")
        cls.svc = BanklineSupplementService()

    @classmethod
    def tearDownClass(cls):
        Path(cls.db_path).unlink(missing_ok=True)

    def test_10_late_photo_goes_to_original_record(self):
        card, _ = self.svc.create_card({
            "所属河段": "龙子湖全域", "原岸线记录编号": "BANK-0003",
        })
        with store.edit("photo"):
            rows = store.rows("photo")
            rows.append({
                "id": 99, "status": "已确认", "pending": False, "abnormal": False,
                "拍摄位置": card["原观测点位"], "拍摄时间": "2026-10-19",
                "图片描述": "旧点补拍", "分类标签": "岸线变化", "登记编号": "PHOT-0099",
                "负责人": "王河长", "生效版本": "v1.0", "备注说明": "",
            })
        result, message = self.svc.attach_late_photo(card["id"], 99)
        self.assertIsNotNone(result)
        refs = store.get_refs_to("bankline", 3, "photo_of_bankline")
        self.assertIn(99, [ref["source_id"] for ref in refs])
        self.assertEqual(
            store.get_refs_to("bankline_observation", 1, "photo_of_observation"), []
        )

    def test_11_same_name_update_still_original(self):
        with store.edit("bankline"):
            for row in store.rows("bankline"):
                if row["id"] == 3:
                    row["观测点位"] = "北岸湿地新点"
        card, _ = self.svc.create_card({
            "所属河段": "龙子湖全域", "原岸线记录编号": "BANK-0003",
        })
        entry, message = self.svc.approve_alternatives(card["id"], [
            {"观测方向": "上游", "距旧点距离": "20m", "观测点位": "北岸湿地新点"},
            {"观测方向": "下游", "距旧点距离": "30m", "观测点位": "北岸湿地下游30米"},
        ])
        self.assertIsNotNone(entry)
        with store.edit("photo"):
            rows = store.rows("photo")
            rows.append({
                "id": 100, "status": "已确认", "pending": False, "abnormal": False,
                "拍摄位置": "北岸湿地新点", "拍摄时间": "2026-10-19",
                "图片描述": "旧点补拍", "分类标签": "岸线变化", "登记编号": "PHOT-0100",
                "负责人": "王河长", "生效版本": "v1.0", "备注说明": "",
            })
        result, _ = self.svc.attach_late_photo(card["id"], 100)
        self.assertIsNotNone(result)
        self.assertEqual(store.get_refs_to("bankline_observation", 1, "photo_of_observation"), [])
        self.assertEqual(store.get_refs_to("bankline_observation", 2, "photo_of_observation"), [])

    def test_12_photo_after_original_date_rejected(self):
        card, _ = self.svc.create_card({
            "所属河段": "龙子湖全域", "原岸线记录编号": "BANK-0003",
        })
        result, message = self.svc.attach_late_photo(card["id"], 5)
        self.assertIsNone(result)
        self.assertIn("晚于旧点拍摄日期", message)


class TestResurveyReceipts(unittest.TestCase):
    """两岸复测都达标时，一段只采用一份回执，其余保留。"""

    @classmethod
    def setUpClass(cls):
        cls.store, cls.db_path = fresh_store("receipts")
        cls.svc = BanklineSupplementService()

    @classmethod
    def tearDownClass(cls):
        Path(cls.db_path).unlink(missing_ok=True)

    def test_13_requires_verified_observation(self):
        card, observations = approved_card(
            self.svc, "淠河中段", "BANK-0001", verify=False
        )
        entry, message = self.svc.record_resurvey(
            card["id"], {"变化类型": "侵蚀", "变化幅度": "0.6m", "复测人": "张巡护"},
            observation_id=observations[0]["id"],
        )
        self.assertIsNone(entry)
        self.assertIn("实地核实", message)

    def test_14_first_qualified_receipt_adopted_second_unused(self):
        card, observations = approved_card(self.svc, "淠河中段", "BANK-0001")
        first, _ = self.svc.record_resurvey(
            card["id"], {"变化类型": "侵蚀", "变化幅度": "0.6m", "复测人": "张巡护",
                        "复测时间": "2026-12-01 10:10:00"},
            observation_id=observations[0]["id"],
        )
        second, message = self.svc.record_resurvey(
            card["id"], {"变化类型": "侵蚀", "变化幅度": "0.7m", "复测人": "张巡护",
                        "复测时间": "2026-12-01 10:20:00"},
            observation_id=observations[1]["id"],
        )
        detail = self.svc.card_detail(card["id"])
        self.assertEqual(detail["复测回执"]["已采用"]["登记编号"], first["登记编号"])
        self.assertEqual(second["回执状态"], "备选")
        self.assertIn("实际采用回执", message)
        self.assertIn("后续用途", detail["复测回执"])

    def test_15_reach_counts_two_alternatives_as_one_segment(self):
        card, observations = approved_card(self.svc, "龙子湖全域", "BANK-0003", accuracy="±25m")
        progress = self.svc.reach_progress("龙子湖全域")
        item = next(row for row in progress["明细"] if row["补测卡号"] == card["补测卡号"])
        self.assertEqual(item["计入段数"], 1)
        self.assertEqual(progress["完成段数"], 1)

    def test_16_duplicate_receipt_for_same_point_not_doubled(self):
        card, observations = approved_card(self.svc, "淮河入河口", "BANK-0002", accuracy="±25m")
        values = {"变化类型": "崩塌", "变化幅度": "2.4m", "复测人": "赵巡护",
                  "复测时间": "2026-12-02 09:00:00"}
        first, _ = self.svc.record_resurvey(card["id"], values, observation_id=observations[0]["id"])
        again, message = self.svc.record_resurvey(card["id"], values, observation_id=observations[0]["id"])
        self.assertEqual(again["登记编号"], first["登记编号"])
        self.assertIn("未重复登记", message)
        receipts = [row for row in store.rows("bankline_resurvey")
                    if row.get("补测卡号") == card["补测卡号"]]
        self.assertEqual(len(receipts), 1)


class TestOfflineReplay(unittest.TestCase):
    """断网复测回传后重开视图，分别办理上游和下游。"""

    @classmethod
    def setUpClass(cls):
        cls.store, cls.db_path = fresh_store("offline_resurvey")
        cls.svc = BanklineSupplementService()

    @classmethod
    def tearDownClass(cls):
        Path(cls.db_path).unlink(missing_ok=True)

    def test_17_offline_batch_applies_domain_rule(self):
        card, observations = approved_card(
            self.svc, "淠河上段", "BANK-0004", accuracy="±30m",
        )
        batch = [
            {"_module": "bankline_resurvey", "_route_id": 1,
             "补测卡号": card["补测卡号"], "观测方向": "上游",
             "变化类型": "稳定", "变化幅度": "0.1m", "复测人": "陈监测",
             "复测时间": "2026-12-03 08:00:00", "登记编号": "BRES-OL1"},
            {"_module": "bankline_resurvey", "_route_id": 1,
             "补测卡号": card["补测卡号"], "观测方向": "下游",
             "变化类型": "稳定", "变化幅度": "0.0m", "复测人": "陈监测",
             "复测时间": "2026-12-03 08:20:00", "登记编号": "BRES-OL2"},
        ]
        result = OfflineSyncService().receive_offline_batch(batch)
        self.assertEqual(result["synced"], 2)
        self.assertEqual(len(result["synced_ids"]), 0)  # 该批未带离线 id
        detail = self.svc.card_detail(card["id"])
        self.assertEqual(detail["复测回执"]["已采用"]["登记编号"], "BRES-OL1")
        self.assertEqual(
            [row["登记编号"] for row in detail["复测回执"]["未采用"]], ["BRES-OL2"]
        )
        self.assertEqual(detail["本段完成量"]["完成段数"], 1)
        refs = store.get_refs_to("patrol_route", 1, "resurvey_on")
        self.assertEqual(len(refs), 2)

    def test_17b_offline_ids_are_reported(self):
        card, observations = approved_card(
            self.svc, "城市水源地", "BANK-0004", accuracy="±15m", owner="陈监测"
        )
        batch = [
            {"_module": "bankline_resurvey", "_offline_id": "off-up",
             "补测卡号": card["补测卡号"], "观测方向": "上游",
             "变化类型": "稳定", "变化幅度": "0.2m", "复测人": "陈监测",
             "复测时间": "2026-12-04 09:00:00"},
            {"_module": "bankline_resurvey", "_offline_id": "off-down",
             "补测卡号": card["补测卡号"], "观测方向": "下游",
             "变化类型": "", "变化幅度": "0.0m", "复测人": "陈监测",
             "复测时间": "2026-12-04 09:30:00"},
        ]
        result = OfflineSyncService().receive_offline_batch(batch)
        self.assertEqual(result["synced"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["synced_ids"], ["off-up"])
        self.assertEqual(result["failed_ids"], ["off-down"])
        detail = self.svc.card_detail(card["id"])
        adopted = detail["复测回执"]["已采用"]
        self.assertEqual(adopted["观测方向"], "上游")
        self.assertIn("BRES-", str(adopted["登记编号"]))
        # 下游那一条未达标，仍以“未采用”保留下来，不会被丢弃。
        self.assertEqual(
            [row["回执状态"] for row in detail["复测回执"]["未采用"]], ["未采用"]
        )


class TestHandover(unittest.TestCase):
    """旧点封闭后，交接仍能凭已核实替代点推进。"""

    @classmethod
    def setUpClass(cls):
        cls.store, cls.db_path = fresh_store("handover")
        cls.svc = BanklineSupplementService()

    @classmethod
    def tearDownClass(cls):
        Path(cls.db_path).unlink(missing_ok=True)

    def test_18_handover_proceeds_with_verified_alternatives(self):
        card, observations = approved_card(
            self.svc, "淠河中段", "BANK-0001", verify=False
        )
        self.svc.verify_observation(observations[0]["id"], "张巡护")
        handover = self.svc.handover(card["id"])
        self.assertTrue(handover["可推进"])
        self.assertEqual(len(handover["已核实替代点"]), 1)
        self.assertIn("不要求回到原点", handover["推进说明"])

    def test_19_handover_blocked_without_verification(self):
        card, observations = approved_card(
            self.svc, "淠河中段", "BANK-0001", verify=False
        )
        handover = self.svc.handover(card["id"])
        self.assertFalse(handover["可推进"])
        self.assertEqual(len(handover["已核实替代点"]), 0)


if __name__ == "__main__":
    unittest.main()
