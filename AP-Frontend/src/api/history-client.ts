import type { AbsenceCode } from '../features/planning/models.ts'
import { isAbsenceCode, isIsoDay, isNonEmptyString, isRecord } from './response.ts'
import { apiFetch } from './session.ts'

export interface HistoryEvent {
  employee_number: string
  employee_name: string | null
  day: string
  recorded_at: string
  action: 'created' | 'changed' | 'deleted'
  previous_code: AbsenceCode | null
  new_code: AbsenceCode | null
  source: 'local_demo' | 'manual' | 'excel_import'
  actor_name: string | null
}

interface HistoryPage {
  events: HistoryEvent[]
  nextBefore: number | null
}

function isHistoryEvent(value: unknown): value is HistoryEvent {
  if (!isRecord(value)) return false
  const { employee_number, employee_name, day, recorded_at, source, action, previous_code, new_code, actor_name } = value
  if (
    !isNonEmptyString(employee_number) || !(employee_name === null || isNonEmptyString(employee_name)) ||
    !isIsoDay(day) || typeof recorded_at !== 'string' || !recorded_at.endsWith('Z') ||
    !Number.isFinite(Date.parse(recorded_at)) || (source !== 'local_demo' && source !== 'manual' && source !== 'excel_import') ||
    !(actor_name === null || isNonEmptyString(actor_name))
  ) return false

  switch (action) {
    case 'created': return previous_code === null && isAbsenceCode(new_code)
    case 'changed': return isAbsenceCode(previous_code) && isAbsenceCode(new_code)
    case 'deleted': return isAbsenceCode(previous_code) && new_code === null
    default: return false
  }
}

export async function fetchHistory(before: number | null = null): Promise<HistoryPage> {
  const url = before === null ? '/api/planning/history' : `/api/planning/history?before=${before}`
  const response = await apiFetch(url, { headers: { Accept: 'application/json' } })
  if (!response.ok) throw new Error(`History request failed (${response.status})`)
  const data: unknown = await response.json()
  if (!isRecord(data) || !Array.isArray(data.events) || !data.events.every(isHistoryEvent)) {
    throw new Error('Invalid history response')
  }
  const nextBefore = data.next_before
  if (nextBefore !== null && (
    typeof nextBefore !== 'number' || !Number.isSafeInteger(nextBefore) || nextBefore < 1 ||
    (before !== null && nextBefore >= before) || data.events.length === 0
  )) throw new Error('Invalid history cursor')

  return { events: data.events, nextBefore }
}
