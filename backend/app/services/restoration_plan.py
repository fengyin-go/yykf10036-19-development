"""restoration_plan领域服务"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.services.handover import SAMPLE_RETEST, handover_service, _is_valid, _text
from app.store import store

class RestorationPlanService(BaseModuleService):
    MODULE = "restoration_plan"
    ENTITY = "\u65b9\u6848"
    OPERATION_TERM = "\u5ba1\u6279\u65b9\u6848"
    LIST_FIELDS = ["\u65b9\u6848\u7f16\u53f7", "\u6587\u7269\u540d\u79f0", "\u4fee\u590d\u76ee\u6807", "\u91c7\u7528\u6280\u672f", "\u9884\u8ba1\u5de5\u671f", "\u65b9\u6848\u7f16\u5236", "\u65b9\u6848\u72b6\u6001", "\u5907\u6ce8\u8bf4\u660e"]
    REQUIRED_FIELDS = ["\u65b9\u6848\u7f16\u53f7", "\u6587\u7269\u540d\u79f0", "\u4fee\u590d\u76ee\u6807"]
    STATUS_ORDER = ["\u8349\u7a3f", "\u5f85\u5ba1\u6279", "\u5df2\u6279\u51c6", "\u5df2\u7ec8\u6b62"]
    ACTION_RULES = {"\u5ba1\u6279\u65b9\u6848": "\u5df2\u6279\u51c6", "\u8c03\u6574\u65b9\u6848": "\u5f85\u5ba1\u6279", "\u7ec8\u6b62\u65b9\u6848": "\u5df2\u7ec8\u6b62"}
    NEGATIVE_ACTIONS = []

    def get_plans_by_relic(self, relic_name: str) -> list[dict[str, Any]]:
        rows = store.rows(self.MODULE)
        return [row for row in rows if row.get("文物名称") == relic_name]

    def get_approved_plans(self) -> list[dict[str, Any]]:
        rows = store.rows(self.MODULE)
        return [row for row in rows if row.get("status") == "已批准"]

    def technology_breakdown(self) -> dict[str, int]:
        rows = store.rows(self.MODULE)
        bd: dict[str, int] = {}
        for row in rows:
            t = row.get("采用技术", "未指定")
            bd[t] = bd.get(t, 0) + 1
        return dict(sorted(bd.items(), key=lambda kv: -kv[1]))

    def suggest_material_requisition(self, relic_name: str) -> dict[str, Any]:
        plans = self.get_plans_by_relic(relic_name)
        approved = [p for p in plans if p.get("status") == "已批准"]
        if not approved:
            return {"status": "no_plan", "message": f"文物「{relic_name}」无已批准的修复方案"}
        eval_rows = store.rows("condition_eval")
        evals = [e for e in eval_rows if e.get("文物名称") == relic_name and e.get("status") == "已确认"]
        disease_types = list(set(e.get("病害类型") for e in evals))
        return {"status": "ready", "relic": relic_name, "disease_types": disease_types,
                "suggested_materials": [f"{t}专用修复材料" for t in disease_types],
                "plan_id": approved[0].get("id")}

    def handover_readiness(self, entry_id: int) -> dict[str, Any]:
        """按并审移交件判断方案实际可准备、可批准的评估部位。

        - 可批准：部位在已接收移交件里有有效结论，且后续复测没有推翻它；
        - 可准备：有评估记录但尚未收到有效结论（待补记录、待复测），可先做准备工作；
        - 不可办理：无任何评估记录的部位，不列入方案范围。
        """
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"status": "not_found", "message": f"{self.ENTITY} {entry_id} 不存在或已归档"}
        relic = _text(entry.get("文物名称"))
        round_no = _text(entry.get("鉴定轮次"))

        handovers = handover_service.list_handovers(relic=relic or None)
        if round_no:
            handovers = [h for h in handovers if _text(h.get("鉴定轮次")) == round_no]

        accepted_parts: dict[str, dict[str, Any]] = {}
        pending_parts: dict[str, dict[str, Any]] = {}
        for handover in handovers:
            for item in handover.get("items", []):
                part = _text(item.get("评估部位"))
                if not part:
                    continue
                if item.get("接收状态") == "已接收" and item.get("有效结论"):
                    accepted_parts[part] = {
                        "评估部位": part,
                        "评估单": item.get("评估单"),
                        "样本来源": item.get("样本来源"),
                        "结论状态": item.get("结论状态"),
                        "受损程度": item.get("受损程度"),
                        "依据说明": item.get("依据说明"),
                        "接收移交件": handover.get("id"),
                        "移交单号": handover.get("移交单号"),
                        "移交状态": handover.get("状态"),
                    }
                else:
                    pending_parts[part] = {
                        "评估部位": part,
                        "评估单": item.get("评估单"),
                        "样本来源": item.get("样本来源"),
                        "结论状态": item.get("结论状态"),
                        "原因": item.get("冲突说明")
                        or f"结论状态为「{item.get('结论状态') or '未标注'}」，尚无有效结论",
                        "移交单号": handover.get("移交单号"),
                    }

        # 接收之后又有迟达复测、或后续复测明确结论的，已接收结论不能直接批准；
        # 必须把新评估单重新并审接收后才可批准。
        for part in list(accepted_parts):
            accepted = accepted_parts[part]
            accepted_at = self._accepted_at(accepted)
            later = [
                row for row in store.rows("condition_eval")
                if _text(row.get("文物名称")) == relic
                and (not round_no or _text(row.get("鉴定轮次")) == round_no)
                and _text(row.get("评估部位")) == part
                and int(row.get("id", 0) or 0) != int(accepted.get("评估单", 0) or 0)
                and (
                    _text(row.get("提交时间")) > accepted_at
                    or (_text(row.get("样本来源")) == SAMPLE_RETEST and _is_valid(row))
                )
            ]
            if later:
                pending_parts[part] = {
                    "评估部位": part,
                    "评估单": accepted.get("评估单"),
                    "样本来源": accepted.get("样本来源"),
                    "结论状态": accepted.get("结论状态"),
                    "原因": (
                        "接收后有迟达复测补报（"
                        + "、".join(
                            f"评估单 {row.get('id')}·{_text(row.get('样本来源'))}"
                            for row in later)
                        + "），需重新并审后再批准"
                    ),
                    "移交单号": accepted.get("移交单号"),
                }
                accepted_parts.pop(part, None)
                accepted["移交状态"] = "待重新并审"

        pending_parts = {part: row for part, row in pending_parts.items() if part not in accepted_parts}
        return {
            "status": "ready" if accepted_parts else "blocked",
            "relic": relic,
            "round": round_no,
            "approved_ready": list(accepted_parts.values()),
            "prepare_ready": list(pending_parts.values()),
            "handovers": [
                {
                    "id": handover.get("id"),
                    "移交单号": handover.get("移交单号"),
                    "状态": handover.get("状态"),
                    "范围": handover.get("范围"),
                    "待接收": [item.get("评估部位") for item in handover.get("items", [])
                               if item.get("接收状态") != "已接收"],
                }
                for handover in handovers
            ],
        }

    @staticmethod
    def _accepted_at(accepted: dict[str, Any]) -> str:
        handover = handover_service.get(int(accepted.get("接收移交件", 0) or 0))
        if handover is None:
            return ""
        times = [
            _text(record.get("接收时间"))
            for record in handover.get("接收记录", [])
            if accepted.get("评估部位") in (record.get("接收部位") or [])
        ]
        return max(times, default="")

    @staticmethod
    def _approval_note(entry: dict[str, Any], readiness: dict[str, Any]) -> str:
        approved = "、".join(item["评估部位"] for item in readiness["approved_ready"])
        note = f"依据并审移交件批准可修复部位：{approved}"
        pending = readiness.get("prepare_ready") or []
        if pending:
            note += "；待补记录部位：" + "、".join(
                f"{item['评估部位']}（{item['原因']}）" for item in pending)
        old = _text(entry.get("备注说明"))
        return f"{old}；{note}" if old else note

    def run_action(self, entry_id: int, action: str) -> tuple:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "审批方案":
            readiness = self.handover_readiness(entry_id)
            if readiness.get("status") == "not_found":
                return None, readiness.get("message", "方案不存在")
            if not readiness.get("handovers"):
                # 未纳入并审移交的历史方案沿用原规则：至少要有已确认评估
                relic_name = entry.get("文物名称", "")
                eval_rows = store.rows("condition_eval")
                confirmed = [
                    e for e in eval_rows
                    if e.get("文物名称") == relic_name and e.get("status") == "已确认"
                ]
                if not confirmed:
                    return None, f"文物「{relic_name}」尚无已确认的病害评估，方案不能审批"
            elif not readiness.get("approved_ready"):
                pending = readiness.get("prepare_ready") or []
                detail = "、".join(
                    f"{item['评估部位']}（{item['原因']}）" for item in pending
                ) or "尚无已接收的并审移交件"
                return None, (
                    f"文物「{_text(entry.get('文物名称'))}」没有可批准的有效结论部位："
                    f"{detail}；方案可先准备，不能批准"
                )
            if readiness.get("handovers"):
                entry["可批准部位"] = [item["评估部位"] for item in readiness["approved_ready"]]
                entry["待补部位"] = [item["评估部位"] for item in readiness.get("prepare_ready", [])]
                entry["依据移交件"] = sorted({
                    item["移交单号"] for item in readiness["approved_ready"]})
                entry["备注说明"] = self._approval_note(entry, readiness)
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry["status"] = target
        entry["pending"] = target != self.STATUS_ORDER[-1]
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
