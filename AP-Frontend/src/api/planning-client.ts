import { baseAbsenceRevision } from '../features/planning/models.ts'
import type { AbsenceCode, EmployeePlanning, PlanningData } from '../features/planning/models.ts'
import { isAbsenceCode, isIsoDay, isNonEmptyString, isRecord } from './response.ts'
import type { DateRange } from '../lib/calendar.ts'
import { apiFetch } from './session.ts'

export class InvalidPlanningResponse extends Error {}
export class OccupiedPlanningDay extends Error {}
export class StaleAbsence extends Error {}
export class OccupiedPlanningPeriod extends Error {
  readonly days: readonly string[]

  constructor(days: readonly string[]) {
    super('Planning period contains occupied days')
    this.days = days
  }
}

export class VacationApprovalConflict extends Error {
  readonly days: readonly string[]

  constructor(days: readonly string[]) {
    super('Selected vacation days changed or are not provisional')
    this.days = days
  }
}

export class BatchAbsenceConflict extends Error {
  readonly days: readonly string[]

  constructor(days: readonly string[]) {
    super('Selected absences changed since the preview')
    this.days = days
  }
}

function isRevision(value: unknown, minimum = 1): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= minimum
}

function parseEmployee(value: unknown, days: ReadonlySet<string>): EmployeePlanning {
  if (!isRecord(value)) throw new InvalidPlanningResponse()
  const { employee_number, first_name, last_name, department, location, absences, manual_absence_revisions } = value
  const company = value.company ?? ''
  const { editable, unavailable_days, partial_days } = value
  if (
    !isNonEmptyString(employee_number) || !isNonEmptyString(first_name) ||
    !isNonEmptyString(last_name) || typeof department !== 'string' || typeof company !== 'string' ||
    !isNonEmptyString(location) || !isRecord(absences) || !isRecord(manual_absence_revisions) ||
    typeof editable !== 'boolean' || !Array.isArray(unavailable_days) || !Array.isArray(partial_days) ||
    ![...unavailable_days, ...partial_days].every((day) => isIsoDay(day) && days.has(day))
  ) throw new InvalidPlanningResponse()

  const entries: EmployeePlanning['absences'] = {}
  for (const [day, code] of Object.entries(absences)) {
    if (!days.has(day) || !isAbsenceCode(code)) throw new InvalidPlanningResponse()
    entries[day] = code
  }
  const revisions: EmployeePlanning['manual_absence_revisions'] = {}
  for (const [day, revision] of Object.entries(manual_absence_revisions)) {
    if (!Object.hasOwn(entries, day) || !isRevision(revision)) throw new InvalidPlanningResponse()
    revisions[day] = revision
  }
  return {
    employee_number, first_name, last_name, department, location, company,
    absences: entries, manual_absence_revisions: revisions,
    editable, unavailable_days, partial_days,
  }
}

function parsePlanning(value: unknown): PlanningData {
  if (!isRecord(value) || !Array.isArray(value.days) || !Array.isArray(value.employees)) {
    throw new InvalidPlanningResponse()
  }
  const { calendar_start, calendar_end } = value
  const days: unknown[] = value.days
  if (!isIsoDay(calendar_start) || !isIsoDay(calendar_end) || calendar_start > calendar_end ||
    !days.every((day): day is string => isIsoDay(day) && day >= calendar_start && day <= calendar_end)) {
    throw new InvalidPlanningResponse()
  }

  const orderedDays = [...days].sort()
  const daySet = new Set(orderedDays)
  const employees = value.employees.map((entry: unknown) => parseEmployee(entry, daySet))
  const siteAbsences = value.site_absences === undefined ? {} : value.site_absences
  if (!isRecord(siteAbsences) || !Object.values(siteAbsences).every((entries) => isRecord(entries) &&
    Object.entries(entries).every(([day, code]) => daySet.has(day) && (code === 'F' || code === 'FT')))) {
    throw new InvalidPlanningResponse()
  }
  const employeeNumbers = new Set(employees.map((employee) => employee.employee_number))
  if (daySet.size !== days.length || employeeNumbers.size !== employees.length ||
    (days.length === 0 && employees.length > 0)) {
    throw new InvalidPlanningResponse()
  }
  return { calendar_start, calendar_end, days: orderedDays, employees, site_absences: siteAbsences as PlanningData['site_absences'] }
}

export async function fetchPlanning(range?: DateRange, signal?: AbortSignal): Promise<PlanningData> {
  const query = range ? `?${new URLSearchParams({ start_day: range.start, end_day: range.end })}` : ''
  const response = await apiFetch(`/api/planning${query}`, { headers: { Accept: 'application/json' }, signal })
  if (!response.ok) throw new Error(`Planning request failed (${response.status})`)
  let data: unknown
  try {
    data = await response.json()
  } catch (error) {
    if (error instanceof SyntaxError) throw new InvalidPlanningResponse()
    throw error
  }
  return parsePlanning(data)
}

function absenceUrl(employeeNumber: string, day: string): string {
  return `/api/planning/employees/${encodeURIComponent(employeeNumber)}/absences/${day}`
}

export async function saveAbsence(
  employeeNumber: string, day: string, code: AbsenceCode, revision?: number,
): Promise<number> {
  const isEdit = revision !== undefined
  const response = await apiFetch(absenceUrl(employeeNumber, day), {
    method: isEdit ? 'PATCH' : 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(isEdit ? { code, expected_revision: revision } : { code }),
  })
  if (isEdit && (response.status === 404 || response.status === 409)) throw new StaleAbsence()
  if (response.status === 409) throw new OccupiedPlanningDay()
  if (response.status !== (isEdit ? 200 : 201)) throw new Error(`Absence save failed (${response.status})`)

  const entry: unknown = await response.json()
  if (!isRecord(entry) || entry.employee_number !== employeeNumber ||
    entry.day !== day || entry.code !== code || !isRevision(entry.revision, isEdit ? baseAbsenceRevision : 1)) {
    throw new InvalidPlanningResponse()
  }
  return entry.revision
}

export async function deleteAbsence(employeeNumber: string, day: string, revision: number): Promise<void> {
  const response = await apiFetch(absenceUrl(employeeNumber, day), {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_revision: revision }),
  })
  if (response.status === 404 || response.status === 409) throw new StaleAbsence()
  if (response.status !== 204) throw new Error(`Absence deletion failed (${response.status})`)
}

export async function saveAbsencePeriod(
  employeeNumber: string, days: readonly string[], code: AbsenceCode,
): Promise<SavedDay[]> {
  const start = days[0]
  const end = days.at(-1)
  if (!start || !end) throw new InvalidPlanningResponse()
  const url = `/api/planning/employees/${encodeURIComponent(employeeNumber)}/absence-periods`
  const response = await apiFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ start_day: start, end_day: end, code }),
  })
  if (response.status === 409) {
    throw new OccupiedPlanningPeriod(await readConflictDays(response, 'occupied_days', days))
  }
  if (response.status !== 201) throw new Error(`Absence period save failed (${response.status})`)
  return readSavedDays(await response.json(), employeeNumber, days, code)
}

export async function approveVacation(employee: EmployeePlanning, days: readonly string[]): Promise<SavedDay[]> {
  const number = employee.employee_number
  const url = `/api/planning/employees/${encodeURIComponent(number)}/vacation-approvals`
  const response = await apiFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({
      days: days.map((day) => ({ day, expected_revision: employee.manual_absence_revisions[day] ?? baseAbsenceRevision })),
    }),
  })
  if (response.status === 409) {
    throw new VacationApprovalConflict(await readConflictDays(response, 'conflicting_days', days))
  }
  if (!response.ok) throw new Error(`Vacation approval failed (${response.status})`)
  return readSavedDays(await response.json(), number, days, 'F')
}

export interface VersionedDay {
  day: string
  expected_revision: number
}

export async function changeAbsencePeriod(
  employeeNumber: string, days: readonly VersionedDay[], code: AbsenceCode | null,
): Promise<SavedDay[]> {
  const url = `/api/planning/employees/${encodeURIComponent(employeeNumber)}/absence-periods`
  const response = await apiFetch(url, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ days: days.map(({ day, expected_revision }) => ({ day, expected_revision })), code }),
  })
  if (response.status === 409) {
    const dates = days.map(({ day }) => day)
    throw new BatchAbsenceConflict(await readConflictDays(response, 'conflicting_days', dates))
  }
  if (response.status !== 200) throw new Error(`Absence period change failed (${response.status})`)
  const entries: unknown = await response.json()
  const revisions = new Map(days.map(({ day, expected_revision }) => [day, expected_revision + 1]))
  if (!Array.isArray(entries) || entries.length !== revisions.size) throw new InvalidPlanningResponse()
  return entries.map((entry: unknown) => {
    if (!isRecord(entry) || !isIsoDay(entry.day) || !isRevision(entry.revision) ||
      entry.revision !== revisions.get(entry.day)) throw new InvalidPlanningResponse()
    revisions.delete(entry.day)
    return { day: entry.day, revision: entry.revision }
  })
}

interface SavedDay {
  day: string
  revision: number
}

async function readConflictDays(response: Response, field: string, days: readonly string[]): Promise<string[]> {
  const data: unknown = await response.json()
  const conflicts = isRecord(data) && isRecord(data.detail) ? data.detail[field] : undefined
  if (Array.isArray(conflicts) && conflicts.length && conflicts.every(
    (day) => isIsoDay(day) && days.includes(day),
  )) return conflicts
  throw new InvalidPlanningResponse()
}

function readSavedDays(
  entries: unknown, employeeNumber: string, days: readonly string[], code: AbsenceCode,
): SavedDay[] {
  if (!Array.isArray(entries) || entries.length !== days.length) throw new InvalidPlanningResponse()
  return entries.map((entry: unknown, index) => {
    const day = days[index]
    if (!isRecord(entry) || entry.employee_number !== employeeNumber ||
      entry.day !== day || entry.code !== code || !isRevision(entry.revision)) {
      throw new InvalidPlanningResponse()
    }
    return { day, revision: entry.revision }
  })
}
