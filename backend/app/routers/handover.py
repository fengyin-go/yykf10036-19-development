"""并审移交接口：评估单按鉴定轮次多选提交、方案组逐条接收、回写与办结回执。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.handover import handover_service, EVAL_MODULE
from app.services import service_for
from app.store import store

router = APIRouter(prefix="/api/handover", tags=["并审移交"])


class HandoverSubmitPayload(BaseModel):
    relic: str
    round: str
    eval_ids: list[int] = Field(default_factory=list)
    operator: str | None = None
    remark: str | None = None


class HandoverReceivePayload(BaseModel):
    parts: list[str] = Field(default_factory=list)
    operator: str | None = None
    remark: str | None = None


class HandoverClosePayload(BaseModel):
    operator: str | None = None
    remark: str | None = None


@router.get("/candidates")
def list_candidates(relic: str | None = None) -> dict[str, Any]:
    return {"groups": handover_service.candidates(relic=relic)}


@router.get("/by-eval/{eval_id}")
def by_eval(eval_id: int) -> dict[str, Any]:
    if store.find(EVAL_MODULE, eval_id) is None:
        raise HTTPException(status_code=404, detail=f"评估单 {eval_id} 不存在或已归档")
    return {"eval_id": eval_id, "handovers": handover_service.by_eval(eval_id)}


@router.get("/plan-readiness/{plan_id}")
def plan_readiness(plan_id: int) -> dict[str, Any]:
    plan_service = service_for("restoration_plan")
    if plan_service is None or not hasattr(plan_service, "handover_readiness"):
        raise HTTPException(status_code=404, detail="修复方案服务不存在")
    return plan_service.handover_readiness(plan_id)


@router.get("")
def list_handovers(
    relic: str | None = None, round: str | None = None, status: str | None = None,
) -> dict[str, Any]:
    items = handover_service.list_handovers(
        relic=relic, round_no=round, status=status)
    return {"items": items, "total": len(items)}


@router.post("")
def submit_handover(payload: HandoverSubmitPayload) -> dict[str, Any]:
    handover, message = handover_service.submit(
        relic=payload.relic,
        round_no=payload.round,
        eval_ids=payload.eval_ids,
        operator=payload.operator or "",
        remark=payload.remark,
    )
    return {"ok": handover is not None, "message": message, "entry": handover}


@router.get("/{handover_id}")
def get_handover(handover_id: int) -> dict[str, Any]:
    handover = handover_service.get(handover_id)
    if handover is None:
        raise HTTPException(status_code=404, detail=f"并审移交件 {handover_id} 不存在")
    return handover


@router.post("/{handover_id}/receive")
def receive_handover(handover_id: int, payload: HandoverReceivePayload) -> dict[str, Any]:
    handover, message = handover_service.receive(
        handover_id,
        parts=payload.parts,
        operator=payload.operator or "",
        remark=payload.remark,
    )
    return {"ok": handover is not None, "message": message, "entry": handover}


@router.post("/{handover_id}/close")
def close_handover(handover_id: int, payload: HandoverClosePayload) -> dict[str, Any]:
    handover, message = handover_service.close(
        handover_id,
        operator=payload.operator or "",
        remark=payload.remark,
    )
    return {"ok": handover is not None, "message": message, "entry": handover}
