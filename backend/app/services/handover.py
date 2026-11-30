"""并审移交件：把同一文物、同一鉴定轮次的多条评估单按实际评估部位批量移交方案组。

设计约束（与业务口径一一对应）：
- 一份移交件只对应一个文物 + 一个鉴定轮次，范围落到「评估部位」而不是评估单数量；
- 同一轮次重复提交时，已经接收且未变化的部位只做「沿用」，不重复写入；
  新移交件里保留对原移交件的引用，历史结论可按原移交件查回；
- 同一部位同时存在原始样本与迟达复测补报时，必须分样本记录；
- 没有有效结论（含未解决的样本冲突）的部位只能进入「待补记录」，不得被接收或批准。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

EVAL_MODULE = "condition_eval"
HANDOVER_MODULE = "eval_handover"
VALID_CONCLUSION = "明确"
SAMPLE_ORIGINAL = "原始检查"
SAMPLE_RETEST = "复测补报"

SOURCE_ORDER = {SAMPLE_ORIGINAL: 0, SAMPLE_RETEST: 1}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _sort_key(row: dict[str, Any]) -> tuple[str, int]:
    return (_text(row.get("提交时间")), int(row.get("id", 0) or 0))


def _sample_source(row: dict[str, Any]) -> str:
    return _text(row.get("样本来源")) or SAMPLE_ORIGINAL


def _is_valid(row: dict[str, Any] | None) -> bool:
    """有效结论：评估单已确认，且结论状态为明确。"""
    if row is None:
        return False
    return row.get("status") == "已确认" and _text(row.get("结论状态")) == VALID_CONCLUSION


def _eval_rows(relic: str, round_no: str, part: str | None = None) -> list[dict[str, Any]]:
    rows = store.rows(EVAL_MODULE)
    result = [
        row for row in rows
        if _text(row.get("文物名称")) == relic and _text(row.get("鉴定轮次")) == round_no
    ]
    if part is not None:
        result = [row for row in result if _text(row.get("评估部位")) == part]
    return sorted(result, key=_sort_key)


def _snapshot(row: dict[str, Any], *, adopted: bool) -> dict[str, Any]:
    return {
        "评估单": int(row.get("id", 0) or 0),
        "评估部位": _text(row.get("评估部位")),
        "病害类型": row.get("病害类型"),
        "受损程度": row.get("受损程度"),
        "检测方法": row.get("检测方法"),
        "结论状态": _text(row.get("结论状态")),
        "样本来源": _sample_source(row),
        "依据说明": _text(row.get("依据说明")),
        "提交时间": _text(row.get("提交时间")),
        "评估状态": row.get("status"),
        "有效结论": _is_valid(row),
        "采用": adopted,
    }


def _all_handovers() -> list[dict[str, Any]]:
    return store.rows(HANDOVER_MODULE)


def _next_id() -> int:
    return max((int(row.get("id", 0) or 0) for row in _all_handovers()), default=0) + 1


def _next_number(relic: str, round_no: str) -> str:
    prefix = f"JD-{round_no.replace('-', '')}"
    used = [
        _text(row.get("移交单号"))
        for row in _all_handovers()
        if _text(row.get("文物名称")) == relic and _text(row.get("鉴定轮次")) == round_no
    ]
    return f"{prefix}-{len(used) + 1:03d}"


def _prior_items(relic: str, round_no: str) -> list[dict[str, Any]]:
    """按部位汇总历次移交件里真正写入过的条目。"""
    items: list[dict[str, Any]] = []
    for handover in _all_handovers():
        if _text(handover.get("文物名称")) != relic or _text(handover.get("鉴定轮次")) != round_no:
            continue
        for item in handover.get("items", []):
            items.append({**item, "_handover_id": handover.get("id"),
                          "_handover_no": handover.get("移交单号")})
    return items


def _prior_item_for_part(relic: str, round_no: str, part: str) -> dict[str, Any] | None:
    rows = [item for item in _prior_items(relic, round_no) if item.get("评估部位") == part]
    if not rows:
        return None
    return max(rows, key=lambda item: (
        _text(item.get("提交时间")), int(item.get("_handover_id", 0) or 0)))


def _refresh_status(handover: dict[str, Any]) -> None:
    if _text(handover.get("状态")) == "已办结":
        return
    items = handover.get("items", [])
    if not items:
        return
    states = [_text(item.get("接收状态")) for item in items]
    if all(state == "已接收" for state in states):
        handover["状态"] = "已接收"
    elif any(state == "已接收" for state in states):
        handover["状态"] = "部分接收"
    elif any(state.startswith("已由后续") for state in states):
        handover["状态"] = "已被后续移交件更新"
    else:
        handover["状态"] = "待接收"


def _mark_superseded(
    relic: str, round_no: str, part: str, handover: dict[str, Any],
) -> None:
    """把同部位此前的待接收条目标记为被后续移交件替代，保留查回线索。"""
    for old in _all_handovers():
        if old is handover:
            continue
        if _text(old.get("文物名称")) != relic or _text(old.get("鉴定轮次")) != round_no:
            continue
        for item in old.get("items", []):
            if _text(item.get("评估部位")) != part:
                continue
            state = _text(item.get("接收状态"))
            if state == "待接收" or state.startswith("未接收"):
                item["接收状态"] = f"已由后续移交件 {handover.get('移交单号')} 替代"
                item["替代移交件"] = handover.get("id")
                _refresh_status(old)


def _handover_scope(handover: dict[str, Any]) -> list[str]:
    parts: list[str] = []
    for item in handover.get("items", []):
        part = _text(item.get("评估部位"))
        if part and part not in parts:
            parts.append(part)
    for item in handover.get("沿用项", []):
        part = _text(item.get("评估部位"))
        if part and part not in parts:
            parts.append(part)
    return parts


class HandoverService:
    MODULE = HANDOVER_MODULE
    ENTITY = "并审移交件"

    # ---------- 查询 ----------

    def rows(self) -> list[dict[str, Any]]:
        return _all_handovers()

    def get(self, handover_id: int) -> dict[str, Any] | None:
        return store.find(HANDOVER_MODULE, handover_id)

    def list_handovers(
        self, *, relic: str | None = None, round_no: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = _all_handovers()
        if relic:
            rows = [row for row in rows if _text(row.get("文物名称")) == relic]
        if round_no:
            rows = [row for row in rows if _text(row.get("鉴定轮次")) == round_no]
        if status:
            rows = [row for row in rows if _text(row.get("状态")) == status]
        return sorted(rows, key=lambda row: int(row.get("id", 0) or 0), reverse=True)

    def candidates(self, *, relic: str | None = None) -> list[dict[str, Any]]:
        """按文物 + 鉴定轮次给出可多选的评估单，范围落到评估部位。"""
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in store.rows(EVAL_MODULE):
            relic_name = _text(row.get("文物名称"))
            round_no = _text(row.get("鉴定轮次"))
            if not relic_name or not round_no:
                continue
            if relic and relic_name != relic:
                continue
            if not _text(row.get("评估部位")):
                continue
            groups.setdefault((relic_name, round_no), []).append(row)

        result: list[dict[str, Any]] = []
        for (relic_name, round_no), rows in sorted(groups.items()):
            parts: dict[str, list[dict[str, Any]]] = {}
            for row in sorted(rows, key=_sort_key):
                parts.setdefault(_text(row.get("评估部位")), []).append(row)
            part_views = []
            for part, part_rows in parts.items():
                latest = part_rows[-1]
                part_views.append({
                    "评估部位": part,
                    "最新评估单": int(latest.get("id", 0) or 0),
                    "结论状态": _text(latest.get("结论状态")),
                    "样本来源": _sample_source(latest),
                    "有效结论": _is_valid(latest),
                    "评估单": [dict(item) for item in part_rows],
                })
            result.append({
                "文物名称": relic_name,
                "鉴定轮次": round_no,
                "评估单数": len(rows),
                "部位": part_views,
                "可移交部位": [view["评估部位"] for view in part_views if view["有效结论"]],
                "待补部位": [view["评估部位"] for view in part_views if not view["有效结论"]],
            })
        return result

    def by_eval(self, eval_id: int) -> list[dict[str, Any]]:
        """按评估单查回它出现过的移交件，并注明是条目结论、样本明细还是沿用引用。"""
        result = []
        for handover in _all_handovers():
            hits: list[dict[str, Any]] = []
            for item in handover.get("items", []):
                if int(item.get("评估单", 0) or 0) == eval_id:
                    hits.append({
                        "命中方式": "条目结论",
                        "评估部位": item.get("评估部位"),
                        "写入类型": item.get("写入类型"),
                        "接收状态": item.get("接收状态"),
                        "说明": "该部位当时按此评估单移交",
                    })
                for sample in item.get("样本明细", []):
                    if int(sample.get("评估单", 0) or 0) != eval_id:
                        continue
                    if int(item.get("评估单", 0) or 0) == eval_id:
                        continue
                    hits.append({
                        "命中方式": "样本明细",
                        "评估部位": item.get("评估部位"),
                        "采用": sample.get("采用"),
                        "结论状态": sample.get("结论状态"),
                        "说明": "同部位样本留痕，未作为该次移交的采用结论",
                    })
            for item in handover.get("沿用项", []):
                if int(item.get("评估单", 0) or 0) == eval_id:
                    hits.append({
                        "命中方式": "沿用引用",
                        "评估部位": item.get("评估部位"),
                        "接收状态": item.get("接收状态"),
                        "说明": item.get("说明"),
                    })
            if hits:
                result.append({"移交件": handover, "命中条目": hits})
        return result

    # ---------- 提交 ----------

    def submit(
        self, *, relic: str, round_no: str, eval_ids: list[int],
        operator: str = "", remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        relic = _text(relic)
        round_no = _text(round_no)
        if not relic or not round_no:
            return None, "移交前必须指定文物名称和鉴定轮次"
        if not eval_ids:
            return None, "至少选择一条评估单才能发起并审移交"

        selected: list[dict[str, Any]] = []
        seen: set[int] = set()
        for eval_id in eval_ids:
            row = store.find(EVAL_MODULE, int(eval_id))
            if row is None:
                return None, f"评估单 {eval_id} 不存在或已归档"
            if int(eval_id) in seen:
                continue
            seen.add(int(eval_id))
            if _text(row.get("文物名称")) != relic:
                return None, (
                    f"评估单 {eval_id} 的文物为「{_text(row.get('文物名称'))}」，"
                    f"与移交件文物「{relic}」不一致；一份移交件只能对应同一文物"
                )
            if _text(row.get("鉴定轮次")) != round_no:
                return None, (
                    f"评估单 {eval_id} 的鉴定轮次为「{_text(row.get('鉴定轮次'))}」，"
                    f"与移交件轮次「{round_no}」不一致；一份移交件只能对应同一鉴定轮次"
                )
            if not _text(row.get("评估部位")):
                return None, f"评估单 {eval_id} 未填写评估部位，移交范围无法落到实际部位"
            selected.append(row)

        # 按部位归并，同一部位可同时包含原始样本与复测补报
        by_part: dict[str, list[dict[str, Any]]] = {}
        for row in sorted(selected, key=_sort_key):
            by_part.setdefault(_text(row.get("评估部位")), []).append(row)

        items: list[dict[str, Any]] = []
        carried: list[dict[str, Any]] = []
        pending_parts: list[str] = []

        for part, part_rows in by_part.items():
            effective = part_rows[-1]
            # 样本明细覆盖该部位本轮全部样本（含本次未选中但已存在的），
            # 办结回执据此按来源分列，避免原样本与复测补报混为一条。
            known_rows = _eval_rows(relic, round_no, part)
            samples = [
                _snapshot(row, adopted=int(row.get("id", 0) or 0) == int(effective.get("id", 0) or 0))
                for row in known_rows
            ]

            # 迟达结果：同部位存在本次未选中、但提交时间更晚的评估单
            newer = [
                row for row in _eval_rows(relic, round_no, part)
                if int(row.get("id", 0) or 0) not in {int(s.get("id", 0) or 0) for s in part_rows}
                and _sort_key(row) > _sort_key(effective)
            ]
            conflict = bool(newer)
            conflict_note = ""
            if newer:
                newer_desc = "、".join(
                    f"{_sample_source(row)}评估单 {row.get('id')}"
                    f"（结论{_text(row.get('结论状态')) or '未标注'}）"
                    for row in newer
                )
                conflict_note = (
                    f"所选评估单 {effective.get('id')} 之后还有迟达结果：{newer_desc}；"
                    "原样本与补报不得混用，请把更新评估单一并提交后再接收"
                )
            elif len({_text(row.get("结论状态")) for row in part_rows}) > 1:
                conflict_note = "同一部位存在多份不同结论的样本，已按最新样本采用，其余样本单独留痕"

            valid = _is_valid(effective) and not conflict
            if not valid:
                pending_parts.append(part)

            # 写入判定先于有效结论：同一轮次同部位同评估单已接收过，只沿用不重写；
            # 换了评估单（更正）或补上缺漏项才算新写入，即便本次结论仍待补。
            prior = _prior_item_for_part(relic, round_no, part)
            effective_id = int(effective.get("id", 0) or 0)
            if prior is None:
                write_type = "新增"
            elif int(prior.get("评估单", 0) or 0) == effective_id:
                write_type = "沿用"
            elif not prior.get("有效结论") and valid:
                write_type = "补充"
            elif not prior.get("有效结论") and not valid:
                write_type = "沿用"
            else:
                write_type = "更正"

            if write_type == "沿用":
                carried.append({
                    "评估部位": part,
                    "评估单": prior.get("评估单"),
                    "提交时间": prior.get("提交时间"),
                    "所属移交件": prior.get("_handover_id"),
                    "移交单号": prior.get("_handover_no"),
                    "有效结论": prior.get("有效结论"),
                    "接收状态": prior.get("接收状态"),
                    "说明": (
                        "同一轮次已接收且结论未变化，本次不重复写入，可按原移交件查回"
                        if prior.get("接收状态") == "已接收"
                        else "同一轮次同一评估单仍在待接收，本次不重复写入，跟随原移交件办理"
                    ),
                })
                continue

            item = {
                "序号": len(items) + 1,
                "评估部位": part,
                "评估单": effective_id,
                "病害类型": effective.get("病害类型"),
                "受损程度": effective.get("受损程度"),
                "检测方法": effective.get("检测方法"),
                "结论状态": _text(effective.get("结论状态")),
                "样本来源": _sample_source(effective),
                "依据说明": _text(effective.get("依据说明")),
                "提交时间": _text(effective.get("提交时间")),
                "有效结论": valid,
                "冲突": conflict,
                "冲突说明": conflict_note,
                "写入类型": write_type,
                "前次移交件": prior.get("_handover_id") if prior else None,
                "前次移交单号": prior.get("_handover_no") if prior else None,
                "样本明细": samples,
                "接收状态": "待接收",
                "接收人": None,
                "接收时间": None,
            }
            items.append(item)

        if not items:
            # 重复提交且全部沿用：不新建空移交件，直接给出原移交件的查回位置
            accepted = [item for item in carried if item.get("接收状态") == "已接收"]
            waiting = [item for item in carried if item.get("接收状态") != "已接收"]
            message = "本次提交没有新增或更正项"
            if accepted:
                message += "；已接收结论沿用：" + "、".join(
                    f"{item['评估部位']}（{item['移交单号']}）" for item in accepted
                ) + "，可按原移交件查回"
            if waiting:
                message += "；仍在待接收：" + "、".join(
                    f"{item['评估部位']}（{item['移交单号']}）" for item in waiting
                ) + "，跟随原移交件办理"
            return None, message

        handover = {
            "id": _next_id(),
            "移交单号": _next_number(relic, round_no),
            "文物名称": relic,
            "鉴定轮次": round_no,
            "状态": "待接收",
            "移交人": operator or "病害评估组",
            "提交时间": _now(),
            "范围": [item["评估部位"] for item in items],
            "items": items,
            "沿用项": carried,
            "接收记录": [],
            "办结回执": None,
            "备注说明": _text(remark),
        }
        _all_handovers().append(handover)
        for item in items:
            _mark_superseded(relic, round_no, _text(item.get("评估部位")), handover)

        written = "、".join(
            f"{item['评估部位']}（{item['写入类型']}）" for item in items)
        message = f"并审移交件 {handover['移交单号']} 已提交，写入 {written}"
        if pending_parts:
            message += f"；待补部位：{'、'.join(pending_parts)}"
        if carried:
            message += f"；沿用 {len(carried)} 项，原移交件可查回"
        return handover, message

    # ---------- 接收 ----------

    def _writeback(self, handover: dict[str, Any], item: dict[str, Any]) -> None:
        eval_row = store.find(EVAL_MODULE, int(item.get("评估单", 0) or 0))
        if eval_row is None:
            return
        eval_row["移交状态"] = "已接收"
        eval_row["接收移交件"] = handover.get("id")
        eval_row["接收结论"] = f"{item.get('结论状态')}：{item.get('依据说明')}"
        eval_row["接收部位"] = item.get("评估部位")
        eval_row["接收时间"] = item.get("接收时间")
        # 同部位其他样本：保留原接收痕迹，但明确标注已被复测更正，避免混用
        for other in _eval_rows(
            _text(handover.get("文物名称")), _text(handover.get("鉴定轮次")),
            _text(item.get("评估部位")),
        ):
            other_id = int(other.get("id", 0) or 0)
            if other_id == int(item.get("评估单", 0) or 0):
                continue
            if other.get("接收移交件") and other.get("移交状态") == "已接收":
                other["移交状态"] = "已被复测更正"
                other["更正移交件"] = handover.get("id")
            elif not other.get("接收移交件"):
                other["移交状态"] = "原样本（未采用）"
                other["替代移交件"] = handover.get("id")

    def receive(
        self, handover_id: int, *, parts: list[str] | None = None,
        operator: str = "", remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        handover = self.get(handover_id)
        if handover is None:
            return None, f"并审移交件 {handover_id} 不存在"
        if _text(handover.get("状态")) == "已办结":
            return None, f"移交件 {handover.get('移交单号')} 已办结，不能再接收"
        if not handover.get("items"):
            return None, f"移交件 {handover.get('移交单号')} 没有可接收的新增或更正项"

        requested = {_text(part) for part in parts or [] if _text(part)}
        targets = [
            item for item in handover["items"]
            if not requested or _text(item.get("评估部位")) in requested
        ]
        unknown = requested - {_text(item.get("评估部位")) for item in handover["items"]}
        if unknown:
            return None, f"移交件范围不含以下部位：{'、'.join(sorted(unknown))}"
        if not targets:
            return None, "没有匹配的移交条目可接收"

        now = _now()
        accepted: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        for item in targets:
            if item.get("接收状态") == "已接收":
                continue
            if not item.get("有效结论"):
                reason = item.get("冲突说明") or (
                    f"结论状态为「{item.get('结论状态') or '未标注'}」，尚无有效结论"
                )
                pending.append({
                    "评估部位": item.get("评估部位"),
                    "评估单": item.get("评估单"),
                    "样本来源": item.get("样本来源"),
                    "原因": reason,
                })
                if _text(item.get("接收状态")).startswith("已由后续"):
                    continue
                item["接收状态"] = "未接收（待补记录）"
                item["未接收原因"] = reason
                continue
            item["接收状态"] = "已接收"
            item["接收人"] = operator or "方案组"
            item["接收时间"] = now
            self._writeback(handover, item)
            accepted.append(item)

        if accepted:
            handover["接收记录"].append({
                "接收人": operator or "方案组",
                "接收时间": now,
                "接收移交件": handover.get("id"),
                "接收部位": [item.get("评估部位") for item in accepted],
                "待补记录": pending,
                "逐条依据": [
                    {
                        "评估部位": item.get("评估部位"),
                        "评估单": item.get("评估单"),
                        "样本来源": item.get("样本来源"),
                        "结论状态": item.get("结论状态"),
                        "依据说明": item.get("依据说明"),
                    }
                    for item in accepted
                ],
                "备注说明": _text(remark),
            })

        all_items = handover.get("items", [])
        if all_items and all(item.get("接收状态") == "已接收" for item in all_items):
            handover["状态"] = "已接收"
        elif any(item.get("接收状态") == "已接收" for item in all_items):
            handover["状态"] = "部分接收"

        if not accepted:
            reasons = "；".join(
                f"{row['评估部位']}：{row['原因']}" for row in pending)
            return None, f"移交件 {handover.get('移交单号')} 暂无可接收部位，{reasons}"

        message = (
            f"移交件 {handover.get('移交单号')} 已接收部位："
            f"{'、'.join(str(item.get('评估部位')) for item in accepted)}"
        )
        if pending:
            message += (
                "；待补记录："
                + "、".join(f"{row['评估部位']}（{row['原因']}）" for row in pending)
            )
        return handover, message

    # ---------- 办结回执 ----------

    def close(
        self, handover_id: int, *, operator: str = "", remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        handover = self.get(handover_id)
        if handover is None:
            return None, f"并审移交件 {handover_id} 不存在"
        if handover.get("办结回执"):
            return None, f"移交件 {handover.get('移交单号')} 已出具办结回执"
        accepted = [
            item for item in handover.get("items", [])
            if item.get("接收状态") == "已接收"
        ]
        if not accepted:
            return None, f"移交件 {handover.get('移交单号')} 尚无已接收部位，不能办结"

        sources: dict[str, list[dict[str, Any]]] = {}
        lines: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []
        for item in accepted:
            effective_samples = [sample for sample in item.get("样本明细", []) if sample.get("采用")]
            if not effective_samples:
                effective_samples = [{
                    "评估单": item.get("评估单"),
                    "样本来源": item.get("样本来源"),
                    "结论状态": item.get("结论状态"),
                    "依据说明": item.get("依据说明"),
                    "采用": True,
                }]
            for sample in effective_samples:
                source = _text(sample.get("样本来源")) or "未标注样本"
                line = {
                    "评估部位": item.get("评估部位"),
                    "评估单": sample.get("评估单"),
                    "样本来源": source,
                    "结论状态": sample.get("结论状态"),
                    "依据说明": sample.get("依据说明"),
                    "接收移交件": handover.get("id"),
                    "是否混用": False,
                }
                sources.setdefault(source, []).append(line)
                lines.append(line)
            for sample in item.get("样本明细", []):
                if not sample.get("采用"):
                    excluded.append({
                        "评估部位": item.get("评估部位"),
                        "评估单": sample.get("评估单"),
                        "样本来源": sample.get("样本来源"),
                        "结论状态": sample.get("结论状态"),
                        "说明": "该样本未被采用，不并入本回执的已接收结论",
                    })

        pending = [
            {
                "评估部位": item.get("评估部位"),
                "评估单": item.get("评估单"),
                "样本来源": item.get("样本来源"),
                "原因": item.get("冲突说明")
                or f"结论状态为「{item.get('结论状态') or '未标注'}」",
            }
            for item in handover.get("items", [])
            if item.get("接收状态") != "已接收"
        ]

        receipt = {
            "办结编号": f"BZ-{handover.get('移交单号')}",
            "移交单号": handover.get("移交单号"),
            "文物名称": handover.get("文物名称"),
            "鉴定轮次": handover.get("鉴定轮次"),
            "办结人": operator or "方案组",
            "办结时间": _now(),
            "来源分组": {
                source: sources[source]
                for source in sorted(sources, key=lambda name: SOURCE_ORDER.get(name, 99))
            },
            "逐条明细": lines,
            "未采用样本": excluded,
            "待补记录": pending,
            "说明": "原始检查与复测补报按样本来源分列，不合并成一条结论",
            "备注说明": _text(remark),
        }
        handover["办结回执"] = receipt
        handover["状态"] = "已办结"
        for item in accepted:
            eval_row = store.find(EVAL_MODULE, int(item.get("评估单", 0) or 0))
            if eval_row is not None:
                eval_row["移交状态"] = "已办结"
                eval_row["办结移交件"] = handover.get("id")
        return handover, (
            f"移交件 {handover.get('移交单号')} 已办结，"
            f"来源分组：{'、'.join(receipt['来源分组'].keys())}"
            + (f"；仍有待补记录 {len(pending)} 项" if pending else "")
        )


handover_service = HandoverService()
