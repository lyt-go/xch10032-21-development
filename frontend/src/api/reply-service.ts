/** 办件答复回执：公众服务按答复号查卷宗、补发、回执与窗口领取。 */
import { request } from './client'

export type DispatchFact = {
  答复号: string
  材料类别: string
  发送类型: string
  表号: string
  版本: string
  发送时间: string
  送达回执: boolean
  回执时间: string | null
  处置状态?: string
}

export type ArchiveRef = {
  整编档案ID: number
  办件ID: number
  原答复号: string
  引用类别: 'original' | 'corrected'
  引用说明: string
  登记时间: string
  备注: string
}

export type ReplyLookup = {
  found: boolean
  message: string
  case: {
    id: number
    服务内容: string
    服务对象: string
    办件编号: string
    关联测站编号: string
    年度: string
    status: string
  } | null
  original: {
    原答复号: string
    表号: string
    版本: string
    材料类别: string
    发送时间: string
    送达回执: boolean
  } | null
  dispatches: DispatchFact[]
  next_pickup: {
    原答复号: string
    办件ID: number
    本次已发凭据: string | null
    下一次凭据: string
    下一次序号: number
    已领取次数: number
    待确认补发数: number
  } | null
  archive_refs: ArchiveRef[]
}

export type ActionResponse = {
  ok: boolean
  message: string
  entry: Record<string, unknown> | null
}

async function post(path: string, body: Record<string, unknown>): Promise<ActionResponse> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw new Error('办件答复操作失败')
  return (await response.json()) as ActionResponse
}

/** 公众服务入口：凭办件答复号查询历史整编档案与发送事实链。 */
export async function lookupByReplyNo(replyNo: string): Promise<ReplyLookup> {
  const response = await request(`/api/reply/lookup?reply_no=${encodeURIComponent(replyNo)}`)
  if (!response.ok) throw new Error('办件答复查询失败')
  return (await response.json()) as ReplyLookup
}

/** 窗口首次发送办件答复，生成不可变的原答复号。 */
export function registerDispatch(payload: {
  case_id: number
  station_code: string
  year: string
  form_no: string
  version: string
  remark?: string
}): Promise<ActionResponse> {
  return post('/api/reply/dispatch', payload)
}

/** 单位更正补发；同一版档案在同一办件只记一份可查处置。 */
export function issueReissue(payload: {
  case_id: number
  reply_no: string
  form_no: string
  version: string
  remark?: string
}): Promise<ActionResponse> {
  return post('/api/reply/reissue', payload)
}

/** 送达回执确认；回执延迟返回时幂等登记。 */
export function confirmReceipt(payload: {
  case_id: number
  reply_no: string
  remark?: string
}): Promise<ActionResponse> {
  return post('/api/reply/receipt', payload)
}

/** 申请人凭原答复号领取；补发回执未返回时另一窗口仍可继续处理。 */
export function pickupByReplyNo(payload: {
  reply_no: string
  window?: string
  remark?: string
}): Promise<ActionResponse> {
  return post('/api/reply/pickup', payload)
}

/** 整编档案关联办件索引，区分原发送依据与勘误后的材料。 */
export function linkArchive(payload: {
  archive_id: number
  case_id: number
  reply_no: string
  reference_kind: 'original' | 'corrected'
  remark?: string
}): Promise<ActionResponse> {
  return post('/api/reply/archive-link', payload)
}

/** 整编视角的办件索引总览。 */
export async function loadArchiveCaseIndex(): Promise<{
  items: Array<{
    办件ID: number
    办件编号: string
    服务对象: string
    测站编号: string
    年度: string
    status: string
    发送事实: Array<Record<string, unknown>>
    档案引用: ArchiveRef[]
  }>
  total: number
}> {
  const response = await request('/api/reply/archive-index')
  if (!response.ok) throw new Error('办件索引读取失败')
  return await response.json()
}
