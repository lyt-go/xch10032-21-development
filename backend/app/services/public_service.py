"""公众服务领域服务。

在通用资源骨架之外，维护「办件答复台账」：
- 办件首次发送答复生成不可变的原答复号（送达号），凭原号总能取回当时所发表号与版本；
- 单位更正补发挂在原答复下，同一版本在同一办件只记一份可查处置；
- 送达回执可能延迟甚至不返回，不阻断另一窗口凭原答复号继续办理；
- 答复号在办件内唯一，同站同年的其他独立办件材料不会串入本办件；
- 申请人凭原答复号领取，窗口动作幂等，并给出下一次可领取凭据。

台账作为办件记录的派生数据，随 public_service 模块一起持久化，
不引入新的存储表，沿用 store 的事务语义。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PublicServiceService(BaseModuleService):
    MODULE = "public_service"
    ENTITY = "服务记录"
    OPERATION_TERM = "受理请求"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "服务内容", "服务对象", "服务方式", "服务效果", "反馈评价",
        "服务人", "服务日期", "关联测站编号", "年度", "办件编号", "备注说明",
    ]
    REQUIRED_FIELDS = ["服务内容", "服务对象", "服务方式"]
    STATUS_ORDER = ["待受理", "已受理", "已答复", "补发待确认", "待领取", "已办结", "需跟进", "已评价"]
    ACTION_RULES = {
        "受理请求": "已受理",
        "提供答复": "已答复",
        "补发答复": "补发待确认",
        "送达确认": "待领取",
        "窗口领取": "已办结",
        "办结处理": "需跟进",
        "收集反馈": "已评价",
    }
    NEGATIVE_ACTIONS = []

    # ---- 台账存取 -------------------------------------------------------

    @staticmethod
    def _ledger(case: dict[str, Any]) -> list[dict[str, Any]]:
        return case.setdefault("答复台账", [])

    @staticmethod
    def _pickups(case: dict[str, Any]) -> list[dict[str, Any]]:
        return case.setdefault("领取记录", [])

    def _find_case(self, case_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, case_id)

    def find_by_reply_no(self, reply_no: str) -> dict[str, Any] | None:
        """按原答复号定位唯一办件；补发号不作为检索键，保证原号语义稳定。"""
        reply_no = reply_no.strip()
        for row in store.rows(self.MODULE):
            for item in row.get("答复台账", []):
                if item.get("原答复号") == reply_no:
                    return row
        return None

    @staticmethod
    def _dispatch_in(case: dict[str, Any], reply_no: str) -> dict[str, Any] | None:
        return next(
            (d for d in case.get("答复台账", []) if d.get("原答复号") == reply_no),
            None,
        )

    # ---- 发送事实：首次答复 ---------------------------------------------

    def register_dispatch(
        self,
        case_id: int,
        *,
        station_code: str,
        year: str,
        form_no: str,
        version: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            case = self._find_case(case_id)
            if case is None:
                return None, f"办件 {case_id} 不存在或已归档"
            station_code = station_code.strip()
            year = str(year).strip()
            form_no = form_no.strip()
            version = version.strip()
            if not (station_code and year and form_no and version):
                return None, "缺少测站编号、年度、表号或版本，无法登记发送"
            ledger = self._ledger(case)
            if ledger:
                return None, "该办件已存在首次答复，原答复号不可变更或重复登记"
            case["关联测站编号"] = station_code
            case["年度"] = year
            serial = self._case_serial(case_id, station_code, year)
            reply_no = self._build_reply_no(station_code, year, serial=serial)
            dispatch = {
                "原答复号": reply_no,
                "办件ID": case_id,
                "办件序号": serial,
                "测站编号": station_code,
                "年度": year,
                "表号": form_no,
                "版本": version,
                "材料类别": "原件",
                "发送类型": "首次答复",
                "发送时间": date.today().isoformat(),
                "送达回执": False,
                "回执时间": None,
                "补发记录": [],
                "备注": remark or "",
            }
            ledger.append(dispatch)
            case["办件编号"] = case.get("办件编号") or reply_no
            case["status"] = "已答复"
            case["pending"] = True
            return dispatch, f"首次答复已发送，原答复号 {reply_no}"

    # ---- 单位更正补发 ---------------------------------------------------

    def issue_reissue(
        self,
        case_id: int,
        reply_no: str,
        *,
        form_no: str,
        version: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            case = self._find_case(case_id)
            if case is None:
                return None, f"办件 {case_id} 不存在或已归档"
            dispatch = self._dispatch_in(case, reply_no.strip())
            if dispatch is None:
                return None, f"办件 {case_id} 内找不到原答复号 {reply_no}"
            version = version.strip()
            form_no = form_no.strip()
            if not (version and form_no):
                return None, "缺少补发表号或版本"
            # 同一版档案在同一办件只记一份可查处置
            existing_versions = {dispatch["版本"], *(r["版本"] for r in dispatch["补发记录"])}
            if version in existing_versions:
                return None, f"版本 {version} 在本办件已登记，同一版档案只记一份可查处置"
            seq = len(dispatch["补发记录"]) + 1
            reissue_no = self._build_reply_no(
                dispatch["测站编号"], dispatch["年度"],
                serial=int(dispatch["办件序号"]), reissue_seq=seq,
            )
            reissue = {
                "补发号": reissue_no,
                "原答复号": dispatch["原答复号"],
                "办件ID": case_id,
                "测站编号": dispatch["测站编号"],
                "年度": dispatch["年度"],
                "表号": form_no,
                "版本": version,
                "材料类别": "勘误材料",
                "发送类型": "单位更正补发",
                "发送时间": date.today().isoformat(),
                "送达回执": False,
                "回执时间": None,
                "处置状态": "补发待确认",
                "备注": remark or "",
            }
            dispatch["补发记录"].append(reissue)
            case["status"] = "补发待确认"
            case["pending"] = True
            return reissue, f"更正补发已发出（补发号 {reissue_no}），送达回执待返回；原答复号 {dispatch['原答复号']} 仍可办理"

    # ---- 送达回执确认（可能延迟）----------------------------------------

    def confirm_receipt(
        self, case_id: int, reply_no: str, *, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            case = self._find_case(case_id)
            if case is None:
                return None, f"办件 {case_id} 不存在或已归档"
            target = self._locate_delivery(case, reply_no.strip())
            if target is None:
                return None, f"办件 {case_id} 内找不到答复号 {reply_no}"
            if target["送达回执"]:
                return target, "送达回执已确认，重复回执不重复记账"
            target["送达回执"] = True
            target["回执时间"] = date.today().isoformat()
            if remark:
                target["备注"] = (target.get("备注") or "") + f"；{remark}"
            if "处置状态" in target:
                target["处置状态"] = "补发已送达"
            # 全部在途补发均已确认、且原件已确认后，办件进入可领取
            dispatch = self._dispatch_in(case, target.get("原答复号", reply_no.strip()))
            if dispatch and dispatch["送达回执"] and all(
                r["送达回执"] for r in dispatch["补发记录"]
            ):
                case["status"] = "待领取"
            return target, f"{reply_no} 送达回执已确认"

    def _locate_delivery(self, case: dict[str, Any], reply_no: str) -> dict[str, Any] | None:
        """回执既可能针对原答复，也可能针对某次补发。"""
        for dispatch in case.get("答复台账", []):
            if dispatch["原答复号"] == reply_no:
                return dispatch
            for reissue in dispatch["补发记录"]:
                if reissue["补发号"] == reply_no:
                    return reissue
        return None

    # ---- 窗口领取：幂等、跨窗口、回执未返回也可办 ------------------------

    def pickup_by_reply_no(
        self, reply_no: str, *, window: str | None = None, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            case = self.find_by_reply_no(reply_no)
            if case is None:
                return None, f"原答复号 {reply_no} 查无对应办件"
            original = self._dispatch_in(case, reply_no.strip())
            if original is None:
                return None, "领取必须凭原答复号，补发号不能直接领取"
            pickups = self._pickups(case)
            window = (window or "综合窗口").strip()
            # 幂等：同一窗口重复领取返回既有凭据，不重复记账
            for record in pickups:
                if record["窗口"] == window and record["原答复号"] == original["原答复号"]:
                    return record, "该窗口已办理领取，沿用既有凭据，不重复记账"
            pending_reissues = [
                r for r in original["补发记录"] if not r["送达回执"]
            ]
            token = self._token(original["原答复号"], len(pickups) + 1, window)
            record = {
                "领取凭据": token,
                "原答复号": original["原答复号"],
                "办件ID": case["id"],
                "窗口": window,
                "领取序号": len(pickups) + 1,
                "领取时间": date.today().isoformat(),
                "当时表号": original["表号"],
                "当时版本": original["版本"],
                "待确认补发数": len(pending_reissues),
                "备注": remark or "",
            }
            pickups.append(record)
            if case["status"] != "已办结":
                case["status"] = "已办结"
            case["pending"] = False
            record["下一次可领取凭据"] = self._token(
                original["原答复号"], len(pickups) + 1, window
            )
            note = "（存在补发回执未返回，已按原答复号继续办理）" if pending_reissues else ""
            return record, f"领取已受理，本次凭据 {token}，下一次可领取凭据 {record['下一次可领取凭据']}{note}"

    def next_pickup_credential(self, reply_no: str) -> dict[str, Any] | None:
        """查询下一次可领取凭据：不写入任何数据，纯读。

        已领取 n 次时，下一次序号为 n+1，绝不与已发凭据撞号。
        """
        case = self.find_by_reply_no(reply_no.strip())
        if case is None:
            return None
        original = self._dispatch_in(case, reply_no.strip())
        if original is None:
            return None
        pickups = case.get("领取记录", [])
        last_window = pickups[-1]["窗口"] if pickups else "综合窗口"
        next_seq = len(pickups) + 1
        return {
            "原答复号": original["原答复号"],
            "办件ID": case["id"],
            "本次已发凭据": pickups[-1]["领取凭据"] if pickups else None,
            "下一次凭据": self._token(original["原答复号"], next_seq, last_window),
            "下一次序号": next_seq,
            "已领取次数": len(pickups),
            "待确认补发数": sum(1 for r in original["补发记录"] if not r["送达回执"]),
        }

    @staticmethod
    def _token(reply_no: str, seq: int, window: str) -> str:
        return f"{reply_no}-L{seq:02d}-{window}"

    # ---- 按答复回执查卷宗（公众服务入口）--------------------------------

    def lookup_by_reply_no(self, reply_no: str) -> dict[str, Any]:
        """原答复号 → 办件 + 发送事实链 + 整编引用 + 下一领取凭据。

        只返回该答复号所属办件的数据；同站同年其他独立办件（例如办件 B）
        的材料不会出现在结果中。
        """
        reply_no = reply_no.strip()
        case = self.find_by_reply_no(reply_no)
        if case is None:
            return {"found": False, "message": f"原答复号 {reply_no} 未查询到办件"}
        dispatch = self._dispatch_in(case, reply_no)
        if dispatch is None:
            return {"found": False, "message": f"原答复号 {reply_no} 未查询到发送记录"}
        return {
            "found": True,
            "message": "ok",
            "case": {
                "id": case["id"],
                "服务内容": case.get("服务内容"),
                "服务对象": case.get("服务对象"),
                "办件编号": case.get("办件编号"),
                "关联测站编号": case.get("关联测站编号"),
                "年度": case.get("年度"),
                "status": case.get("status"),
            },
            "original": {
                "原答复号": dispatch["原答复号"],
                "表号": dispatch["表号"],
                "版本": dispatch["版本"],
                "材料类别": dispatch["材料类别"],
                "发送时间": dispatch["发送时间"],
                "送达回执": dispatch["送达回执"],
            },
            "dispatches": self._flatten_dispatch(dispatch),
            "next_pickup": self.next_pickup_credential(reply_no),
            "archive_refs": case.get("档案引用", []),
        }

    @staticmethod
    def _flatten_dispatch(dispatch: dict[str, Any]) -> list[dict[str, Any]]:
        """把原件与各次勘误材料拉平成一条可查的发送事实链，按时间排列。"""
        keys = ("材料类别", "发送类型", "表号", "版本", "发送时间", "送达回执", "回执时间")
        chain = [{k: dispatch.get(k) for k in keys} | {"答复号": dispatch["原答复号"]}]
        for reissue in dispatch["补发记录"]:
            chain.append(
                {k: reissue.get(k) for k in keys}
                | {"答复号": reissue["补发号"], "处置状态": reissue.get("处置状态")}
            )
        return chain

    # ---- 整编侧消费发送事实 ---------------------------------------------

    def dispatch_facts_for_case(self, case_id: int) -> list[dict[str, Any]]:
        """供资料整编消费的办件索引：只暴露本办件的发送事实，不跨办件。"""
        case = self._find_case(case_id)
        if case is None:
            return []
        facts: list[dict[str, Any]] = []
        for dispatch in case.get("答复台账", []):
            facts.append({
                "办件ID": case["id"],
                "原答复号": dispatch["原答复号"],
                "测站编号": dispatch["测站编号"],
                "年度": dispatch["年度"],
                "表号": dispatch["表号"],
                "版本": dispatch["版本"],
                "材料类别": "原件",
                "送达回执": dispatch["送达回执"],
            })
            for reissue in dispatch["补发记录"]:
                facts.append({
                    "办件ID": case["id"],
                    "原答复号": reissue["原答复号"],
                    "补发号": reissue["补发号"],
                    "测站编号": reissue["测站编号"],
                    "年度": reissue["年度"],
                    "表号": reissue["表号"],
                    "版本": reissue["版本"],
                    "材料类别": "勘误材料",
                    "送达回执": reissue["送达回执"],
                })
        return facts

    def attach_archive_reference(
        self,
        case_id: int,
        reply_no: str,
        *,
        archive_id: int,
        reference_kind: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """整编审查档案时登记引用：区分原发送依据与勘误后的材料（自带事务）。"""
        reference_kind = reference_kind.strip()
        if reference_kind not in ("original", "corrected"):
            return None, "引用类别只能是 original（原发送依据）或 corrected（勘误材料）"
        with store.edit_many(self.MODULE):
            return self._attach_archive_reference(
                case_id, reply_no,
                archive_id=archive_id, reference_kind=reference_kind, remark=remark,
            )

    def _attach_archive_reference(
        self,
        case_id: int,
        reply_no: str,
        *,
        archive_id: int,
        reference_kind: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """无事务内部实现：必须在已覆盖 public_service 的活动事务里调用。"""
        case = self._find_case(case_id)
        if case is None:
            return None, f"办件 {case_id} 不存在或已归档"
        dispatch = self._dispatch_in(case, reply_no.strip())
        if dispatch is None:
            return None, f"办件 {case_id} 内找不到原答复号 {reply_no}"
        if reference_kind == "corrected" and not dispatch["补发记录"]:
            return None, "该办件没有勘误补发记录，不能登记 corrected 引用"
        refs = case.setdefault("档案引用", [])
        duplicated = next(
            (r for r in refs
             if r["整编档案ID"] == archive_id and r["引用类别"] == reference_kind),
            None,
        )
        if duplicated:
            return duplicated, "该档案引用已登记，不重复记账"
        ref = {
            "整编档案ID": archive_id,
            "办件ID": case_id,
            "原答复号": dispatch["原答复号"],
            "引用类别": reference_kind,
            "引用说明": "原发送依据" if reference_kind == "original" else "勘误后的材料",
            "登记时间": date.today().isoformat(),
            "备注": remark or "",
        }
        refs.append(ref)
        return ref, "档案引用已登记"

    def _case_serial(self, case_id: int, station_code: str, year: str) -> int:
        """同站同年按首次发送先后分配办件序号：办件 A=1、办件 B=2……

        只统计已产生发送台账（已首次答复）的办件，取其最大序号 +1，
        这样后登记但 id 更小的办件不会抢占已用字母，保证答复号全局不撞号。
        """
        serials: list[int] = []
        for row in store.rows(self.MODULE):
            if row.get("关联测站编号") != station_code or str(row.get("年度")) != str(year):
                continue
            for dispatch in row.get("答复台账", []):
                if dispatch.get("办件序号"):
                    serials.append(int(dispatch["办件序号"]))
        return max(serials, default=0) + 1

    @staticmethod
    def _build_reply_no(
        station_code: str, year: str, *, serial: int, reissue_seq: int = 0
    ) -> str:
        # 例：BJ-2026-STAT003-A01（办件 A 首次答复）；补发号 BJ-2026-STAT003-A02、A03……
        # 同站同年的办件 B 独立编号为 BJ-2026-STAT003-B01，不会并入办件 A。
        letter = chr(ord("A") + serial - 1) if serial <= 26 else f"C{serial}"
        compact_station = station_code.replace("-", "")
        return f"BJ-{year}-{compact_station}-{letter}{reissue_seq + 1:02d}"
