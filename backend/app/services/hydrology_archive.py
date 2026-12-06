"""资料整编领域服务。

在通用资源骨架之外，向公众服务消费办件发送事实：
- 整编档案通过「关联办件索引」挂到具体办件的原答复号上；
- 审查档案引用时区分原发送依据（original）与勘误后的材料（corrected）；
- 只引用本办件的发送事实，同站同年其他独立办件的材料不得作为本档案的已发答复。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.public_service import PublicServiceService


class HydrologyArchiveService(BaseModuleService):
    MODULE = "hydrology_archive"
    ENTITY = "整编档案"
    OPERATION_TERM = "开始整编"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "整编年度", "整编项目", "原始数据", "整编成果", "整编规范",
        "整编人", "完成日期", "关联办件索引", "引用类别", "备注说明",
    ]
    REQUIRED_FIELDS = ["整编年度", "整编项目", "原始数据"]
    STATUS_ORDER = ["待整编", "整编中", "已审查", "已刊印", "已归档"]
    ACTION_RULES = {
        "开始整编": "整编中",
        "完成整编": "已审查",
        "审查确认": "已刊印",
        "刊印发文": "已归档",
        "关联办件索引": "已审查",
    }
    NEGATIVE_ACTIONS = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "关联办件索引":
            values = values or {}
            missing = [key for key in ("case_id", "reply_no", "reference_kind") if not values.get(key)]
            if missing:
                return None, f"关联办件索引缺少参数：{'、'.join(missing)}"
            return self.link_case_index(
                entry_id,
                int(values["case_id"]),
                str(values["reply_no"]).strip(),
                reference_kind=str(values["reference_kind"]).strip(),
                remark=values.get("remark"),
            )
        return super().run_action(entry_id, action, values)

    def link_case_index(
        self,
        archive_id: int,
        case_id: int,
        reply_no: str,
        *,
        reference_kind: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """把整编档案关联到办件答复，并在公众服务侧登记档案引用。"""
        from app.store import store

        reference_kind = reference_kind.strip()
        if reference_kind not in ("original", "corrected"):
            return None, "引用类别只能是 original（原发送依据）或 corrected（勘误材料）"
        public_service: PublicServiceService = PublicServiceService()
        # 先校验发送事实存在且属于该办件：跨办件材料在这里被挡住
        facts = public_service.dispatch_facts_for_case(case_id)
        if not facts:
            return None, f"办件 {case_id} 没有可引用的发送事实，无法关联"
        if not any(f.get("原答复号") == reply_no.strip() for f in facts):
            return None, f"原答复号 {reply_no} 不属于办件 {case_id}，不能引用其他办件材料"
        kind_match = [f for f in facts if f.get("材料类别") == ("原件" if reference_kind == "original" else "勘误材料")]
        if not kind_match:
            return None, "该办件不存在对应类别的发送材料"

        with store.edit_many(self.MODULE, public_service.MODULE) as txn:
            archive = next(
                (row for row in txn.records[self.MODULE] if row["id"] == archive_id), None
            )
            if archive is None:
                return None, f"整编档案 {archive_id} 不存在或已归档"
            # 同一事务内登记公众服务侧引用，避免跨模块嵌套事务锁库
            ref, message = public_service._attach_archive_reference(
                case_id,
                reply_no,
                archive_id=archive_id,
                reference_kind=reference_kind,
                remark=remark,
            )
            if ref is None:
                return None, message
            archive["关联办件索引"] = f"办件{case_id}/{reply_no}"
            archive["引用类别"] = "原发送依据" if reference_kind == "original" else "勘误后的材料"
            if archive["status"] == "待整编":
                archive["status"] = "整编中"
            elif archive["status"] == "整编中":
                archive["status"] = "已审查"
            archive["pending"] = archive["status"] != "已归档"
            return archive, f"整编档案已关联办件索引：{message}"

    def case_index_overview(self) -> list[dict[str, Any]]:
        """整编视角的办件索引：每个办件的发送事实与档案引用，供审查时核对。"""
        from app.store import store

        overview: list[dict[str, Any]] = []
        for case in store.rows("public_service"):
            if not case.get("答复台账"):
                continue
            overview.append({
                "办件ID": case["id"],
                "办件编号": case.get("办件编号"),
                "服务对象": case.get("服务对象"),
                "测站编号": case.get("关联测站编号"),
                "年度": case.get("年度"),
                "status": case.get("status"),
                "发送事实": PublicServiceService().dispatch_facts_for_case(case["id"]),
                "档案引用": case.get("档案引用", []),
            })
        return overview
