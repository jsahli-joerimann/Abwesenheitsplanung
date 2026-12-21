import { fetchHistory } from '../../api/history-client.ts'
import type { HistoryEvent } from '../../api/history-client.ts'
import { createAbsenceMarker } from '../../ui/absence-marker.ts'
import { createStatus } from '../../ui/status.ts'

const timestampFormatter = new Intl.DateTimeFormat('de-CH', {
  timeZone: 'Europe/Zurich', dateStyle: 'short', timeStyle: 'medium',
})
const dayFormatter = new Intl.DateTimeFormat('de-CH', {
  timeZone: 'UTC', day: '2-digit', month: '2-digit', year: 'numeric',
})
const actions = { created: 'Erfasst', changed: 'Geändert', deleted: 'Gelöscht' } as const
const sources = { local_demo: 'Lokale Demo', manual: 'Manuell', excel_import: 'Excel-Import' } as const

function time(value: string, label: string): HTMLTimeElement {
  const element = document.createElement('time')
  element.dateTime = value
  element.textContent = label
  return element
}

function appendRows(body: HTMLTableSectionElement, events: readonly HistoryEvent[]): void {
  for (const event of events) {
    const row = body.insertRow()
    row.className = 'border-t border-slate-200 even:bg-slate-50'
    const timestamp = time(event.recorded_at, timestampFormatter.format(new Date(event.recorded_at)))
    row.insertCell().append(timestamp)

    const employee = row.insertCell()
    if (event.employee_name) {
      const name = document.createElement('span')
      name.className = 'font-medium text-slate-900'
      name.textContent = event.employee_name
      employee.append(name)
    }
    const number = document.createElement('span')
    number.className = 'block text-xs text-slate-600'
    number.textContent = `MA-Nr. ${event.employee_number}`
    employee.append(number)
    row.insertCell().append(time(event.day, dayFormatter.format(new Date(`${event.day}T00:00:00Z`))))
    row.insertCell().textContent = actions[event.action]
    for (const code of [event.previous_code, event.new_code]) {
      const cell = row.insertCell()
      if (code) {
        const label = createAbsenceMarker(code)
        label.classList.add('legend-marker')
        cell.append(label)
      } else {
        cell.textContent = 'Leer'
        cell.className = 'text-slate-500'
      }
    }
    row.insertCell().textContent = event.actor_name ?? sources[event.source]
  }
}

function renderEvents(root: HTMLElement, events: HistoryEvent[], initialCursor: number | null): void {
  const section = document.createElement('section')
  section.className = 'min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xs'
  section.innerHTML = `
    <div class="overflow-x-auto focus-visible:outline-offset-[-2px]" tabindex="0" role="region" aria-label="Änderungstabelle">
      <table class="min-w-[46rem] w-full text-left text-sm tabular-nums [&_td]:px-4 [&_td]:py-2.5 [&_th]:px-4 [&_th]:py-3">
        <caption class="sr-only">Änderungen an Abwesenheiten, neueste zuerst</caption>
        <thead class="bg-[#eaf0f7] text-xs font-semibold text-slate-700">
          <tr>
            <th scope="col">Zeitpunkt</th>
            <th scope="col">Mitarbeitende</th>
            <th scope="col">Abwesenheitstag</th>
            <th scope="col">Aktion</th>
            <th scope="col">Vorher</th>
            <th scope="col">Nachher</th>
            <th scope="col">Benutzer / Quelle</th>
          </tr>
        </thead>
        <tbody class="text-slate-700"></tbody>
      </table>
    </div>
    <div class="history-more flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 p-3">
      <p class="text-sm text-slate-600 empty:hidden" role="status"></p>
      <button type="button" class="ml-auto rounded-md border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-60">
        Ältere Änderungen laden
      </button>
    </div>
  `
  const body = section.querySelector('tbody')!
  const more = section.querySelector<HTMLElement>('.history-more')!
  const button = more.querySelector<HTMLButtonElement>('button')!
  const feedback = more.querySelector<HTMLElement>('[role="status"]')!
  let cursor = initialCursor
  more.hidden = cursor === null
  appendRows(body, events)
  root.replaceChildren(section)

  async function loadMore(): Promise<void> {
    if (cursor === null || button.disabled) return
    button.disabled = true
    feedback.textContent = 'Ältere Änderungen werden geladen …'
    try {
      const page = await fetchHistory(cursor)
      appendRows(body, page.events)
      cursor = page.nextBefore
      feedback.textContent = cursor === null ? 'Alle Änderungen sind geladen.' : `${page.events.length} weitere Änderungen geladen.`
      button.hidden = cursor === null
      if (button.hidden) {
        feedback.tabIndex = -1
        feedback.focus({ preventScroll: true })
      }
    } catch {
      feedback.textContent = 'Ältere Änderungen konnten nicht geladen werden.'
    } finally {
      button.disabled = false
    }
  }

  button.addEventListener('click', () => void loadMore())
}

export function mountHistory(root: HTMLElement): void {
  async function load(): Promise<void> {
    root.replaceChildren(createStatus('Historie wird geladen', 'Die protokollierten Änderungen werden abgerufen.'))
    try {
      const page = await fetchHistory()
      if (page.events.length === 0) {
        root.replaceChildren(createStatus('Noch keine Änderungen', 'Erfasse, bearbeite oder lösche einen Eintrag in der Planung.'))
        return
      }
      renderEvents(root, page.events, page.nextBefore)
    } catch {
      root.replaceChildren(createStatus('Historie konnte nicht geladen werden', 'Prüfe, ob das lokale Backend läuft, und versuche es erneut.', load))
    }
  }

  void load()
}
