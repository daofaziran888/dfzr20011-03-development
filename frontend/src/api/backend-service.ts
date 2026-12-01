import { fetchJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  OverviewResult,
  PageResult,
  PositionReading,
  SupplementDetail,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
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

export async function loadSupplementDetail(cardId: number): Promise<SupplementDetail> {
  return fetchJson<SupplementDetail>(`/api/cross/bankline-supplement/${cardId}/detail`)
}

export async function loadSupplementPosition(cardId: number): Promise<PositionReading> {
  return fetchJson<PositionReading>(`/api/cross/bankline-supplement/${cardId}/position`)
}

export async function loadSupplementHandover(cardId: number): Promise<{
  补测卡号: string; 所属河段: string; 可推进: boolean; 推进说明: string
  已核实替代点: EntryRow[]; 待核实替代点: EntryRow[]
}> {
  return fetchJson(`/api/cross/bankline-supplement/${cardId}/handover`)
}

export async function createSupplementCard(values: Record<string, string>): Promise<ActionResult & { entry?: EntryRow }> {
  return postJson('/api/bankline_supplement', { values })
}

export async function approveAlternatives(
  cardId: number,
  alternatives: { 观测方向: string; 距旧点距离: string; 观测点位: string; 经纬度?: string; 批准人?: string }[],
): Promise<ActionResult> {
  return postJson(`/api/cross/bankline-supplement/${cardId}/alternatives`, { alternatives })
}

export async function verifyObservation(observationId: number, verifier: string): Promise<ActionResult> {
  return postJson(`/api/cross/bankline-supplement/observations/${observationId}/verify`, { verifier })
}

export async function attachLatePhoto(cardId: number, photoId: number): Promise<ActionResult> {
  return postJson(`/api/cross/bankline-supplement/${cardId}/late-photo?photo_id=${photoId}`, {})
}

export async function recordResurvey(
  cardId: number,
  values: Record<string, string>,
  observationId: number,
  routeId?: number,
): Promise<ActionResult> {
  return postJson(`/api/cross/bankline-supplement/${cardId}/resurvey`, {
    observation_id: observationId,
    route_id: routeId,
    values,
  })
}

async function postJson<Result>(path: string, body: unknown): Promise<Result> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw new Error(`接口返回 ${response.status}，操作未生效`)
  return (await response.json()) as Result
}
