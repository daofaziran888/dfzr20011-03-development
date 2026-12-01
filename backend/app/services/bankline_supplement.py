"""岸线补测领域服务：涨水前旧岸线点不可达时，以两个已批准的替代观测点
办理现场补测，并按河段汇总复测回执。

三条约束在这里落地：
1. 补测卡在创建时冻结旧点的观测位置与拍摄日期，原岸线记录之后改名或移动仍可回看；
2. 手机定位只展示真实精度，任何点位都不会因为坐标接近而自动判为“已走到”，
   必须由巡护员逐点“实地核实”；
3. 同一补测卡的两个替代点属于同一河段，完成量按补测卡去重，不会算成两段。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

CARD_MODULE = "bankline_supplement"
OBS_MODULE = "bankline_observation"
RESURVEY_MODULE = "bankline_resurvey"

# 各河段对“岸线复测单”的最低要求，缺项则不达标。
REACH_REQUIREMENTS: dict[str, dict[str, Any]] = {
    "淠河中段": {"required_fields": ["变化类型", "变化幅度"], "min_distance": 30, "说明": "需给出变化类型与幅度"},
    "淠河上段": {"required_fields": ["变化类型", "变化幅度"], "min_distance": 30, "说明": "需给出变化类型与幅度"},
    "淮河入河口": {"required_fields": ["变化类型", "变化幅度", "复测结论"], "min_distance": 25, "说明": "入河口需附复测结论"},
    "龙子湖全域": {"required_fields": ["变化类型", "变化幅度"], "min_distance": 20, "说明": "需给出变化类型与幅度"},
    "城市水源地": {"required_fields": ["变化类型", "变化幅度"], "min_distance": 20, "说明": "需给出变化类型与幅度"},
}
DEFAULT_REQUIREMENT = {"required_fields": ["变化类型", "变化幅度"], "min_distance": 0, "说明": "需给出变化类型与幅度"}

STATUS_PENDING_APPROVAL = "待批准"
STATUS_APPROVED = "已批准"
STATUS_CHECKING = "核验中"
STATUS_DONE = "已完成"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _meters(value: Any) -> float | None:
    """把 “40m”“±25m” 这类文本解析成米数；无法解析返回 None。"""
    match = re.search(r"[-+]?\d+(?:\.\d+)?", str(value or ""))
    return float(match.group()) if match else None


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _requirement_for(reach: str) -> dict[str, Any]:
    return REACH_REQUIREMENTS.get(reach, DEFAULT_REQUIREMENT)


class BanklineSupplementService(BaseModuleService):
    MODULE = CARD_MODULE
    ENTITY = "补测卡"
    OPERATION_TERM = "建立补测卡"
    LIST_FIELDS = [
        "所属河段", "原岸线记录编号", "原观测点位", "原拍摄日期", "补测卡号",
        "替代策略", "旧点状态", "旧点不可达原因", "定位精度", "登记编号",
        "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["所属河段", "原岸线记录编号"]
    STATUS_ORDER = ["草稿", STATUS_PENDING_APPROVAL, STATUS_APPROVED, STATUS_CHECKING, STATUS_DONE, "已撤回"]
    ACTION_RULES = {
        "完成补测": STATUS_DONE,
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]):
        # 通用登记入口（POST /api/bankline_supplement）复用建卡规则，
        # 这样前端登记和现场补测卡得到同样的旧点快照。
        # 基类 create_entry 已经开了模块事务，这里不能重复 edit 同一库。
        return self._insert_card(values, store.rows(CARD_MODULE))

    # ── 补测卡 ────────────────────────────────────────────

    def create_card(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """建立补测卡，同时冻结旧点的观测位置与拍摄日期。"""
        with store.edit(CARD_MODULE):
            return self._insert_card(values, store.rows(CARD_MODULE))

    def _insert_card(
        self, values: dict[str, Any], rows: list[dict[str, Any]]
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """建卡规则本体：查旧点、冻结快照、写卡；调用方负责事务。"""
        missing = [field for field in self.REQUIRED_FIELDS if not str(values.get(field) or "").strip()]
        if missing:
            return None, missing
        snapshot_point = str(values.get("原观测点位") or "").strip()
        snapshot_date = str(values.get("原拍摄日期") or "").strip()
        source = None
        ref = str(values.get("原岸线记录编号") or "").strip()
        if ref:
            source = self._find_bankline(ref)
            if source is None:
                return None, ["原岸线记录编号（未找到对应岸线记录）"]
            if not snapshot_point:
                snapshot_point = str(source.get("观测点位", ""))
            if not snapshot_date:
                snapshot_date = str(source.get("记录日期", ""))
        if not snapshot_point or not snapshot_date:
            return None, ["原观测点位与拍摄日期（旧点必须保留观测位置和拍摄日期）"]

        card_id = _next_id(rows)
        card = {
            "id": card_id,
            "status": STATUS_PENDING_APPROVAL,
            "pending": True,
            "abnormal": False,
            "补测卡号": str(values.get("补测卡号") or f"BSUP-{card_id:04d}"),
            "所属河段": str(values.get("所属河段") or "").strip(),
            "原岸线记录编号": ref,
            # 快照字段：只写一次，之后原岸线记录改名/移动都不影响回看。
            "原观测点位": snapshot_point,
            "原拍摄日期": snapshot_date,
            "替代策略": str(values.get("替代策略") or "双点替代"),
            "旧点状态": str(values.get("旧点状态") or "不可达"),
            "旧点不可达原因": str(values.get("旧点不可达原因") or ""),
            "定位精度": str(values.get("定位精度") or ""),
            "登记编号": str(values.get("登记编号") or f"BSUP-{card_id:04d}"),
            "负责人": str(values.get("负责人") or ""),
            "生效版本": str(values.get("生效版本") or "v1.0"),
            "备注说明": str(values.get("备注说明") or ""),
        }
        rows.append(card)
        if source is not None:
            store.link_ref(CARD_MODULE, card_id, "bankline", int(source["id"]), "supplement_of")
        return card, []

    @staticmethod
    def _find_bankline(ref: str) -> dict[str, Any] | None:
        for row in store.rows("bankline"):
            if str(row.get("登记编号", "")) == ref:
                return row
        # 允许直接填岸线记录的数字 id
        if str(ref).isdigit():
            return store.find("bankline", int(ref))
        return None

    def approve_alternatives(
        self, card_id: int, alternatives: list[dict[str, Any]] | None
    ) -> tuple[dict[str, Any] | None, str]:
        """批准两个替代观测点：必须一上游一下游，名称不同且带批准信息。"""
        alternatives = list(alternatives or [])
        if len(alternatives) != 2:
            return None, "补测卡必须包含两个替代观测点（一上游、一下游）"
        directions = {str(item.get("观测方向") or "").strip() for item in alternatives}
        if directions != {"上游", "下游"}:
            return None, "两个替代点必须分别位于上游与下游"
        if any(not str(item.get("观测点位") or "").strip() for item in alternatives):
            return None, "替代观测点缺少观测点位"
        if alternatives[0].get("观测点位") == alternatives[1].get("观测点位"):
            return None, "两个替代点不能是同一点位"
        distances = [_meters(item.get("距旧点距离")) for item in alternatives]
        if any(distance is None or distance <= 0 for distance in distances):
            return None, "两个替代点都必须给出距旧点的距离（米）"

        with store.edit_many(CARD_MODULE, OBS_MODULE) as records:
            cards = records[CARD_MODULE]
            card = next((row for row in cards if row["id"] == card_id), None)
            if card is None:
                return None, f"补测卡 {card_id} 不存在或已归档"
            if card["status"] not in ("草稿", STATUS_PENDING_APPROVAL):
                return None, f"补测卡当前为「{card['status']}」，不能再批准替代点"
            card["status"] = STATUS_APPROVED
            card["pending"] = False
            card["替代策略"] = "双点替代"
            card["旧点状态"] = "不可达"
            if card.get("定位精度"):
                accuracy = _meters(card["定位精度"])
                separation = sum(value for value in distances if value)
                card["定位可分"] = "是" if accuracy is None or accuracy < separation else "否"
            observations = records[OBS_MODULE]
            for index, item in enumerate(alternatives):
                distance = distances[index]
                obs = {
                    "id": _next_id(observations),
                    "status": "已批准",
                    "pending": False,
                    "abnormal": False,
                    "观测方向": str(item["观测方向"]).strip(),
                    "距旧点距离": f"{int(distance) if distance == int(distance) else distance}m",
                    "观测点位": str(item["观测点位"]).strip(),
                    "经纬度": str(item.get("经纬度") or ""),
                    "定位精度": str(item.get("定位精度") or card.get("定位精度") or ""),
                    "核实人": "",
                    "核实时间": "",
                    "补测卡号": str(card.get("补测卡号", "")),
                    "原岸线记录编号": str(card.get("原岸线记录编号", "")),
                    "所属河段": str(card.get("所属河段", "")),
                    "批准人": str(item.get("批准人") or card.get("负责人") or ""),
                    "登记编号": str(item.get("登记编号") or f"BOBS-{_next_id(observations):04d}"),
                    "负责人": str(item.get("负责人") or card.get("负责人") or ""),
                    "生效版本": str(item.get("生效版本") or "v1.0"),
                    "备注说明": str(item.get("备注说明") or f"{item['观测方向']}替代观测点，已批准"),
                }
                observations.append(obs)
        return card, "两个替代观测点已批准，待巡护员现场核实"

    def verify_observation(self, observation_id: int, verifier: str, note: str = "") -> tuple[dict[str, Any] | None, str]:
        """巡护员逐点实地核实；定位读数永远不会自动触发核实。"""
        with store.edit_many(OBS_MODULE, CARD_MODULE) as records:
            observations = records[OBS_MODULE]
            obs = next((row for row in observations if row["id"] == observation_id), None)
            if obs is None:
                return None, f"替代观测点 {observation_id} 不存在"
            if obs["status"] == "已核实":
                return obs, "该替代点此前已完成实地核实"
            if obs["status"] != "已批准":
                return None, f"替代点当前为「{obs['status']}」，不能核实"
            if not str(verifier or "").strip():
                return None, "缺少核实人，无法记录实地核实"
            card = next(
                (row for row in records[CARD_MODULE] if row.get("补测卡号") == obs.get("补测卡号")),
                None,
            )
            if card is None:
                return None, "替代点未关联有效补测卡"
            if card["status"] == STATUS_APPROVED:
                card["status"] = STATUS_CHECKING
            obs["status"] = "已核实"
            obs["核实人"] = str(verifier).strip()
            obs["核实时间"] = _now()
            if note:
                obs["备注说明"] = note
            verified_count = sum(
                1 for row in observations
                if row.get("补测卡号") == obs.get("补测卡号") and row["status"] == "已核实"
            )
            message = (
                f"{obs['观测方向']}替代点已实地核实（第 {verified_count} 个）；"
                "核实记录按点保存，不会合并成一个点"
            )
        return obs, message

    # ── 位置图与定位说明 ─────────────────────────────────

    def map_payload(self, card_id: int) -> dict[str, Any] | None:
        """位置图数据：旧观测点 + 本次待核的两个替代点。"""
        card = store.find(CARD_MODULE, card_id)
        if card is None:
            return None
        observations = self._observations_for(card)
        points = []
        for obs in observations:
            distance = _meters(obs.get("距旧点距离")) or 0.0
            points.append({
                "id": obs["id"],
                "方向": obs.get("观测方向", ""),
                "距离": obs.get("距旧点距离", ""),
                "距离m": distance,
                "x": -distance if obs.get("观测方向") == "上游" else distance,
                "观测点位": obs.get("观测点位", ""),
                "定位精度": obs.get("定位精度", ""),
                "状态": obs.get("status", ""),
                "核实人": obs.get("核实人", ""),
                "核实时间": obs.get("核实时间", ""),
                "回执": self._latest_receipt_state(obs),
            })
        total_distance = sum(_meters(obs.get("距旧点距离")) or 0.0 for obs in observations)
        accuracy = _meters(card.get("定位精度")) if card.get("定位精度") else None
        distinguishable = accuracy is None or not observations or accuracy < total_distance
        return {
            "旧点": {
                "观测点位": card.get("原观测点位", ""),
                "拍摄日期": card.get("原拍摄日期", ""),
                "状态": card.get("旧点状态", ""),
                "不可达原因": card.get("旧点不可达原因", ""),
                "x": 0,
            },
            "替代点": points,
            "两点间距m": total_distance,
            "定位精度": card.get("定位精度", ""),
            "定位可分": distinguishable,
            "说明": (
                f"手机定位真实精度 {card.get('定位精度') or '未知'}，仅作为现场参考；"
                + ("精度小于两点间距，仍须逐点实地核实。" if distinguishable
                   else "定位误差不小于两点间距，无法凭定位区分两个替代点，请逐点实地核实，系统不会自动判定到达。")
            ),
        }

    def position_reading(self, card_id: int) -> dict[str, Any] | None:
        """只回传真实的定位精度，不给出“已走到/未走到”的推断。"""
        payload = self.map_payload(card_id)
        if payload is None:
            return None
        return {
            "补测卡号": store.find(CARD_MODULE, card_id).get("补测卡号", ""),
            "定位精度": payload["定位精度"],
            "两点间距m": payload["两点间距m"],
            "定位可分": payload["定位可分"],
            "自动判定": "不支持",
            "说明": payload["说明"],
        }

    # ── 迟到照片归位 ─────────────────────────────────────

    def attach_late_photo(self, card_id: int, photo_id: int) -> tuple[dict[str, Any] | None, str]:
        """旧点照片迟到时只归到原位置，不归任何替代点（即便点名相同）。"""
        card = store.find(CARD_MODULE, card_id)
        photo = store.find("photo", photo_id)
        if card is None:
            return None, f"补测卡 {card_id} 不存在"
        if photo is None:
            return None, f"影像 {photo_id} 不存在"
        photo_date = str(photo.get("拍摄时间", ""))
        original_date = str(card.get("原拍摄日期", ""))
        if photo_date and original_date and photo_date > original_date:
            return None, "照片拍摄时间晚于旧点拍摄日期，属于替代点现场影像，不能归到原位置"

        source = self._find_bankline(str(card.get("原岸线记录编号", "")))
        if source is None:
            return None, "补测卡原岸线记录不存在，无法归位旧照片"

        store.link_photo_to_bankline(photo_id, int(source["id"]))
        store.link_ref(CARD_MODULE, card_id, "photo", photo_id, "late_photo_at_original")
        same_name = [
            obs.get("观测点位", "")
            for obs in self._observations_for(card)
            if obs.get("观测点位") == card.get("原观测点位")
        ]
        message = f"旧点照片已归到原位置「{card.get('原观测点位', '')}」（原岸线记录 {card.get('原岸线记录编号', '')}）"
        if same_name:
            message += "；存在同名替代点更新，旧照片仍只归原位置，不绑定到替代点"
        return {"归位位置": "原位置", "原岸线记录编号": card.get("原岸线记录编号", ""), "影像": photo_id}, message

    # ── 复测回执与河段完成量 ─────────────────────────────

    def record_resurvey(
        self,
        card_id: int,
        values: dict[str, Any],
        observation_id: int | None = None,
        route_id: int | None = None,
        offline: bool = False,
    ) -> tuple[dict[str, Any] | None, str]:
        """登记一份岸线复测单回执；同一替代点重复回传只保留一份。"""
        card = store.find(CARD_MODULE, card_id)
        if card is None:
            return None, f"补测卡 {card_id} 不存在"
        observations = self._observations_for(card)
        if not observations:
            return None, "补测卡尚未批准替代观测点"
        obs = None
        if observation_id is not None:
            obs = next((row for row in observations if row["id"] == observation_id), None)
            if obs is None:
                return None, f"替代点 {observation_id} 不属于补测卡 {card_id}"
        elif values.get("观测方向"):
            obs = next((row for row in observations if row.get("观测方向") == values["观测方向"]), None)
            if obs is None:
                return None, f"补测卡没有「{values['观测方向']}」替代点"
        elif len(observations) == 1:
            obs = observations[0]
        if obs is None:
            return None, "请指明本次复测对应的上游或下游替代点"
        if obs.get("status") != "已核实":
            return None, "替代点尚未完成实地核实，不能登记复测回执"

        reach = str(values.get("所属河段") or card.get("所属河段") or "")
        requirement = _requirement_for(reach)
        distance = _meters(obs.get("距旧点距离")) or 0.0
        payload = {
            "观测方向": obs.get("观测方向", ""),
            "观测点位": obs.get("观测点位", ""),
            "变化类型": str(values.get("变化类型") or "").strip(),
            "变化幅度": str(values.get("变化幅度") or "").strip(),
            "复测结论": str(values.get("复测结论") or "已完成").strip(),
            "复测人": str(values.get("复测人") or values.get("负责人") or "").strip(),
            "复测时间": str(values.get("复测时间") or _now()),
            "补测卡号": str(card.get("补测卡号", "")),
            "所属河段": reach,
            "观测点id": obs["id"],
        }
        missing_fields = [
            field for field in requirement["required_fields"] if not payload.get(field)
        ]
        reachable = distance >= requirement.get("min_distance", 0)
        payload["达标"] = not missing_fields and reachable and bool(payload["复测人"])
        reasons = []
        if missing_fields:
            reasons.append("缺少" + "、".join(missing_fields))
        if not reachable:
            reasons.append(f"距旧点不足 {requirement['min_distance']}m")
        if not payload["复测人"]:
            reasons.append("缺少复测人")
        payload["未达标原因"] = "；".join(reasons)

        with store.edit(RESURVEY_MODULE):
            rows = store.rows(RESURVEY_MODULE)
            existing = next(
                (
                    row for row in rows
                    if row.get("补测卡号") == payload["补测卡号"]
                    and row.get("观测点id") == obs["id"]
                    and row.get("所属河段") == reach
                ),
                None,
            )
            if existing is not None:
                return existing, "该替代点的复测回执已存在，未重复登记"
            entry = {
                "id": _next_id(rows),
                "status": "已提交" if payload["达标"] else "待补充",
                "pending": not payload["达标"],
                "abnormal": False,
                "观测方向": payload["观测方向"],
                "观测点位": payload["观测点位"],
                "变化类型": payload["变化类型"],
                "变化幅度": payload["变化幅度"],
                "复测结论": payload["复测结论"],
                "复测人": payload["复测人"],
                "复测时间": payload["复测时间"],
                "回执状态": "待采用",
                "补测卡号": payload["补测卡号"],
                "所属河段": reach,
                "观测点id": obs["id"],
                "达标": payload["达标"],
                "未达标原因": payload["未达标原因"],
                "回执来源": "离线回传" if offline else "现场补测",
                "巡护路线id": route_id or "",
                # 离线端已生成登记编号时原样保留，避免回传后对不上纸质复测单。
                "登记编号": str(values.get("登记编号") or f"BRES-{_next_id(rows):04d}"),
                "负责人": str(values.get("负责人") or payload["复测人"]),
                "生效版本": str(values.get("生效版本") or "v1.0"),
                "备注说明": str(values.get("备注说明") or ""),
            }
            rows.append(entry)
            entry_id = entry["id"]
            self._apply_adoption(rows, entry["补测卡号"], reach)
            adopted = next(
                (row for row in rows
                 if row.get("补测卡号") == entry["补测卡号"]
                 and row.get("所属河段") == reach
                 and row.get("回执状态") == "已采用"),
                None,
            )
        if route_id:
            store.link_ref(RESURVEY_MODULE, entry_id, "patrol_route", route_id, "resurvey_on")
        message = "复测回执已登记"
        if not entry["达标"]:
            message = f"复测回执已登记但未达标：{entry['未达标原因']}"
        elif adopted and adopted["id"] == entry_id:
            message += "，并作为本段实际采用回执"
        elif adopted:
            message += f"，本段实际采用回执为 {adopted.get('登记编号', adopted['id'])}，本回执留作备选"
        return entry, message

    @staticmethod
    def _apply_adoption(rows: list[dict[str, Any]], card_no: str, reach: str) -> None:
        qualified = [
            row for row in rows
            if row.get("补测卡号") == card_no and row.get("所属河段") == reach and row.get("达标")
        ]
        qualified.sort(key=lambda row: (str(row.get("复测时间", "")), int(row.get("id", 0))))
        for index, row in enumerate(qualified):
            row["回执状态"] = "已采用" if index == 0 else "备选"
            row["status"] = "已采用" if index == 0 else "已备选"
            row["pending"] = False
        for row in rows:
            if (
                row.get("补测卡号") == card_no
                and row.get("所属河段") == reach
                and not row.get("达标")
            ):
                row["回执状态"] = "未采用"
                row["status"] = "待补充"

    def card_detail(self, card_id: int) -> dict[str, Any] | None:
        """补测卡详情：原位置快照、替代点、回执采用情况与后续用途。"""
        card = store.find(CARD_MODULE, card_id)
        if card is None:
            return None
        observations = self._observations_for(card)
        receipts = self._receipts_for(card)
        adopted = next((row for row in receipts if row.get("回执状态") == "已采用"), None)
        unused = [row for row in receipts if row.get("回执状态") != "已采用" and row is not adopted]
        original_record = self._find_bankline(str(card.get("原岸线记录编号", "")))
        renamed_or_moved = bool(
            original_record
            and (
                str(original_record.get("观测点位", "")) != str(card.get("原观测点位", ""))
                or str(original_record.get("记录日期", "")) != str(card.get("原拍摄日期", ""))
            )
        )
        return {
            "card": card,
            "原位置快照": {
                "观测点位": card.get("原观测点位", ""),
                "拍摄日期": card.get("原拍摄日期", ""),
                "原岸线记录编号": card.get("原岸线记录编号", ""),
                "冻结说明": "补测卡创建时写入，原记录改名或移动后仍按此回看",
            },
            "原岸线记录现状": original_record,
            "原记录已改名或移动": renamed_or_moved,
            "替代观测": observations,
            "复测回执": {
                "已采用": adopted,
                "未采用": unused,
                "后续用途": (
                    "未采用的观测仍保留为已核实点位，可作为下一期补测卡的复核依据或交叉复核，"
                    "不重复计入本段完成量"
                ),
            },
            "位置图": self.map_payload(card_id),
            "本段完成量": self._reach_count(card.get("所属河段", "")),
        }

    def handover(self, card_id: int) -> dict[str, Any] | None:
        """巡护交接：旧点封闭后仍可凭已核实替代点推进同一段工作。"""
        card = store.find(CARD_MODULE, card_id)
        if card is None:
            return None
        observations = self._observations_for(card)
        verified = [row for row in observations if row.get("status") == "已核实"]
        pending = [row for row in observations if row.get("status") != "已核实"]
        can_proceed = bool(verified) and card.get("status") != "已撤回"
        return {
            "补测卡号": card.get("补测卡号", ""),
            "所属河段": card.get("所属河段", ""),
            "旧点状态": card.get("旧点状态", ""),
            "旧点不可达原因": card.get("旧点不可达原因", ""),
            "可推进": can_proceed,
            "已核实替代点": verified,
            "待核实替代点": pending,
            "推进说明": (
                f"旧点「{card.get('原观测点位', '')}」已{card.get('旧点状态', '不可达')}，"
                f"交接后凭 {len(verified)} 个已核实替代点继续「{card.get('所属河段', '')}」同一段岸线复测，"
                "不要求回到原点"
                if can_proceed
                else "尚无已核实替代点，暂不能推进该段工作"
            ),
            "原位置快照": {
                "观测点位": card.get("原观测点位", ""),
                "拍摄日期": card.get("原拍摄日期", ""),
            },
        }

    def reach_progress(self, reach: str) -> dict[str, Any]:
        """河段完成量：同一补测卡的两个替代点只计一段。"""
        cards = [row for row in store.rows(CARD_MODULE) if row.get("所属河段") == reach]
        details = []
        for card in cards:
            observations = self._observations_for(card)
            receipts = self._receipts_for(card)
            adopted = next((row for row in receipts if row.get("回执状态") == "已采用"), None)
            verified = [row for row in observations if row.get("status") == "已核实"]
            details.append({
                "补测卡号": card.get("补测卡号", ""),
                "旧点状态": card.get("旧点状态", ""),
                "已核实替代点": f"{len(verified)}/{len(observations)}",
                "已采用回执": adopted.get("登记编号") if adopted else "",
                # 一个补测卡对应一段；两个替代点只计一段。
                "计入段数": 1 if (verified or adopted) else 0,
            })
        counted = sum(item["计入段数"] for item in details)
        return {
            "河段": reach,
            "补测卡数": len(cards),
            "完成段数": counted,
            "说明": "按补测卡去重：同一段的两个替代点不会算成两段",
            "明细": details,
        }

    def _reach_count(self, reach: str) -> dict[str, Any]:
        return self.reach_progress(reach) if reach else {"河段": "", "完成段数": 0}

    def _observations_for(self, card: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(OBS_MODULE)
            if row.get("补测卡号") == card.get("补测卡号")
        ]

    def _receipts_for(self, card: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(RESURVEY_MODULE)
            if row.get("补测卡号") == card.get("补测卡号")
            and row.get("所属河段") == card.get("所属河段")
        ]

    def _latest_receipt_state(self, obs: dict[str, Any]) -> str:
        receipts = [
            row for row in store.rows(RESURVEY_MODULE)
            if row.get("观测点id") == obs["id"]
        ]
        if not receipts:
            return ""
        adopted = next((row for row in receipts if row.get("回执状态") == "已采用"), None)
        if adopted:
            return "已采用"
        return receipts[-1].get("回执状态", "")

    # ── 通用动作 ─────────────────────────────────────────

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action in ("批准替代点", "开始核验"):
            return None, "请通过补测卡接口提交替代点后再办理该动作"
        if action == "完成补测":
            card = store.find(CARD_MODULE, entry_id)
            if card is None:
                return None, f"补测卡 {entry_id} 不存在或已归档"
            receipts = [
                row for row in store.rows(RESURVEY_MODULE)
                if row.get("补测卡号") == card.get("补测卡号")
                and row.get("所属河段") == card.get("所属河段")
                and row.get("回执状态") == "已采用"
            ]
            if not receipts:
                return None, "该段尚未产生已采用的复测回执，不能完成补测"
            entry, message = super()._run_action(entry_id, action)
            if entry is not None:
                # 完成补测是终点状态，不再挂“待处理”。
                entry["pending"] = False
            return entry, message
        return super()._run_action(entry_id, action)


class BanklineObservationService(BaseModuleService):
    """替代观测点：只登记一次核实，核实后不可被定位或回执自动改写。"""

    MODULE = OBS_MODULE
    ENTITY = "替代观测点"
    OPERATION_TERM = "登记替代点"
    LIST_FIELDS = [
        "补测卡号", "观测方向", "观测点位", "距旧点距离", "经纬度",
        "定位精度", "核实人", "核实时间", "原岸线记录编号", "所属河段",
        "批准人", "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["观测方向", "观测点位", "补测卡号"]
    STATUS_ORDER = ["草稿", "已批准", "已核实", "已撤回"]
    ACTION_RULES = {
        "登记替代点": "已批准",
        "实地核实": "已核实",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]):
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        entry["登记编号"] = values.get("登记编号") or f"BOBS-{entry['id']:04d}"
        entry["负责人"] = values.get("负责人") or ""
        entry["生效版本"] = values.get("生效版本") or "v1.0"
        entry["备注说明"] = values.get("备注说明") or ""
        entry["核实人"] = ""
        entry["核实时间"] = ""
        entry["status"] = "已批准"
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "实地核实":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            verifier = str(entry.get("负责人") or "").strip()
            if not verifier:
                return None, "缺少负责人，无法计为实地核实"
            return BanklineSupplementService().verify_observation(entry_id, verifier)
        return super()._run_action(entry_id, action)


class BanklineResurveyService(BaseModuleService):
    """岸线复测单回执：按河段要求判定是否达标，并保留未采用的观测。"""

    MODULE = RESURVEY_MODULE
    ENTITY = "复测回执"
    OPERATION_TERM = "登记复测"
    LIST_FIELDS = [
        "补测卡号", "观测方向", "变化类型", "变化幅度", "复测人",
        "复测结论", "复测时间", "回执状态", "所属河段",
        "巡护路线id", "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["补测卡号", "所属河段", "观测方向", "变化类型", "变化幅度"]
    STATUS_ORDER = ["待补充", "已采用", "已备选", "待采用"]
    ACTION_RULES = {
        "提交复测": "待采用",
        "撤回记录": "待补充",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def create_entry(self, values: dict[str, Any]):
        """通用登记入口：先定位补测卡与替代点，再走补测卡的回执规则。

        这里不复用基类的“单模块事务”，因为回执要同时改复测单与补测卡两张表，
        事务由 record_resurvey 自己开。
        """
        card = None
        for row in store.rows(CARD_MODULE):
            if str(row.get("补测卡号", "")) == str(values.get("补测卡号", "")):
                card = row
                break
        if card is None:
            return None, ["补测卡号（未找到对应补测卡）"]
        merged = dict(values)
        if not merged.get("所属河段"):
            merged["所属河段"] = card.get("所属河段", "")
        observation_id = merged.get("观测点id")
        if observation_id is None:
            for obs in store.rows(OBS_MODULE):
                if (
                    obs.get("补测卡号") == merged.get("补测卡号")
                    and obs.get("观测方向") == merged.get("观测方向")
                ):
                    observation_id = obs["id"]
                    break
        if observation_id is None:
            return None, ["观测点id（找不到对应替代点）"]
        entry, message = BanklineSupplementService().record_resurvey(
            int(card["id"]), merged, observation_id=int(observation_id)
        )
        if entry is None:
            return None, [message]
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return super()._run_action(entry_id, action)
