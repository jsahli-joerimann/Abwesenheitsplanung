import { calendarHeading, calendarWindow, formatPeriod, parseIsoDay, shiftDay, swissToday } from '../../lib/calendar.ts'
import type { CalendarView, DateRange } from '../../lib/calendar.ts'

const viewNames = { week: 'Woche', month: 'Monat', year: 'Jahr' } as const

export function createCalendarNavigation(
  bounds: DateRange, initialDay: string, onChange: (range: DateRange, focusDay?: string) => void,
): HTMLElement {
  const navigation = document.createElement('section')
  navigation.className = 'flex min-w-0 flex-wrap items-center justify-between gap-x-5 gap-y-3 rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-xs'
  navigation.setAttribute('aria-label', 'Kalendernavigation')
  navigation.innerHTML = `
    <div class="flex flex-wrap items-center gap-3">
      <div class="flex items-center gap-1" role="group" aria-label="Zeitraum wechseln">
        <button type="button" data-calendar-step="previous" class="grid size-8 place-items-center rounded-md border border-slate-300 text-base text-slate-700 hover:bg-slate-100 disabled:opacity-40">‹</button>
        <button type="button" data-calendar-step="next" class="grid size-8 place-items-center rounded-md border border-slate-300 text-base text-slate-700 hover:bg-slate-100 disabled:opacity-40">›</button>
        <button type="button" class="calendar-today min-h-8 rounded-md border border-slate-300 px-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-40">Heute</button>
      </div>
      <div aria-live="polite" aria-atomic="true">
        <h2 class="calendar-title text-sm font-semibold text-slate-900"></h2>
        <p class="calendar-range text-xs text-slate-600"></p>
      </div>
    </div>
    <div class="flex flex-wrap items-center gap-3">
      <div class="flex gap-1 rounded-md bg-slate-100 p-1" role="group" aria-label="Kalenderansicht">
        <button type="button" data-calendar-view="week" class="rounded px-3 py-1.5 text-xs font-semibold text-slate-700 aria-pressed:bg-white aria-pressed:text-blue-900 aria-pressed:shadow-xs">Woche</button>
        <button type="button" data-calendar-view="month" class="rounded px-3 py-1.5 text-xs font-semibold text-slate-700 aria-pressed:bg-white aria-pressed:text-blue-900 aria-pressed:shadow-xs">Monat</button>
        <button type="button" data-calendar-view="year" class="rounded px-3 py-1.5 text-xs font-semibold text-slate-700 aria-pressed:bg-white aria-pressed:text-blue-900 aria-pressed:shadow-xs">Jahr</button>
      </div>
      <label class="filter-field flex items-center gap-2 [&>input]:h-8 [&>input]:w-36">
        Zu Datum
        <input name="calendar-date" type="date" required>
      </label>
    </div>
  `
  const previous = navigation.querySelector<HTMLButtonElement>('[data-calendar-step="previous"]')!
  const next = navigation.querySelector<HTMLButtonElement>('[data-calendar-step="next"]')!
  const todayButton = navigation.querySelector<HTMLButtonElement>('.calendar-today')!
  const title = navigation.querySelector<HTMLElement>('.calendar-title')!
  const periodLabel = navigation.querySelector<HTMLElement>('.calendar-range')!
  const jump = navigation.querySelector<HTMLInputElement>('input')!
  const modes = navigation.querySelectorAll<HTMLButtonElement>('[data-calendar-view]')
  let anchor = initialDay
  let view: CalendarView = 'month'
  jump.min = bounds.start
  jump.max = bounds.end

  function update(): DateRange {
    const window = calendarWindow(view, anchor)
    const range = {
      start: window.start < bounds.start ? bounds.start : window.start,
      end: window.end > bounds.end ? bounds.end : window.end,
    }
    title.textContent = calendarHeading(view, anchor)
    periodLabel.textContent = formatPeriod([range.start, range.end])
    previous.disabled = window.start <= bounds.start
    next.disabled = window.end >= bounds.end
    previous.setAttribute('aria-label', `Zurück · ${viewNames[view]}`)
    next.setAttribute('aria-label', `Weiter · ${viewNames[view]}`)
    const today = swissToday()
    todayButton.disabled = today < bounds.start || today > bounds.end
    jump.value = anchor
    for (const mode of modes) mode.setAttribute('aria-pressed', String(mode.dataset.calendarView === view))
    return range
  }

  function move(day: string, focus = false): void {
    anchor = day < bounds.start ? bounds.start : day > bounds.end ? bounds.end : day
    onChange(update(), focus ? anchor : undefined)
  }

  function step(direction: 'previous' | 'next'): void {
    const window = calendarWindow(view, anchor)
    const adjacent = direction === 'previous'
      ? calendarWindow(view, shiftDay(window.start, -1)).start
      : shiftDay(window.end, 1)
    move(adjacent)
  }

  previous.addEventListener('click', () => step('previous'))
  next.addEventListener('click', () => step('next'))
  todayButton.addEventListener('click', () => move(swissToday(), true))
  jump.addEventListener('change', () => {
    if (parseIsoDay(jump.value) && jump.reportValidity()) move(jump.value, true)
  })
  for (const mode of modes) {
    mode.addEventListener('click', () => {
      const selected = mode.dataset.calendarView
      if ((selected === 'week' || selected === 'month' || selected === 'year') && selected !== view) {
        view = selected
        move(anchor, true)
      }
    })
  }

  update()
  return navigation
}
