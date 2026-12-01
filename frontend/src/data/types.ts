/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  required?: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 岸线补测现场视图使用的位置图与回执结构。 */
export type SupplementMapPoint = {
  id: number
  方向: string
  距离: string
  距离m: number
  x: number
  观测点位: string
  定位精度: string
  状态: string
  核实人: string
  核实时间: string
  回执: string
}

export type SupplementReceipt = EntryRow & {
  回执状态?: string
  达标?: boolean
  未达标原因?: string
}

export type PositionReading = {
  补测卡号: string
  定位精度: string
  两点间距m: number
  定位可分: boolean
  自动判定: string
  说明: string
}

export type SupplementMap = {
  旧点: { 观测点位: string; 拍摄日期: string; 状态: string; 不可达原因: string; x: number }
  替代点: SupplementMapPoint[]
  两点间距m: number
  定位精度: string
  定位可分: boolean
  说明: string
}

export type SupplementDetail = {
  card: EntryRow
  原位置快照: { 观测点位: string; 拍摄日期: string; 原岸线记录编号: string; 冻结说明: string }
  原岸线记录现状: EntryRow | null
  原记录已改名或移动: boolean
  替代观测: (EntryRow & { 观测方向: string; 距旧点距离: string; status: string })[]
  复测回执: { 已采用: SupplementReceipt | null; 未采用: SupplementReceipt[]; 后续用途: string }
  位置图: SupplementMap
  本段完成量: { 河段: string; 补测卡数: number; 完成段数: number; 说明: string }
}
