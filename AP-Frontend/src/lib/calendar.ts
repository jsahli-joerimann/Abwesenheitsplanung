const monthFormatter = new Intl.DateTimeFormat('de-CH', {
  month: 'long', year: 'numeric', timeZone: 'UTC',
})
const weekdayFormatter = new Intl.DateTimeFormat('de-CH', {
  weekday: 'short', timeZone: 'UTC',
})
const longDateFormatter = new Intl.DateTimeFormat('de-CH', {
  dateStyle: 'full', timeZone: 'UTC',
})
const rangeFormatter = new Intl.DateTimeFormat('de-CH', {
  day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC',
})
const swissDayFormatter = new Intl.DateTimeFormat('en-CA', {
  year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Europe/Zurich',
})

const dayInMilliseconds = 86_400_000

export type CalendarView = 'week' | 'month' | 'year'

export interface DateRange {
  start: string
  end: string
}

export function parseIsoDay(value: string): Date | undefined {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return
  const date = new Date(`${value}T00:00:00Z`)
  if (Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value) {
    return date
  }
}

function isoWeek(date: Date): { key: string; label: string } {
  const thursday = new Date(date)
  const weekday = thursday.getUTCDay() || 7
  thursday.setUTCDate(thursday.getUTCDate() + 4 - weekday)
  const year = thursday.getUTCFullYear()
  const yearStart = new Date(thursday)
  yearStart.setUTCMonth(0, 1)
  const week = Math.ceil(((thursday.getTime() - yearStart.getTime()) / dayInMilliseconds + 1) / 7)
  return { key: `${year}-${week}`, label: `KW ${week}` }
}

export function swissToday(now = new Date()): string {
  return swissDayFormatter.format(now)
}

function toIsoDay(date: Date): string {
  return date.toISOString().slice(0, 10)
}

export function shiftDay(iso: string, days: number): string {
  const date = new Date(`${iso}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return toIsoDay(date)
}

export function calendarWindow(view: CalendarView, iso: string): DateRange {
  const start = new Date(`${iso}T00:00:00Z`)
  if (view === 'week') {
    start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7))
    return { start: toIsoDay(start), end: shiftDay(toIsoDay(start), 6) }
  }

  start.setUTCDate(1)
  if (view === 'year') start.setUTCMonth(0)
  const end = new Date(start)
  end.setUTCMonth(end.getUTCMonth() + (view === 'year' ? 12 : 1), 0)
  return { start: toIsoDay(start), end: toIsoDay(end) }
}

export function calendarHeading(view: CalendarView, iso: string): string {
  const day = new Date(`${iso}T00:00:00Z`)
  if (view === 'week') {
    const week = isoWeek(day)
    return `${week.label} · ${week.key.split('-')[0]}`
  }
  return view === 'year' ? String(day.getUTCFullYear()) : monthFormatter.format(day)
}

export function listCalendarDays(start: string, end: string): string[] {
  const first = parseIsoDay(start)
  const last = parseIsoDay(end)
  if (!first || !last || first > last) return []
  const count = (last.getTime() - first.getTime()) / dayInMilliseconds + 1
  return Array.from({ length: count }, (_, index) => toIsoDay(new Date(first.getTime() + index * dayInMilliseconds)))
}

export interface CalendarDay {
  iso: string
  month: string
  week: { key: string; label: string }
  weekday: string
  number: number
  label: string
  weekend: boolean
  today: boolean
}

export function describeDays(days: readonly string[], now = new Date()): CalendarDay[] {
  const today = swissToday(now)
  return days.map((iso) => {
    const date = new Date(`${iso}T00:00:00Z`)
    return {
      iso,
      month: monthFormatter.format(date),
      week: isoWeek(date),
      weekday: weekdayFormatter.format(date),
      number: date.getUTCDate(),
      label: longDateFormatter.format(date),
      weekend: date.getUTCDay() === 0 || date.getUTCDay() === 6,
      today: iso === today,
    }
  })
}

export function formatPeriod(days: readonly string[]): string {
  const start = days[0]
  const end = days.at(-1)
  if (!start || !end) return 'Kein Zeitraum'
  return rangeFormatter.formatRange(new Date(`${start}T00:00:00Z`), new Date(`${end}T00:00:00Z`))
}

export interface CalendarGroup {
  key: string
  label: string
  length: number
}

export function groupDays(
  days: readonly CalendarDay[],
  identify: (day: CalendarDay) => { key: string; label: string },
): CalendarGroup[] {
  const groups: CalendarGroup[] = []
  for (const day of days) {
    const { key, label } = identify(day)
    const previous = groups.at(-1)
    if (previous?.key === key) {
      previous.length++
    } else {
      groups.push({ key, label, length: 1 })
    }
  }
  return groups
}
