import { isIsoDay, isNonEmptyString, isRecord } from './response.ts'
import { apiFetch } from './session.ts'
import type { OrganizationFilters } from '../ui/filter-select.ts'

export interface CapacityTotals {
  scheduled_person_days: number
  available_person_days: number
  provisional_days: number
  approved_vacation_days: number
}

export interface DailyCapacity extends CapacityTotals {
  day: string
  available_people: number
  weekend: boolean
  holiday_locations: string[]
}

export interface WeeklyCapacity extends CapacityTotals {
  iso_year: number
  iso_week: number
  start_day: string
  end_day: string
}

export interface CapacityFilters extends OrganizationFilters {
  start_day: string
  end_day: string
}

export interface CapacityReport {
  calendar_start: string
  calendar_end: string
  start_day: string
  end_day: string
  locations: string[]
  departments: string[]
  departments_by_location: Record<string, string[]>
  organizations?: OrganizationFilters[]
  selected_people: number
  totals: CapacityTotals
  days: DailyCapacity[]
  weeks: WeeklyCapacity[]
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

function isPersonDays(value: unknown): value is number {
  return typeof value === 'number' && value >= 0 && Number.isSafeInteger(value * 2)
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isNonEmptyString)
}

function isTotals(value: unknown): value is CapacityTotals {
  if (!isRecord(value)) return false
  const { scheduled_person_days, available_person_days, provisional_days, approved_vacation_days } = value
  return isCount(scheduled_person_days) && isPersonDays(available_person_days) &&
    isCount(provisional_days) && isPersonDays(approved_vacation_days) &&
    available_person_days + provisional_days + approved_vacation_days <= scheduled_person_days
}

function isDay(value: unknown): value is DailyCapacity {
  if (!isRecord(value)) return false
  const { day, available_people, weekend, holiday_locations } = value
  return isTotals(value) && isIsoDay(day) && isCount(available_people) &&
    available_people <= value.scheduled_person_days && typeof weekend === 'boolean' && isStringList(holiday_locations)
}

function isWeek(value: unknown): value is WeeklyCapacity {
  if (!isRecord(value)) return false
  const { iso_year, iso_week, start_day, end_day } = value
  return isTotals(value) && isCount(iso_year) && isCount(iso_week) && iso_week >= 1 && iso_week <= 53 &&
    isIsoDay(start_day) && isIsoDay(end_day) && start_day <= end_day
}

function isCapacityReport(value: unknown): value is CapacityReport {
  if (!isRecord(value)) return false
  const { calendar_start, calendar_end, start_day, end_day, locations, departments, departments_by_location, organizations,
    selected_people, totals, days, weeks } = value
  return isIsoDay(calendar_start) && isIsoDay(calendar_end) && isIsoDay(start_day) && isIsoDay(end_day) &&
    calendar_start <= start_day && start_day <= end_day && end_day <= calendar_end &&
    isStringList(locations) && isStringList(departments) && isCount(selected_people) && isTotals(totals) &&
    isRecord(departments_by_location) && Object.values(departments_by_location).every(isStringList) &&
    locations.every((location) => Object.hasOwn(departments_by_location, location)) &&
    (organizations === undefined || (Array.isArray(organizations) && organizations.every((organization: unknown) =>
      isRecord(organization) && isNonEmptyString(organization.location) && typeof organization.company === 'string' &&
      typeof organization.department === 'string'))) &&
    Array.isArray(days) && days.every(isDay) && Array.isArray(weeks) && weeks.every(isWeek)
}

export async function fetchCapacity(filters: CapacityFilters, signal: AbortSignal): Promise<CapacityReport> {
  const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== ''))
  const response = await apiFetch(`/api/planning/capacity?${query}`, {
    headers: { Accept: 'application/json' },
    signal,
  })
  if (!response.ok) throw new Error(`Capacity request failed (${response.status})`)
  const report: unknown = await response.json()
  if (!isCapacityReport(report)) throw new Error('Invalid capacity response')
  return report
}
