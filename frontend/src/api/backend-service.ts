import { fetchJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---------- 并审移交 ----------

export type HandoverItem = {
  序号: number
  评估部位: string
  评估单: number
  病害类型: string
  受损程度: string
  检测方法: string
  结论状态: string
  样本来源: string
  依据说明: string
  提交时间: string
  有效结论: boolean
  冲突: boolean
  冲突说明: string
  写入类型: string
  前次移交件: number | null
  前次移交单号: string | null
  样本明细: {
    评估单: number
    评估部位: string
    结论状态: string
    样本来源: string
    依据说明: string
    提交时间: string
    有效结论: boolean
    采用: boolean
  }[]
  接收状态: string
  接收人: string | null
  接收时间: string | null
  未接收原因?: string
}

export type Handover = {
  id: number
  移交单号: string
  文物名称: string
  鉴定轮次: string
  状态: string
  移交人: string
  提交时间: string
  范围: string[]
  items: HandoverItem[]
  沿用项: {
    评估部位: string
    评估单: number
    提交时间: string
    所属移交件: number
    移交单号: string
    有效结论: boolean
    接收状态: string
    说明: string
  }[]
  接收记录: {
    接收人: string
    接收时间: string
    接收部位: string[]
    待补记录: { 评估部位: string; 评估单: number; 样本来源: string; 原因: string }[]
    逐条依据: {
      评估部位: string
      评估单: number
      样本来源: string
      结论状态: string
      依据说明: string
    }[]
    备注说明: string
  }[]
  办结回执: {
    办结编号: string
    移交单号: string
    文物名称: string
    鉴定轮次: string
    办结人: string
    办结时间: string
    来源分组: Record<string, {
      评估部位: string
      评估单: number
      样本来源: string
      结论状态: string
      依据说明: string
      接收移交件: number
      是否混用: boolean
    }[]>
    逐条明细: Record<string, unknown>[]
    未采用样本: {
      评估部位: string
      评估单: number
      样本来源: string
      结论状态: string
      说明: string
    }[]
    待补记录: { 评估部位: string; 评估单: number; 样本来源: string; 原因: string }[]
    说明: string
    备注说明: string
  } | null
}

export type HandoverCandidate = {
  文物名称: string
  鉴定轮次: string
  评估单数: number
  部位: {
    评估部位: string
    最新评估单: number
    结论状态: string
    样本来源: string
    有效结论: boolean
    评估单: {
      id: number
      status: string
      结论状态: string
      样本来源: string
      依据说明: string
      提交时间: string
      受损程度: string
    }[]
  }[]
  可移交部位: string[]
  待补部位: string[]
}

export type HandoverResult = { ok: boolean; message: string; entry: Handover | null }

export async function loadHandoverCandidates(relic = ''): Promise<{ groups: HandoverCandidate[] }> {
  const query = relic ? `?relic=${encodeURIComponent(relic)}` : ''
  return await fetchJson(`/api/handover/candidates${query}`)
}

export async function loadHandovers(filters: {
  relic?: string
  round?: string
  status?: string
} = {}): Promise<{ items: Handover[]; total: number }> {
  const query = new URLSearchParams(
    Object.fromEntries(Object.entries(filters).filter(([, value]) => value)),
  ).toString()
  return await fetchJson(`/api/handover${query ? `?${query}` : ''}`)
}

export async function submitHandover(payload: {
  relic: string
  round: string
  eval_ids: number[]
  operator?: string
  remark?: string
}): Promise<HandoverResult> {
  const response = await request('/api/handover', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function receiveHandover(
  id: number,
  payload: { parts?: string[]; operator?: string; remark?: string },
): Promise<HandoverResult> {
  const response = await request(`/api/handover/${id}/receive`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function closeHandover(
  id: number,
  payload: { operator?: string; remark?: string } = {},
): Promise<HandoverResult> {
  const response = await request(`/api/handover/${id}/close`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function lookupHandoverByEval(evalId: number): Promise<{
  eval_id: number
  handovers: { 移交件: Handover; 命中条目: Record<string, unknown>[] }[]
}> {
  return await fetchJson(`/api/handover/by-eval/${evalId}`)
}

export type PlanReadiness = {
  status: string
  relic: string
  round: string
  approved_ready: {
    评估部位: string
    评估单: number
    样本来源: string
    结论状态: string
    受损程度: string
    依据说明: string
    接收移交件: number
    移交单号: string
    移交状态: string
  }[]
  prepare_ready: {
    评估部位: string
    评估单: number
    样本来源: string
    结论状态: string
    原因: string
    移交单号: string
  }[]
  handovers: { id: number; 移交单号: string; 状态: string; 范围: string[]; 待接收: string[] }[]
}

export async function loadPlanReadiness(planId: number): Promise<PlanReadiness> {
  return await fetchJson(`/api/handover/plan-readiness/${planId}`)
}
