"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)


# ===== 办件答复与整编关联 =====

class DispatchPayload(BaseModel):
    """窗口首次发送办件答复：答复号在同一办件内唯一，原号不可变。"""

    case_id: int
    station_code: str
    year: str
    form_no: str
    version: str
    remark: str | None = None


class ReissuePayload(BaseModel):
    """单位更正补发：必须挂在某一次已发送答复之下，同一版本在同一办件只记一份。"""

    case_id: int
    reply_no: str
    form_no: str
    version: str
    remark: str | None = None


class ReceiptPayload(BaseModel):
    """送达确认回执：确认可能延迟，未返回不影响另一窗口凭原答复号继续处理。"""

    case_id: int
    reply_no: str
    remark: str | None = None


class PickupPayload(BaseModel):
    """申请人凭原答复号领取；窗口动作要求幂等，可在补发回执未返回时继续处理。"""

    reply_no: str
    window: str | None = None
    remark: str | None = None


class ArchiveLinkPayload(BaseModel):
    """整编档案关联办件索引：审查时区分原发送依据与勘误后的材料。"""

    archive_id: int
    case_id: int
    reply_no: str
    reference_kind: str  # original / corrected
    remark: str | None = None


class ReplyQueryResult(BaseModel):
    """按答复回执查卷宗的聚合结果：原发送、补发处置与下一次可领取凭据分开返回。"""

    found: bool
    case: dict[str, Any] | None = None
    original: dict[str, Any] | None = None
    dispatches: list[dict[str, Any]] = Field(default_factory=list)
    next_pickup: dict[str, Any] | None = None
    archive_refs: list[dict[str, Any]] = Field(default_factory=list)
    message: str = ""
