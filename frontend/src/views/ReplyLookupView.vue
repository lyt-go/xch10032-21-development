<template>
  <section class="page" data-module="reply-lookup">
    <header class="page-head">
      <div>
        <h2>办件答复回执查询</h2>
        <p class="page-desc">
          凭办件答复号查询历史所用整编档案：原件与勘误补发材料分开列示，
          同站同年的独立办件互不串号，补发回执未返回时另一窗口仍可凭原号继续办理。
        </p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="doLookup">
      <label class="filter-item">
        <span>办件答复号（原答复号/送达号）</span>
        <input
          v-model="replyNo"
          data-testid="reply-no-input"
          placeholder="例如 BJ-2026-STAT003-A01"
          style="min-width: 280px"
        />
      </label>
      <button class="btn primary" data-testid="reply-lookup-btn" type="submit" :disabled="loading">
        {{ loading ? '查询中…' : '查询卷宗' }}
      </button>
      <button class="btn ghost" type="button" @click="resetLookup">重置</button>
    </form>

    <p v-if="errorMessage" class="error-text" data-testid="reply-error">{{ errorMessage }}</p>

    <template v-if="result && result.found && result.case && result.original">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">办件编号</span>
          <strong class="stat-value" style="font-size: 15px">{{ result.case.办件编号 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">服务对象 / 测站 / 年度</span>
          <strong class="stat-value" style="font-size: 14px">
            {{ result.case.服务对象 }} · {{ result.case.关联测站编号 }} · {{ result.case.年度 }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">办件状态</span>
          <strong class="stat-value" style="font-size: 15px">{{ result.case.status }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">下一次可领取凭据</span>
          <strong class="stat-value" style="font-size: 13px">
            {{ result.next_pickup?.下一次凭据 ?? '—' }}
          </strong>
        </article>
      </div>

      <h3 class="section-title">一、原发送依据（凭原号固定可取）</h3>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>原答复号</th><th>表号</th><th>版本</th><th>材料类别</th><th>发送时间</th><th>送达回执</th></tr>
        </thead>
        <tbody>
          <tr data-testid="original-row">
            <td>{{ result.original.原答复号 }}</td>
            <td>{{ result.original.表号 }}</td>
            <td>{{ result.original.版本 }}</td>
            <td>{{ result.original.材料类别 }}</td>
            <td>{{ result.original.发送时间 }}</td>
            <td>{{ result.original.送达回执 ? '已确认' : '未返回' }}</td>
          </tr>
        </tbody>
      </table></div>

      <h3 class="section-title">二、发送事实链（原件与勘误补发分开，同版只记一份）</h3>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>答复号</th><th>材料类别</th><th>发送类型</th><th>表号</th><th>版本</th><th>发送时间</th><th>送达回执</th><th>处置状态</th></tr>
        </thead>
        <tbody>
          <tr v-for="fact in result.dispatches" :key="fact.答复号" :data-testid="`fact-${fact.答复号}`">
            <td>{{ fact.答复号 }}</td>
            <td>{{ fact.材料类别 }}</td>
            <td>{{ fact.发送类型 }}</td>
            <td>{{ fact.表号 }}</td>
            <td>{{ fact.版本 }}</td>
            <td>{{ fact.发送时间 }}</td>
            <td>{{ fact.送达回执 ? '已确认' : '未返回' }}</td>
            <td>{{ fact.处置状态 ?? '—' }}</td>
          </tr>
        </tbody>
      </table></div>

      <h3 class="section-title">三、窗口办理（补发回执未返回也可凭原号继续）</h3>
      <div class="action-panel">
        <form class="inline-form" @submit.prevent="doPickup">
          <label>
            <span>领取窗口</span>
            <input v-model="pickupWindow" data-testid="pickup-window" placeholder="例如 二号窗口" />
          </label>
          <button class="btn primary" data-testid="pickup-btn" type="submit">凭原答复号领取</button>
        </form>
        <form class="inline-form" @submit.prevent="doReissue">
          <label>
            <span>补发表号</span>
            <input v-model="reissueForm" data-testid="reissue-form" placeholder="SZ-2026-07" />
          </label>
          <label>
            <span>补发版本</span>
            <input v-model="reissueVersion" data-testid="reissue-version" placeholder="V2.0" />
          </label>
          <button class="btn" data-testid="reissue-btn" type="submit">单位更正补发</button>
        </form>
        <button class="btn ghost" data-testid="receipt-btn" type="button" @click="doReceiptAll">
          补登在途送达回执
        </button>
      </div>

      <h3 class="section-title">四、整编档案引用（原发送依据 / 勘误材料分列）</h3>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>整编档案ID</th><th>原答复号</th><th>引用类别</th><th>登记时间</th><th>备注</th></tr>
        </thead>
        <tbody>
          <tr v-for="ref in result.archive_refs" :key="`${ref.整编档案ID}-${ref.引用类别}`" data-testid="archive-ref-row">
            <td>{{ ref.整编档案ID }}</td>
            <td>{{ ref.原答复号 }}</td>
            <td>{{ ref.引用说明 }}</td>
            <td>{{ ref.登记时间 }}</td>
            <td>{{ ref.备注 || '—' }}</td>
          </tr>
          <tr v-if="!result.archive_refs.length">
            <td colspan="5" class="empty-state">该办件暂未登记整编档案引用</td>
          </tr>
        </tbody>
      </table></div>
    </template>

    <p v-else-if="result && !result.found" class="empty-state" data-testid="reply-not-found">
      {{ result.message }}
    </p>

    <footer class="page-foot">
      <span v-if="result?.next_pickup">
        已领取 {{ result.next_pickup.已领取次数 }} 次 · 待确认补发 {{ result.next_pickup.待确认补发数 }} 份
      </span>
      <span v-if="actionMessage" :class="actionOk ? 'ok-text' : 'error-text'">{{ actionMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import {
  confirmReceipt,
  issueReissue,
  lookupByReplyNo,
  pickupByReplyNo,
  type ReplyLookup,
} from '@/api/reply-service'

const replyNo = ref('BJ-2026-STAT003-A01')
const loading = ref(false)
const result = ref<ReplyLookup | null>(null)
const errorMessage = ref('')
const actionMessage = ref('')
const actionOk = ref(true)
const pickupWindow = ref('')
const reissueForm = ref('')
const reissueVersion = ref('')

async function doLookup() {
  if (!replyNo.value.trim()) {
    errorMessage.value = '请输入办件答复号'
    return
  }
  loading.value = true
  errorMessage.value = ''
  try {
    result.value = await lookupByReplyNo(replyNo.value.trim())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '查询失败'
  } finally {
    loading.value = false
  }
}

function resetLookup() {
  replyNo.value = ''
  result.value = null
  errorMessage.value = ''
  actionMessage.value = ''
}

function flash(ok: boolean, message: string) {
  actionOk.value = ok
  actionMessage.value = message
}

async function doPickup() {
  try {
    const res = await pickupByReplyNo({
      reply_no: replyNo.value.trim(),
      window: pickupWindow.value.trim() || undefined,
    })
    flash(res.ok, res.message)
    if (res.ok) await doLookup()
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '领取失败')
  }
}

async function doReissue() {
  if (!result.value?.case) return
  try {
    const res = await issueReissue({
      case_id: result.value.case.id,
      reply_no: replyNo.value.trim(),
      form_no: reissueForm.value.trim(),
      version: reissueVersion.value.trim(),
    })
    flash(res.ok, res.message)
    if (res.ok) {
      reissueForm.value = ''
      reissueVersion.value = ''
      await doLookup()
    }
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '补发失败')
  }
}

async function doReceiptAll() {
  if (!result.value?.case) return
  const pending = result.value.dispatches.filter((fact) => !fact.送达回执)
  if (!pending.length) {
    flash(true, '没有待确认的在途回执')
    return
  }
  const messages: string[] = []
  for (const fact of pending) {
    const res = await confirmReceipt({
      case_id: result.value.case.id,
      reply_no: fact.答复号,
    })
    messages.push(res.message)
  }
  flash(true, messages.join('；'))
  await doLookup()
}

doLookup()
</script>

<style scoped>
.section-title {
  font-size: 14px;
  margin: 18px 0 8px;
  color: #1f2937;
}
.action-panel {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: flex-end;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 14px;
}
.inline-form {
  display: flex;
  gap: 10px;
  align-items: flex-end;
}
.inline-form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--muted);
}
.inline-form input {
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 13px;
}
.ok-text {
  color: #067647;
}
</style>
