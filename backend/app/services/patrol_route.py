"""巡护路线领域服务：核心业务 - 路线发布时自动生成任务单，串联界桩途经点。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PatrolRouteService(BaseModuleService):
    MODULE = "patrol_route"
    ENTITY = "路线"
    OPERATION_TERM = "发布路线"
    ACTION_HOLD = None
    LIST_FIELDS = ["路线名称", "起止点位", "巡护频次", "负责河段", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["路线名称", "起止点位", "巡护频次"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布路线": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super()._run_action(entry_id, action)
        if entry and action == "发布路线":
            # 跨模块数据流：发布路线时自动生成任务派发单
            dispatch = store.auto_generate_dispatch(entry_id)
            if dispatch:
                message += "，已自动生成任务派发单"
        return entry, message

    def get_route_detail(self, route_id: int) -> dict[str, Any] | None:
        """获取路线详情，含关联的水样、物种、界桩途经点与岸线复测回执。"""
        route = store.find(self.MODULE, route_id)
        if route is None:
            return None
        return {
            "route": route,
            "samples": store.get_route_samples(route_id),
            "species": store.get_route_species(route_id),
            "waypoints": store.get_route_waypoints(route_id),
            # 巡护路线用岸线复测单登记的对应河段回执；按补测卡去重，一段只算一次。
            "bankline_resurveys": [
                row for row in store.rows("bankline_resurvey")
                if str(row.get("巡护路线id", "")) == str(route_id)
            ],
            "bankline_reach": route.get("负责河段", ""),
        }