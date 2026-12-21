import type { CapacityReport, CapacityTotals, DailyCapacity } from '../../api/capacity-client.ts'
import { formatPeriod } from '../../lib/calendar.ts'

const number = new Intl.NumberFormat('de-CH', { maximumFractionDigits: 1 })
const percent = new Intl.NumberFormat('de-CH', { style: 'percent', maximumFractionDigits: 0 })
const dateLabel = new Intl.DateTimeFormat('de-CH', { weekday: 'short', day: '2-digit', month: '2-digit', timeZone: 'UTC' })

export type CapacityView = 'day' | 'week'

export function createCapacitySummary(report: CapacityReport): HTMLElement {
  const { totals } = report
  const availableShare = totals.scheduled_person_days
    ? `${percent.format(totals.available_person_days / totals.scheduled_person_days)} vom Soll`
    : 'Kein Soll im Zeitraum'
  const metrics = [
    { title: 'Soll-Personentage', value: totals.scheduled_person_days, detail: 'Geplante Arbeitstage im Zeitraum' },
    { title: 'Verfügbare Personentage', value: totals.available_person_days, detail: availableShare },
    { title: 'Provisorische Ferien', value: totals.provisional_days, detail: 'Personentage mit PF' },
    { title: 'Genehmigte Ferien', value: totals.approved_vacation_days, detail: 'Personentage mit F und HF' },
  ]
  const section = document.createElement('section')
  section.className = 'grid min-w-0 grid-cols-2 gap-3 lg:grid-cols-4'
  section.setAttribute('aria-label', 'Kapazität im gewählten Zeitraum')
  for (const { title, value, detail } of metrics) {
    const card = document.createElement('div')
    card.className = 'min-w-0 rounded-lg border border-slate-200 bg-white p-3 shadow-xs sm:p-4'
    const heading = document.createElement('h2')
    heading.className = 'text-xs font-semibold text-slate-600 sm:text-sm'
    heading.textContent = title
    const total = document.createElement('p')
    total.className = 'mt-1 text-2xl font-semibold tracking-tight text-[#18385f] tabular-nums sm:text-3xl'
    total.textContent = number.format(value)
    const description = document.createElement('p')
    description.className = 'mt-1 text-xs text-slate-600'
    description.textContent = detail
    card.append(heading, total, description)
    section.append(card)
  }
  return section
}

function availabilityMeter(row: HTMLTableRowElement, data: CapacityTotals): void {
  const cell = row.insertCell()
  if (data.scheduled_person_days === 0) {
    cell.textContent = 'Kein Soll'
    cell.className = 'text-xs text-slate-500'
    return
  }
  const share = data.available_person_days / data.scheduled_person_days
  const track = document.createElement('span')
  track.className = 'block h-1.5 min-w-12 grow overflow-hidden rounded-full bg-slate-200'
  track.setAttribute('aria-hidden', 'true')
  const fill = document.createElement('span')
  fill.className = 'block h-full rounded-full bg-[#3269a8]'
  fill.style.width = `${share * 100}%`
  track.append(fill)
  const value = document.createElement('span')
  value.className = 'w-10 shrink-0 text-right text-xs font-semibold text-slate-700'
  value.textContent = percent.format(share)
  const meter = document.createElement('span')
  meter.className = 'flex items-center gap-2'
  meter.append(track, value)
  cell.append(meter)
}

function formatDay(day: DailyCapacity): HTMLElement {
  const label = document.createElement('div')
  const time = document.createElement('time')
  time.dateTime = day.day
  time.textContent = dateLabel.format(new Date(`${day.day}T00:00:00Z`))
  label.append(time)
  const noteText = day.holiday_locations.length > 0
    ? `Demo-Feiertag · ${day.holiday_locations.join(', ')}`
    : day.weekend ? 'Wochenende' : ''
  if (noteText) {
    const note = document.createElement('div')
    note.className = 'text-xs font-normal text-slate-500'
    note.textContent = noteText
    label.append(note)
  }
  return label
}

export function renderCapacityTable(
  section: HTMLElement, report: CapacityReport, view: CapacityView, onViewChange: (view: CapacityView) => void,
): void {
  const daily = view === 'day'
  section.className = 'min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xs'
  section.innerHTML = `
    <div class="flex flex-wrap items-center justify-between gap-3 p-4">
      <h2 class="text-sm font-semibold text-slate-900">Kapazität im Zeitverlauf</h2>
      <div class="flex gap-1 rounded-md bg-slate-100 p-1" role="group" aria-label="Zusammenfassung">
        <button type="button" data-capacity-view="day" class="rounded px-3 py-1.5 text-xs font-semibold text-slate-700 aria-pressed:bg-white aria-pressed:text-blue-900 aria-pressed:shadow-xs" aria-pressed="${daily}">Tage</button>
        <button type="button" data-capacity-view="week" class="rounded px-3 py-1.5 text-xs font-semibold text-slate-700 aria-pressed:bg-white aria-pressed:text-blue-900 aria-pressed:shadow-xs" aria-pressed="${!daily}">ISO-Wochen</button>
      </div>
    </div>
    <div class="max-h-[min(34rem,60dvh)] overflow-auto border-t border-slate-200 focus-visible:outline-offset-[-2px]" tabindex="0" role="region" aria-label="Kapazitätstabelle">
      <table class="w-full min-w-[47rem] border-separate border-spacing-0 text-left text-sm tabular-nums [&_td]:border-b [&_td]:border-slate-100 [&_td]:px-3 [&_td]:py-2.5 [&_th]:px-3 [&_th]:py-2.5">
        <caption class="sr-only">Kapazitätsauswertung in ${daily ? 'Tagen' : 'ISO-Kalenderwochen'}</caption>
        <thead class="sticky top-0 bg-[#eaf0f7] text-xs text-slate-700">
          <tr>
            <th scope="col">${daily ? 'Datum' : 'Kalenderwoche'}</th>
            ${daily ? '<th scope="col">Verfügbare Personen</th>' : ''}
            <th scope="col">Soll-Personentage</th>
            <th scope="col">Verfügbare Personentage</th>
            <th scope="col">Provisorische Ferien</th>
            <th scope="col">Genehmigte Ferien</th>
            <th scope="col">Anteil verfügbar</th>
          </tr>
        </thead>
        <tbody class="text-slate-700"></tbody>
      </table>
    </div>
  `

  const body = section.querySelector('tbody')!
  const rows = daily ? report.days : report.weeks
  for (const item of rows) {
    const row = body.insertRow()
    row.className = item.scheduled_person_days === 0 ? 'bg-slate-50 text-slate-600' : 'even:bg-slate-50/70'
    const label = document.createElement('th')
    label.scope = 'row'
    label.className = 'border-b border-slate-100 text-left font-medium'
    if ('day' in item) {
      label.append(formatDay(item))
      row.dataset.date = item.day
    } else {
      label.textContent = `KW ${item.iso_week} · ${item.iso_year}`
      const range = document.createElement('div')
      range.className = 'text-xs font-normal text-slate-600'
      range.textContent = formatPeriod([item.start_day, item.end_day])
      label.append(range)
    }
    row.append(label)
    if ('available_people' in item) row.insertCell().textContent = number.format(item.available_people)
    for (const value of [
      item.scheduled_person_days, item.available_person_days, item.provisional_days, item.approved_vacation_days,
    ]) row.insertCell().textContent = number.format(value)
    availabilityMeter(row, item)
  }

  for (const button of section.querySelectorAll<HTMLButtonElement>('[data-capacity-view]')) {
    button.addEventListener('click', () => {
      const next = button.dataset.capacityView === 'week' ? 'week' : 'day'
      if (next === view) return
      onViewChange(next)
      section.querySelector<HTMLButtonElement>(`[data-capacity-view="${next}"]`)?.focus()
    })
  }
}
