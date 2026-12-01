<template>
  <section class="page supplement" data-testid="supplement-view">
    <header class="page-head">
      <div>
        <h2>岸线补测 · 现场视图</h2>
        <p class="page-desc">
          涨水前旧岸线点不可达时，在位置图上核对旧观测位置与上游、下游两个已批准的替代观测点，
          按岸线复测单逐点办理现场补测。
        </p>
      </div>
      <div class="page-actions">
        <span v-if="!onlineStatus" class="offline-badge" data-testid="offline-indicator">离线模式</span>
        <button v-if="!onlineStatus && offlineQueueCount" class="btn" data-testid="sync-now" type="button" @click="triggerSync">
          同步离线数据({{ offlineQueueCount }})
        </button>
        <button class="btn" data-testid="open-create-card" type="button" @click="showCreate = true">
          新建补测卡
        </button>
        <button class="btn" data-testid="open-alternatives" type="button" :disabled="!detail" @click="showAlternatives = true">
          批准两个替代点
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="supplement-error">{{ errorMessage }}</p>
    <p v-if="message" class="notice-text" data-testid="supplement-message">{{ message }}</p>

    <form v-if="showCreate" class="analysis-form" data-testid="create-card-form" @submit.prevent="submitCreate">
      <label v-for="field in createFields" :key="field">
        <span>{{ field }}</span>
        <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="field !== '旧点不可达原因' && field !== '定位精度'" />
      </label>
      <button class="btn primary" data-testid="submit-create-card" type="submit" :disabled="creating">
        {{ creating ? '提交中…' : '建立补测卡' }}
      </button>
      <button class="btn ghost" type="button" @click="showCreate = false">取消</button>
    </form>

    <form
      v-if="showAlternatives"
      class="analysis-form"
      data-testid="alternatives-form"
      @submit.prevent="submitAlternatives"
    >
      <label>
        <span>上游 · 距旧点</span>
        <input v-model="alternativeUp.距旧点距离" data-testid="alt-up-distance" placeholder="40m" required />
      </label>
      <label>
        <span>上游 · 观测点位</span>
        <input v-model="alternativeUp.观测点位" data-testid="alt-up-point" required />
      </label>
      <label>
        <span>下游 · 距旧点</span>
        <input v-model="alternativeDown.距旧点距离" data-testid="alt-down-distance" placeholder="50m" required />
      </label>
      <label>
        <span>下游 · 观测点位</span>
        <input v-model="alternativeDown.观测点位" data-testid="alt-down-point" required />
      </label>
      <button class="btn primary" data-testid="submit-alternatives" type="submit">提交批准</button>
      <button class="btn ghost" type="button" @click="showAlternatives = false">取消</button>
    </form>

    <div class="supplement-toolbar">
      <label class="filter-item">
        <span>补测卡</span>
        <select v-model.number="selectedId" data-testid="card-select" @change="loadSelected">
          <option v-for="card in cards" :key="card.id" :value="card.id">
            {{ card.补测卡号 }} · {{ card.所属河段 }} · {{ card.status }}
          </option>
        </select>
      </label>
      <span v-if="detail" class="legend-item" data-testid="reach-count">
        本段完成量 {{ detail.本段完成量.完成段数 }} 段（按补测卡去重，两点不算两段）
      </span>
    </div>

    <p v-if="!cards.length" class="empty-state" data-testid="no-cards">
      还没有岸线补测卡，先新建一张，或从岸线变化记录中选择旧点。
    </p>

    <div v-if="detail" class="supplement-grid">
      <article class="supplement-panel">
        <h3>旧观测（已冻结）</h3>
        <dl class="snapshot">
          <dt>观测点位</dt>
          <dd data-testid="snapshot-point">{{ detail.原位置快照.观测点位 }}</dd>
          <dt>拍摄日期</dt>
          <dd data-testid="snapshot-date">{{ detail.原位置快照.拍摄日期 }}</dd>
          <dt>旧点状态</dt>
          <dd>{{ detail.card.旧点状态 }}（{{ detail.card.旧点不可达原因 || '原因未填写' }}）</dd>
          <dt>原岸线记录编号</dt>
          <dd>{{ detail.原位置快照.原岸线记录编号 }}</dd>
        </dl>
        <p class="hint">{{ detail.原位置快照.冻结说明 }}</p>
        <p v-if="detail.原记录已改名或移动" class="notice-text" data-testid="record-moved">
          原岸线记录已改名或移动，补测视图仍按冻结点位与拍摄日期回看。
        </p>
        <p class="hint">原岸线记录现状：{{ detail.原岸线记录现状?.观测点位 || '—' }}</p>
      </article>

      <article class="supplement-panel">
        <h3>定位精度</h3>
        <p v-if="position" data-testid="position-reading">
          手机真实定位精度：<strong>{{ position.定位精度 || '未知' }}</strong>；
          两个替代点间距 {{ position.两点间距m }} 米（{{ position.自动判定 }}）。
        </p>
        <p v-if="position" :class="position.定位可分 ? 'hint' : 'notice-text'" data-testid="position-note">
          {{ position.说明 }}
        </p>
        <p v-if="position" class="hint">
          系统只展示真实精度，不会因为坐标接近就判定巡护员已走到某一点。
        </p>
      </article>
    </div>

    <section v-if="detail" class="supplement-panel">
      <h3>位置图：旧观测与本次待核点位</h3>
      <div class="map-wrap">
        <svg class="position-map" viewBox="0 0 760 240" role="img" aria-label="岸线补测位置图">
          <line :x1="20" :x2="740" y1="150" y2="150" class="map-bank" />
          <text x="20" y="188" class="map-axis">上游</text>
          <text x="712" y="188" class="map-axis">下游</text>
          <line x1="380" x2="380" y1="40" y2="150" class="map-old-line" data-testid="old-point-line" />
          <circle cx="380" cy="150" r="1" class="map-anchor" />
          <g data-testid="map-old-point">
            <circle cx="380" cy="150" r="11" class="map-old" />
            <text x="380" y="124" text-anchor="middle" class="map-label map-old-label">旧点 · {{ detail.card.旧点状态 }}</text>
            <text x="380" y="212" text-anchor="middle" class="map-caption">
              {{ detail.位置图.旧点.观测点位 }}
            </text>
            <text x="380" y="228" text-anchor="middle" class="map-caption">
              拍摄日期 {{ detail.位置图.旧点.拍摄日期 }}
            </text>
          </g>
          <g v-for="point in plottedPoints" :key="point.id" :data-testid="`map-point-${point.id}`">
            <circle :cx="point.px" :cy="150" :r="Math.max(point.accuracyPx, 4)" class="map-accuracy" />
            <circle :cx="point.px" :cy="150" r="8" :class="['map-point', statusClass(point.状态)]" />
            <text :x="point.px" y="86" text-anchor="middle" class="map-label">
              {{ point.方向 }} {{ point.距离 }}
            </text>
            <text :x="point.px" y="100" text-anchor="middle" class="map-status" :class="statusClass(point.状态)">
              {{ point.状态 }}
            </text>
            <text :x="point.px" y="212" text-anchor="middle" class="map-caption">{{ point.观测点位 }}</text>
            <text :x="point.px" y="228" text-anchor="middle" class="map-caption">
              精度 {{ point.定位精度 || '未知' }}<span v-if="point.核实人"> · {{ point.核实人 }}</span>
            </text>
          </g>
        </svg>
      </div>
      <p class="hint">
        圆圈为手机上报的真实定位精度范围，仅供现场参考；是否走到点位由巡护员逐点实地核实。
      </p>
    </section>

    <section v-if="detail" class="supplement-panel">
      <h3>两个替代观测点 · 逐点办理</h3>
      <div class="observation-grid">
        <article v-for="obs in detail.替代观测" :key="obs.id" class="observation-card" :data-testid="`obs-card-${obs.id}`">
          <header>
            <strong>{{ obs.观测方向 }} · 距旧点 {{ obs.距旧点距离 }}</strong>
            <span class="badge" :class="statusClass(obs.status)">{{ obs.status }}</span>
          </header>
          <p class="hint">{{ obs.观测点位 }}</p>
          <p class="hint">
            定位精度 {{ obs.定位精度 || '未知' }}
            <span v-if="obs.核实人"> · {{ obs.核实人 }} {{ obs.核实时间 }}</span>
          </p>

          <div class="row-actions">
            <button
              class="btn"
              type="button"
              :data-testid="`verify-${obs.id}`"
              :disabled="obs.status === '已核实' || !onlineStatus || verifying"
              @click="verify(obs)"
            >
              {{ obs.status === '已核实' ? '已实地核实' : '实地核实' }}
            </button>
          </div>
          <p v-if="!onlineStatus" class="hint">实地核实需要联网确认，断网时请先记在纸质复测单上。</p>

          <form class="resurvey-form" :data-testid="`resurvey-form-${obs.id}`" @submit.prevent="submitResurvey(obs)">
            <label>
              <span>变化类型</span>
              <input v-model="resurvey[obs.id].变化类型" :data-testid="`resurvey-type-${obs.id}`" required />
            </label>
            <label>
              <span>变化幅度</span>
              <input v-model="resurvey[obs.id].变化幅度" :data-testid="`resurvey-amount-${obs.id}`" required />
            </label>
            <label>
              <span>复测人</span>
              <input v-model="resurvey[obs.id].复测人" :data-testid="`resurvey-by-${obs.id}`" required />
            </label>
            <button
              class="btn primary"
              type="submit"
              :data-testid="`submit-resurvey-${obs.id}`"
              :disabled="obs.status !== '已核实' || submitting === obs.id"
            >
              {{ submitting === obs.id ? '提交中…' : (onlineStatus ? '登记复测回执' : '暂存离线复测') }}
            </button>
          </form>
        </article>
      </div>
    </section>

    <section v-if="detail" class="supplement-panel">
      <h3>岸线复测单回执</h3>
      <table class="data-table" data-testid="receipts-table">
        <thead>
          <tr><th>观测方向</th><th>变化类型</th><th>变化幅度</th><th>复测人</th><th>复测时间</th><th>回执状态</th><th>登记编号</th></tr>
        </thead>
        <tbody>
          <tr
            v-for="receipt in receipts"
            :key="String(receipt.id)"
            :data-testid="`receipt-${receipt.id}`"
            :data-state="receipt.回执状态"
          >
            <td>{{ receipt.观测方向 }}</td>
            <td>{{ receipt.变化类型 }}</td>
            <td>{{ receipt.变化幅度 }}</td>
            <td>{{ receipt.复测人 }}</td>
            <td>{{ receipt.复测时间 }}</td>
            <td>{{ receipt.回执状态 }}</td>
            <td>{{ receipt.登记编号 }}</td>
          </tr>
          <tr v-if="!receipts.length">
            <td colspan="7" class="empty-state">尚未登记复测回执</td>
          </tr>
        </tbody>
      </table>
      <p v-if="detail.复测回执.已采用" class="notice-text" data-testid="adopted-receipt">
        本段实际采用回执：{{ detail.复测回执.已采用.登记编号 }}
        （{{ detail.复测回执.已采用.观测方向 }}，{{ detail.复测回执.已采用.复测时间 }}）
      </p>
      <p v-if="detail.复测回执.未采用.length" class="hint" data-testid="unused-receipts">
        未采用的观测：{{ detail.复测回执.未采用.map((item) => item.登记编号).join('、') }}。
        {{ detail.复测回执.后续用途 }}
      </p>
    </section>

    <section v-if="detail" class="supplement-grid">
      <article class="supplement-panel">
        <h3>迟到旧照片归位</h3>
        <p class="hint">旧点照片迟到时只归到原位置，即便有同名替代点更新也不改绑。</p>
        <form class="row-actions" @submit.prevent="submitLatePhoto">
          <input v-model="latePhotoId" data-testid="late-photo-id" placeholder="现场影像 id" />
          <button class="btn" type="submit" data-testid="submit-late-photo">归位旧照片</button>
        </form>
      </article>

      <article class="supplement-panel">
        <h3>巡护交接</h3>
        <p v-if="handover" :class="handover.可推进 ? 'hint' : 'notice-text'" data-testid="handover-note">
          {{ handover.推进说明 }}
        </p>
        <p v-if="handover" class="hint">
          已核实替代点 {{ handover.已核实替代点.length }} 个，待核实 {{ handover.待核实替代点.length }} 个。
        </p>
      </article>
    </section>

    <div v-if="detail" class="page-actions supplement-actions">
      <button
        class="btn primary"
        type="button"
        data-testid="complete-supplement"
        :disabled="!detail.复测回执.已采用 || detail.card.status === '已完成'"
        @click="completeCard"
      >
        {{ detail.card.status === '已完成' ? '补测已完成' : '完成补测' }}
      </button>
      <span class="hint">需本段已有已采用的复测回执。</span>
    </div>

    <footer class="page-foot">
      <span>共 {{ cards.length }} 张补测卡</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'

import {
  approveAlternatives,
  attachLatePhoto,
  createSupplementCard,
  listEntries,
  loadSupplementDetail,
  loadSupplementHandover,
  loadSupplementPosition,
  recordResurvey,
  runAction,
  verifyObservation,
} from '@/api/backend-service'
import type {
  EntryRow,
  PositionReading,
  SupplementDetail,
  SupplementMapPoint,
} from '@/data/types'
import { enqueueOffline, getOfflineQueue, isOnline, syncOfflineQueue } from '@/utils/offline-queue'

const props = defineProps<{ cardId?: string }>()

const cards = ref<EntryRow[]>([])
const selectedId = ref<number | null>(null)
const detail = ref<SupplementDetail | null>(null)
const position = ref<PositionReading | null>(null)
const handover = ref<{ 可推进: boolean; 推进说明: string; 已核实替代点: EntryRow[]; 待核实替代点: EntryRow[] } | null>(null)
const errorMessage = ref('')
const message = ref('')
const onlineStatus = ref(isOnline())
const offlineQueueCount = ref(getOfflineQueue().length)
const showCreate = ref(false)
const showAlternatives = ref(false)
const alternativeUp = reactive({ 距旧点距离: '40m', 观测点位: '' })
const alternativeDown = reactive({ 距旧点距离: '50m', 观测点位: '' })
const creating = ref(false)
const verifying = ref(false)
const submitting = ref<number | null>(null)
const latePhotoId = ref('')
const createValues = reactive<Record<string, string>>({})
const resurvey = reactive<Record<number, Record<string, string>>>({})

const createFields = ['所属河段', '原岸线记录编号', '定位精度', '负责人', '旧点不可达原因', '备注说明']
const receipts = computed(() => {
  if (!detail.value) return []
  const adopted = detail.value.复测回执.已采用
  return [...(adopted ? [adopted] : []), ...detail.value.复测回执.未采用]
})

function meters(text: string | undefined | null): number | null {
  const match = /[-+]?\d+(?:\.\d+)?/.exec(String(text || ''))
  return match ? Number(match[0]) : null
}

const plottedPoints = computed(() => {
  const map = detail.value?.位置图
  if (!map) return []
  const accuracy = meters(map.定位精度) ?? 0
  const extent = Math.max(
    accuracy,
    ...map.替代点.map((point) => Math.abs(point.x)),
    60,
  ) + accuracy + 20
  const scale = 300 / extent
  return map.替代点.map((point: SupplementMapPoint) => {
    const accuracyPx = accuracy * scale
    const clampX = Math.min(Math.max(380 + point.x * scale, 30), 730)
    return { ...point, px: clampX, accuracyPx: Math.max(Math.min(accuracyPx, 200), 6) }
  })
})

function statusClass(status: string): string {
  return `status-${String(status || '').replace(/[^一-龥A-Za-z0-9]/g, '') || 'unknown'}`
}

function clearNotices() {
  errorMessage.value = ''
  message.value = ''
}

async function loadCards() {
  try {
    const payload = await listEntries('bankline_supplement')
    cards.value = payload.items
    const routeId = Number(props.cardId)
    selectedId.value =
      cards.value.find((card) => card.id === routeId)?.id ?? cards.value[0]?.id ?? null
    if (selectedId.value != null) await loadSelected()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补测卡读取失败'
  }
}

async function loadSelected() {
  if (selectedId.value == null) {
    detail.value = null
    return
  }
  try {
    const [payload, reading, handoverPayload] = await Promise.all([
      loadSupplementDetail(selectedId.value),
      loadSupplementPosition(selectedId.value),
      loadSupplementHandover(selectedId.value),
    ])
    detail.value = payload
    position.value = reading
    handover.value = handoverPayload
    for (const observation of payload.替代观测) {
      if (!resurvey[observation.id]) {
        resurvey[observation.id] = {
          变化类型: '',
          变化幅度: '',
          复测人: String(observation.负责人 || ''),
        }
      }
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补测卡读取失败'
  }
}

async function submitAlternatives() {
  if (selectedId.value == null) return
  clearNotices()
  try {
    const result = await approveAlternatives(selectedId.value, [
      { ...alternativeUp, 观测方向: '上游' },
      { ...alternativeDown, 观测方向: '下游' },
    ])
    if (!result.ok) throw new Error(result.message)
    showAlternatives.value = false
    message.value = result.message
    await loadSelected()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '替代点批准失败'
  }
}

async function submitCreate() {
  creating.value = true
  clearNotices()
  try {
    const result = await createSupplementCard({ ...createValues })
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    for (const key of Object.keys(createValues)) delete createValues[key]
    await loadCards()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补测卡建立失败'
  } finally {
    creating.value = false
  }
}

async function verify(observation: EntryRow & { 观测方向: string }) {
  if (selectedId.value == null) return
  verifying.value = true
  clearNotices()
  try {
    const verifier = String(observation.负责人 || detail.value?.card.负责人 || '').trim()
    if (!verifier) throw new Error('缺少核实人，请先在补测卡上登记负责人')
    const result = await verifyObservation(Number(observation.id), verifier)
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await loadSelected()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '实地核实失败'
  } finally {
    verifying.value = false
  }
}

async function submitResurvey(observation: EntryRow & { 观测方向: string; status: string }) {
  if (selectedId.value == null || !detail.value) return
  const values = { ...resurvey[observation.id] }
  submitting.value = Number(observation.id)
  clearNotices()
  try {
    if (!values.变化类型 || !values.变化幅度 || !values.复测人) {
      throw new Error('请填写变化类型、变化幅度和复测人')
    }
    if (!onlineStatus.value) {
      enqueueOffline({
        module: 'bankline_resurvey',
        values: {
          ...values,
          补测卡号: String(detail.value.card.补测卡号),
          所属河段: String(detail.value.card.所属河段),
          观测方向: String(observation.观测方向),
          观测点id: String(observation.id),
          复测时间: new Date().toISOString().replace('T', ' ').slice(0, 19),
        },
      })
      offlineQueueCount.value = getOfflineQueue().length
      message.value = '复测回执已暂存离线队列，恢复网络后自动回传并重算本段采用回执。'
      return
    }
    const result = await recordResurvey(
      selectedId.value,
      { ...values, 复测时间: new Date().toISOString().replace('T', ' ').slice(0, 19) },
      Number(observation.id),
    )
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await loadSelected()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复测回执登记失败'
  } finally {
    submitting.value = null
  }
}

async function submitLatePhoto() {
  if (selectedId.value == null) return
  clearNotices()
  try {
    const photoId = Number(latePhotoId.value)
    if (!Number.isInteger(photoId) || photoId <= 0) throw new Error('请填写现场影像 id')
    const result = await attachLatePhoto(selectedId.value, photoId)
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await loadSelected()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '照片归位失败'
  }
}

async function completeCard() {
  if (!detail.value) return
  clearNotices()
  try {
    const result = await runAction('bankline_supplement', Number(detail.value.card.id), '完成补测')
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await loadCards()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '完成补测失败'
  }
}

async function triggerSync() {
  clearNotices()
  try {
    const result = await syncOfflineQueue()
    offlineQueueCount.value = getOfflineQueue().length
    if (result.synced > 0) await loadSelected()
    if (result.failed > 0) {
      errorMessage.value = `同步完成：成功${result.synced}条，失败${result.failed}条${result.errors.length ? '：' + result.errors[0] : ''}`
    } else if (result.synced > 0) {
      message.value = `离线复测已回传 ${result.synced} 条，已重算本段采用回执。`
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '同步失败'
  }
}

let checkInterval: ReturnType<typeof setInterval> | null = null

onMounted(() => {
  void loadCards()
  checkInterval = setInterval(() => {
    onlineStatus.value = isOnline()
    offlineQueueCount.value = getOfflineQueue().length
  }, 3000)
})

onUnmounted(() => {
  if (checkInterval) clearInterval(checkInterval)
})
</script>

<style scoped>
.supplement { max-width: 1100px; }
.supplement-toolbar { display: flex; gap: 16px; align-items: flex-end; margin: 12px 0; flex-wrap: wrap; }
.supplement-toolbar select { padding: 8px; border: 1px solid var(--border); border-radius: 6px; font: inherit; }
.supplement-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; margin-bottom: 12px; }
.supplement-panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 12px; }
.supplement-panel h3 { margin: 0 0 8px; font-size: 16px; }
.snapshot { display: grid; grid-template-columns: 7em 1fr; gap: 4px 10px; margin: 0 0 8px; font-size: 13px; }
.snapshot dt { color: var(--muted); }
.snapshot dd { margin: 0; font-weight: 600; }
.hint { color: var(--muted); font-size: 12px; margin: 6px 0; }
.notice-text { color: #ab6e29; font-size: 13px; margin: 6px 0; }
.map-wrap { overflow-x: auto; }
.position-map { width: 100%; min-width: 560px; height: 240px; }
.map-bank { stroke: #8b6f47; stroke-width: 4; }
.map-old-line { stroke: #9ca3af; stroke-width: 1.5; stroke-dasharray: 5 4; }
.map-anchor { fill: transparent; }
.map-old { fill: #6b7280; stroke: #374151; stroke-width: 2; }
.map-point { stroke: #1f2937; stroke-width: 1.5; }
.map-point.status-已批准 { fill: #f59e0b; }
.map-point.status-已核实 { fill: #16a34a; }
.map-point.status-已采用 { fill: #16a34a; }
.map-accuracy { fill: rgb(31 111 235 / 12%); stroke: rgb(31 111 235 / 35%); stroke-dasharray: 4 3; }
.map-label { font-size: 12px; fill: #1f2937; font-weight: 600; }
.map-status { font-size: 11px; fill: var(--muted); }
.map-caption { font-size: 11px; fill: #334155; }
.map-old-label { fill: #374151; }
.map-axis { font-size: 12px; fill: var(--muted); }
.observation-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }
.observation-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; background: #fafbfc; }
.observation-card header { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.badge { font-size: 12px; padding: 2px 8px; border-radius: 10px; background: #e5e7eb; }
.badge.status-已核实 { background: #dcfce7; color: #166534; }
.badge.status-已批准 { background: #fef3c7; color: #92400e; }
.resurvey-form { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 10px; }
.resurvey-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.resurvey-form input { padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; font: inherit; }
.resurvey-form button { grid-column: 1 / -1; }
.supplement-actions { align-items: center; margin-top: 4px; }
@media (max-width: 720px) {
  .resurvey-form { grid-template-columns: 1fr; }
  .supplement-panel { padding: 12px; }
}
</style>
