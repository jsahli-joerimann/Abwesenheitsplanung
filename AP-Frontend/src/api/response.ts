import { absenceDisplay } from '../features/planning/models.ts'
import type { AbsenceCode } from '../features/planning/models.ts'
import { parseIsoDay } from '../lib/calendar.ts'

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

export function isIsoDay(value: unknown): value is string {
  return typeof value === 'string' && parseIsoDay(value) !== undefined
}

export function isAbsenceCode(value: unknown): value is AbsenceCode {
  return typeof value === 'string' && Object.hasOwn(absenceDisplay, value)
}
