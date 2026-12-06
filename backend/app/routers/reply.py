"""办件答复回执路由：公众服务按答复号查卷宗、补发、回执与窗口领取的专用入口。

与通用资源路由并列，路由前缀 /api/reply，承载带领域语义的写操作；
通用 /api/public_service 仍负责列表、登记和普通状态动作。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.schemas import (
    ActionResult,
    ArchiveLinkPayload,
    DispatchPayload,
    PickupPayload,
    ReceiptPayload,
    ReissuePayload,
    ReplyQueryResult,
)
from app.services.hydrology_archive import HydrologyArchiveService
from app.services.public_service import PublicServiceService

router = APIRouter(prefix="/api/reply", tags=["办件答复回执"])

public_service = PublicServiceService()
archive_service = HydrologyArchiveService()


def _result(entry: dict[str, Any] | None, message: str) -> ActionResult:
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/lookup", response_model=ReplyQueryResult)
def lookup_by_reply_no(reply_no: str) -> ReplyQueryResult:
    """公众服务入口：凭办件答复号查询历史整编档案与发送事实链。"""
    data = public_service.lookup_by_reply_no(reply_no)
    return ReplyQueryResult(**data)


@router.get("/cases/{case_id}/facts")
def case_dispatch_facts(case_id: int) -> dict[str, Any]:
    """资料整编消费的办件索引：本办件全部发送事实（原件 + 勘误材料）。"""
    facts = public_service.dispatch_facts_for_case(case_id)
    return {"case_id": case_id, "facts": facts, "total": len(facts)}


@router.get("/archive-index")
def archive_case_index() -> dict[str, Any]:
    """整编侧办件索引总览：发送事实与档案引用，审查时区分原件与勘误材料。"""
    items = archive_service.case_index_overview()
    return {"items": items, "total": len(items)}


@router.post("/dispatch", response_model=ActionResult)
def register_dispatch(payload: DispatchPayload) -> ActionResult:
    """窗口首次发送办件答复，生成不可变的原答复号（送达号）。"""
    entry, message = public_service.register_dispatch(
        payload.case_id,
        station_code=payload.station_code,
        year=payload.year,
        form_no=payload.form_no,
        version=payload.version,
        remark=payload.remark,
    )
    return _result(entry, message)


@router.post("/reissue", response_model=ActionResult)
def issue_reissue(payload: ReissuePayload) -> ActionResult:
    """单位更正补发；同一版档案在同一办件只记一份可查处置。"""
    entry, message = public_service.issue_reissue(
        payload.case_id,
        payload.reply_no,
        form_no=payload.form_no,
        version=payload.version,
        remark=payload.remark,
    )
    return _result(entry, message)


@router.post("/receipt", response_model=ActionResult)
def confirm_receipt(payload: ReceiptPayload) -> ActionResult:
    """送达回执确认；回执延迟返回时幂等登记，不影响原答复号继续办理。"""
    entry, message = public_service.confirm_receipt(
        payload.case_id, payload.reply_no, remark=payload.remark
    )
    return _result(entry, message)


@router.post("/pickup", response_model=ActionResult)
def pickup_by_reply_no(payload: PickupPayload) -> ActionResult:
    """申请人凭原答复号领取；补发回执未返回时另一窗口仍可继续处理。"""
    entry, message = public_service.pickup_by_reply_no(
        payload.reply_no, window=payload.window, remark=payload.remark
    )
    return _result(entry, message)


@router.post("/archive-link", response_model=ActionResult)
def link_archive(payload: ArchiveLinkPayload) -> ActionResult:
    """整编档案关联办件索引，区分原发送依据与勘误后的材料。"""
    entry, message = archive_service.link_case_index(
        payload.archive_id,
        payload.case_id,
        payload.reply_no,
        reference_kind=payload.reference_kind,
        remark=payload.remark,
    )
    return _result(entry, message)
