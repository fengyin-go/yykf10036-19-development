<template>
  <section class="page handover-page" data-module="eval_handover">
    <header class="page-head">
      <div>
        <h2>并审移交</h2>
        <p class="page-desc">
          病害评估按文物与鉴定轮次多选评估单，移交范围落到实际评估部位；方案组逐条接收、注明可准备或可批准的部位与待补记录。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="refresh-handover" type="button" @click="reloadAll">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="handover-error">{{ errorMessage }}</p>
    <p v-if="notice" class="notice-text" data-testid="handover-notice">{{ notice }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">待接收移交件</span>
        <strong class="stat-value">{{ countByStatus('待接收') + countByStatus('部分接收') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已办结移交件</span>
        <strong class="stat-value">{{ countByStatus('已办结') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">本轮待补部位</span>
        <strong class="stat-value">{{ pendingPartCount }}</strong>
      </article>
    </div>

    <section class="handover-grid">
      <!-- 左：按轮次多选提交 -->
      <article class="panel" data-testid="handover-submit-panel">
        <h3>按鉴定轮次提交并审移交</h3>
        <label class="create-field">
          <span>文物名称</span>
          <select v-model="relicFilter" data-testid="handover-relic" @change="reloadCandidates">
            <option value="">全部文物</option>
            <option v-for="name in relicOptions" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>

        <div v-for="group in visibleGroups" :key="`${group.文物名称}-${group.鉴定轮次}`" class="candidate-group" data-testid="candidate-group">
          <header class="candidate-head">
            <strong>{{ group.文物名称 }}</strong>
            <span class="muted">鉴定轮次 {{ group.鉴定轮次 }} · {{ group.评估单数 }} 条评估单</span>
          </header>
          <label v-for="part in group.部位" :key="part.评估部位" class="candidate-row" :data-testid="`candidate-${part.评估部位}`">
            <input
              v-model="selectedEvalIds"
              type="checkbox"
              :value="part.最新评估单"
              :data-testid="`select-${part.最新评估单}`"
            />
            <span class="candidate-part">{{ part.评估部位 }}</span>
            <span class="tag" :class="part.有效结论 ? 'tag-ok' : 'tag-warn'">
              {{ part.有效结论 ? '有效结论' : '待补记录' }}
            </span>
            <span class="muted">
              评估单 {{ part.最新评估单 }} · {{ part.结论状态 }} · {{ part.样本来源 }}
            </span>
            <span v-if="part.评估单.length > 1" class="muted sample-note">
              同部位另有 {{ part.评估单.length - 1 }} 份样本（原始/复测分列）
            </span>
          </label>
          <p class="muted">
            可移交：{{ group.可移交部位.join('、') || '—' }}；待补：{{ group.待补部位.join('、') || '—' }}
          </p>
        </div>
        <p v-if="!visibleGroups.length" class="empty-state">暂无带鉴定轮次和评估部位的评估单</p>

        <label class="create-field">
          <span>移交人</span>
          <input v-model="submitOperator" data-testid="handover-operator" placeholder="如：病害评估组" />
        </label>
        <label class="create-field">
          <span>备注</span>
          <input v-model="submitRemark" data-testid="handover-remark" placeholder="可注明补报期间的提交批次" />
        </label>
        <div class="page-actions">
          <button
            class="btn primary"
            data-testid="submit-handover"
            type="button"
            :disabled="!selectedGroup || !selectedEvalIds.length || submitting"
            @click="submitSelected"
          >
            {{ submitting ? '提交中…' : '提交并审移交件' }}
          </button>
        </div>
      </article>

      <!-- 右：移交件办理 -->
      <article class="panel" data-testid="handover-list-panel">
        <h3>移交件办理</h3>
        <div v-for="handover in handovers" :key="handover.id" class="handover-card" :data-testid="`handover-${handover.id}`">
          <header class="candidate-head">
            <strong>{{ handover.移交单号 }}</strong>
            <span class="tag" :class="statusClass(handover.状态)">{{ handover.状态 }}</span>
          </header>
          <p class="muted">
            {{ handover.文物名称 }} · 鉴定轮次 {{ handover.鉴定轮次 }} ·
            范围：{{ handover.范围.join('、') }} · 移交人 {{ handover.移交人 }} · {{ handover.提交时间 }}
          </p>

          <table class="mini-table">
            <thead>
              <tr>
                <th>部位</th><th>评估单</th><th>样本来源</th><th>结论</th><th>依据</th><th>写入</th><th>接收状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in handover.items" :key="`${handover.id}-${item.序号}`">
                <td>{{ item.评估部位 }}</td>
                <td>{{ item.评估单 }}</td>
                <td>{{ item.样本来源 }}</td>
                <td>
                  <span class="tag" :class="item.有效结论 ? 'tag-ok' : 'tag-warn'">{{ item.结论状态 }}</span>
                </td>
                <td class="basis-cell">
                  {{ item.依据说明 || '—' }}
                  <span v-if="item.冲突" class="conflict-text">冲突：{{ item.冲突说明 }}</span>
                </td>
                <td>{{ item.写入类型 }}</td>
                <td>{{ item.接收状态 }}<span v-if="item.未接收原因" class="conflict-text">{{ item.未接收原因 }}</span></td>
              </tr>
            </tbody>
          </table>

          <p v-if="handover.沿用项.length" class="muted">
            沿用（不重复写入）：
            <span v-for="carry in handover.沿用项" :key="carry.评估部位">
              {{ carry.评估部位 }} ← {{ carry.移交单号 }}；
            </span>
          </p>

          <div class="handover-actions">
            <button
              class="btn primary"
              type="button"
              :data-testid="`receive-${handover.id}`"
              :disabled="busyId === handover.id || handover.状态 === '已办结'"
              @click="receiveAll(handover)"
            >
              接收可办理部位
            </button>
            <button
              v-for="part in receivableParts(handover)"
              :key="part"
              class="link"
              type="button"
              :data-testid="`receive-${handover.id}-${part}`"
              :disabled="busyId === handover.id"
              @click="receivePart(handover, part)"
            >
              仅接收{{ part }}
            </button>
            <button
              class="btn"
              type="button"
              :data-testid="`close-${handover.id}`"
              :disabled="busyId === handover.id || handover.状态 === '已办结'"
              @click="closeOne(handover)"
            >
              出具办结回执
            </button>
          </div>

          <div v-if="handover.接收记录.length" class="receipt-block">
            <h4>接收记录</h4>
            <div v-for="(record, index) in handover.接收记录" :key="index" class="receipt-row">
              <p>
                {{ record.接收人 }} 于 {{ record.接收时间 }} 接收
                {{ record.接收部位.join('、') }}
              </p>
              <ul>
                <li v-for="basis in record.逐条依据" :key="`${basis.评估部位}-${basis.评估单}`">
                  {{ basis.评估部位 }} · 评估单 {{ basis.评估单 }} · {{ basis.样本来源 }} ·
                  {{ basis.结论状态 }}：{{ basis.依据说明 }}
                </li>
              </ul>
              <p v-if="record.待补记录.length" class="conflict-text">
                待补记录：
                <span v-for="pending in record.待补记录" :key="pending.评估部位">
                  {{ pending.评估部位 }}（{{ pending.原因 }}）
                </span>
              </p>
            </div>
          </div>

          <div v-if="handover.办结回执" class="receipt-block" :data-testid="`receipt-${handover.id}`">
            <h4>办结回执 {{ handover.办结回执.办结编号 }}</h4>
            <div v-for="(items, source) in handover.办结回执.来源分组" :key="source" class="source-group">
              <strong>{{ source }}</strong>
              <ul>
                <li v-for="line in items" :key="`${source}-${line.评估部位}-${line.评估单}`">
                  {{ line.评估部位 }} · 评估单 {{ line.评估单 }} · {{ line.结论状态 }}：{{ line.依据说明 }}
                </li>
              </ul>
            </div>
            <p v-if="handover.办结回执.未采用样本.length" class="muted">
              未采用样本（不并入已接收结论）：
              <span v-for="excluded in handover.办结回执.未采用样本" :key="`${excluded.评估部位}-${excluded.评估单}`">
                {{ excluded.评估部位 }} 评估单 {{ excluded.评估单 }}（{{ excluded.样本来源 }}）；
              </span>
            </p>
            <p v-if="handover.办结回执.待补记录.length" class="conflict-text">
              仍待补：
              <span v-for="pending in handover.办结回执.待补记录" :key="pending.评估部位">
                {{ pending.评估部位 }}（{{ pending.原因 }}）
              </span>
            </p>
          </div>
        </div>
        <p v-if="!handovers.length" class="empty-state">暂无并审移交件，可先在左侧按轮次多选提交</p>
      </article>
    </section>

    <section class="panel" data-testid="handover-lookup-panel">
      <h3>按评估单查回移交依据</h3>
      <form class="filter-bar" @submit.prevent="lookupEval">
        <label class="filter-item">
          <span>评估单编号</span>
          <input v-model="lookupEvalId" data-testid="lookup-eval-id" placeholder="如 6" />
        </label>
        <button class="btn" data-testid="lookup-eval" type="submit">查回</button>
      </form>
      <div v-if="lookupResult">
        <p v-if="!lookupResult.handovers.length" class="muted">该评估单尚未出现在任何移交件中</p>
        <div v-for="hit in lookupResult.handovers" :key="hit.移交件.id" class="lookup-hit">
          <strong>{{ hit.移交件.移交单号 }}</strong>
          <span class="tag" :class="statusClass(hit.移交件.状态)">{{ hit.移交件.状态 }}</span>
          <ul>
            <li v-for="(entry, index) in hit.命中条目" :key="index">
              {{ entry.命中方式 }} · {{ entry.评估部位 }} ·
              {{ entry.接收状态 ?? (entry.采用 ? '已采用' : '未采用') }} · {{ entry.说明 }}
            </li>
          </ul>
        </div>
      </div>
    </section>

    <section class="panel" data-testid="plan-readiness-panel">
      <h3>修复方案可办理部位</h3>
      <form class="filter-bar" @submit.prevent="loadReadiness">
        <label class="filter-item">
          <span>方案 ID</span>
          <input v-model="planId" data-testid="plan-id" placeholder="如 4" />
        </label>
        <button class="btn" data-testid="load-readiness" type="submit">查看方案范围</button>
      </form>
      <div v-if="readiness">
        <p class="muted">{{ readiness.relic }} · 鉴定轮次 {{ readiness.round || '未标注' }}</p>
        <p>
          <strong>可批准：</strong>
          <span v-if="!readiness.approved_ready.length" class="conflict-text">无</span>
          <span v-for="item in readiness.approved_ready" :key="item.评估部位" class="tag tag-ok">
            {{ item.评估部位 }}（{{ item.移交单号 }}）
          </span>
        </p>
        <p>
          <strong>可准备、待补记录：</strong>
          <span v-if="!readiness.prepare_ready.length" class="muted">无</span>
          <span v-for="item in readiness.prepare_ready" :key="item.评估部位" class="tag tag-warn">
            {{ item.评估部位 }}：{{ item.原因 }}
          </span>
        </p>
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  closeHandover,
  loadHandoverCandidates,
  loadHandovers,
  loadPlanReadiness,
  lookupHandoverByEval,
  receiveHandover,
  submitHandover,
} from '@/api/backend-service'
import type { Handover, HandoverCandidate, PlanReadiness } from '@/api/backend-service'

const errorMessage = ref('')
const notice = ref('')
const groups = ref<HandoverCandidate[]>([])
const handovers = ref<Handover[]>([])
const relicFilter = ref('')
const selectedEvalIds = ref<number[]>([])
const submitOperator = ref('病害评估组')
const submitRemark = ref('')
const submitting = ref(false)
const busyId = ref<number | null>(null)
const lookupEvalId = ref('')
const lookupResult = ref<{ handovers: { 移交件: Handover; 命中条目: Record<string, unknown>[] }[] } | null>(null)
const planId = ref('4')
const readiness = ref<PlanReadiness | null>(null)

const relicOptions = computed(() => [...new Set(groups.value.map((group) => group.文物名称))])
const visibleGroups = computed(() =>
  groups.value.filter((group) => !relicFilter.value || group.文物名称 === relicFilter.value),
)
const selectedGroup = computed(() => {
  if (!selectedEvalIds.value.length) return null
  return (
    visibleGroups.value.find((group) =>
      group.部位.some((part) => selectedEvalIds.value.includes(part.最新评估单)),
    ) ?? null
  )
})
const pendingPartCount = computed(() =>
  handovers.value.reduce(
    (sum, handover) =>
      sum +
      handover.items.filter((item) => !item.有效结论 && !String(item.接收状态).startsWith('已由后续')).length,
    0,
  ),
)

function countByStatus(status: string) {
  return handovers.value.filter((handover) => handover.状态 === status).length
}

function statusClass(status: string) {
  if (status === '已办结' || status === '已接收') return 'tag-ok'
  if (status === '部分接收' || status === '待接收') return 'tag-warn'
  return ''
}

function receivableParts(handover: Handover) {
  return handover.items
    .filter((item) => item.有效结论 && item.接收状态 !== '已接收')
    .map((item) => item.评估部位)
}

async function reloadCandidates() {
  try {
    const payload = await loadHandoverCandidates(relicFilter.value)
    groups.value = payload.groups
    selectedEvalIds.value = selectedEvalIds.value.filter((id) =>
      payload.groups.some((group) => group.部位.some((part) => part.最新评估单 === id)),
    )
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '候选评估单读取失败'
  }
}

async function reloadHandovers() {
  try {
    const payload = await loadHandovers()
    handovers.value = payload.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '移交件读取失败'
  }
}

async function reloadAll() {
  errorMessage.value = ''
  notice.value = ''
  await Promise.all([reloadCandidates(), reloadHandovers()])
}

async function submitSelected() {
  const group = selectedGroup.value
  if (!group) return
  errorMessage.value = ''
  notice.value = ''
  submitting.value = true
  try {
    const result = await submitHandover({
      relic: group.文物名称,
      round: group.鉴定轮次,
      eval_ids: selectedEvalIds.value,
      operator: submitOperator.value,
      remark: submitRemark.value,
    })
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    selectedEvalIds.value = []
    submitRemark.value = ''
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提交失败'
  } finally {
    submitting.value = false
  }
}

async function receiveAll(handover: Handover) {
  await receive(handover, [])
}

async function receivePart(handover: Handover, part: string) {
  await receive(handover, [part])
}

async function receive(handover: Handover, parts: string[]) {
  errorMessage.value = ''
  notice.value = ''
  busyId.value = handover.id
  try {
    const result = await receiveHandover(handover.id, { parts, operator: '方案组' })
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    await reloadAll()
    if (readiness.value && planId.value) await loadReadiness()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '接收失败'
  } finally {
    busyId.value = null
  }
}

async function closeOne(handover: Handover) {
  errorMessage.value = ''
  notice.value = ''
  busyId.value = handover.id
  try {
    const result = await closeHandover(handover.id, { operator: '方案组' })
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办结失败'
  } finally {
    busyId.value = null
  }
}

async function lookupEval() {
  errorMessage.value = ''
  const id = Number(lookupEvalId.value)
  if (!id) {
    errorMessage.value = '请输入有效的评估单编号'
    return
  }
  try {
    lookupResult.value = await lookupHandoverByEval(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '查回失败'
  }
}

async function loadReadiness() {
  errorMessage.value = ''
  const id = Number(planId.value)
  if (!id) {
    errorMessage.value = '请输入有效的方案 ID'
    return
  }
  try {
    readiness.value = await loadPlanReadiness(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '方案范围读取失败'
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.handover-grid { display: grid; grid-template-columns: minmax(320px, 1fr) minmax(420px, 1.4fr); gap: 16px; align-items: start; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 16px; }
.panel h3 { margin: 0 0 10px; font-size: 15px; }
.panel h4 { margin: 10px 0 6px; font-size: 13px; }
.candidate-group { border: 1px solid var(--border); border-radius: 8px; padding: 10px; margin-bottom: 10px; }
.candidate-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.candidate-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 4px 0; border-bottom: 1px dashed #eef1f5; font-size: 13px; }
.candidate-part { font-weight: 600; min-width: 42px; }
.sample-note { font-size: 12px; }
.muted { color: var(--muted); font-size: 12px; }
.tag { display: inline-block; border-radius: 999px; padding: 1px 8px; font-size: 12px; background: #eef1f5; color: #334155; }
.tag-ok { background: #e7f7ee; color: #1b7f47; }
.tag-warn { background: #fdf1e0; color: #a15c05; }
.mini-table { width: 100%; border-collapse: collapse; margin: 8px 0; }
.mini-table th, .mini-table td { border: 1px solid var(--border); padding: 5px 7px; font-size: 12px; text-align: left; vertical-align: top; }
.basis-cell { max-width: 260px; }
.conflict-text { display: block; color: #b42318; font-size: 12px; margin-top: 2px; }
.handover-card { border-bottom: 1px solid #eef1f5; padding-bottom: 12px; margin-bottom: 12px; }
.handover-card:last-child { border-bottom: none; margin-bottom: 0; }
.handover-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 6px 0; }
.receipt-block { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; margin-top: 8px; }
.receipt-row p { margin: 4px 0; font-size: 12px; }
.receipt-block ul { margin: 4px 0; padding-left: 18px; font-size: 12px; }
.source-group { border-left: 3px solid var(--brand); padding-left: 8px; margin-bottom: 8px; font-size: 12px; }
.lookup-hit { border-bottom: 1px dashed #e3e8ef; padding: 6px 0; font-size: 13px; }
.lookup-hit ul { margin: 4px 0; padding-left: 18px; font-size: 12px; }
.notice-text { color: #1b7f47; font-size: 13px; }
select, input { padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
select { width: 100%; }
@media (max-width: 1080px) {
  .handover-grid { grid-template-columns: 1fr; }
}
</style>
