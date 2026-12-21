import { isRecord } from '../../api/response.ts'
import { apiFetch } from '../../api/session.ts'
import { setFilterOptions } from '../../ui/filter-select.ts'
import { createStatus } from '../../ui/status.ts'

const fields = {
  employees: ['employee_number', 'first_name', 'last_name', 'location_code', 'department_name', 'department_code'],
  days: ['employee_number', 'location_code', 'date', 'absence_code', 'duration', 'approval_status', 'review_status'],
  unresolved: ['source_location', 'date', 'absence_code', 'source_mark', 'source_sheet', 'source_cell'],
} as const

type View = keyof typeof fields
type MasterData = { [K in View]: Record<(typeof fields)[K][number], string>[] }

const titles = { employees: 'Mitarbeitende', days: 'Abwesenheitstage', unresolved: 'Ohne Personenzuordnung' }
const headings = {
  employees: ['MA-Nr.', 'Name', 'Standort', 'Abteilung', ''],
  days: ['Datum', 'MA-Nr.', 'Name', 'Standort', 'Kürzel', 'Dauer', 'Genehmigungsstatus', 'Quellstatus'],
  unresolved: ['Datum', 'Standort', 'Kürzel', 'Markierung', 'Tabellenblatt', 'Zelle'],
}
const pageSize = 50

function isMasterData(value: unknown): value is MasterData {
  return isRecord(value) && (Object.keys(fields) as View[]).every((view) => {
    const rows = value[view]
    return Array.isArray(rows) && rows.every((row: unknown) =>
      isRecord(row) && fields[view].every((field) => typeof row[field] === 'string'))
  })
}

export function mountMasterPreview(root: HTMLElement): void {
  async function load(): Promise<void> {
    root.replaceChildren(createStatus('Masterbestand wird geladen', 'Die lokalen CSV-Dateien werden gelesen.'))
    try {
      const response = await apiFetch('/api/planning/master-preview')
      if (!response.ok) throw new Error('Master view unavailable')
      const data: unknown = await response.json()
      if (!isMasterData(data)) throw new Error('Invalid master view')
      renderMaster(root, data)
    } catch {
      root.replaceChildren(createStatus('Masterbestand konnte nicht geladen werden', 'Prüfe die lokalen CSV-Dateien und lade die Ansicht erneut.', load))
    }
  }
  void load()
}

function renderMaster(root: HTMLElement, data: MasterData): void {
  root.innerHTML = `
    <section class="grid gap-4 rounded-lg border border-slate-200 bg-white p-4">
      <p class="text-sm text-slate-700">Lokale CSV-Ansicht mit den ursprünglichen Kürzeln und Statusangaben.</p>
      <div class="flex flex-wrap gap-2" role="group" aria-label="Masterdaten auswählen"></div>
      <div class="flex flex-wrap items-end gap-3">
        <label class="filter-field">Suche<input type="search" placeholder="Name, MA-Nr., Datum oder Kürzel" autocomplete="off"></label>
        <label class="filter-field">Standort<select><option value="">Alle Standorte</option></select></label>
      </div>
      <div class="overflow-x-auto" role="region" aria-label="Masterdaten" tabindex="0">
        <table class="w-full min-w-max border-collapse text-left text-sm [&_td]:px-3 [&_td]:py-2 [&_th]:px-3 [&_th]:py-2">
          <thead class="bg-brand-soft text-brand-ink"><tr></tr></thead><tbody></tbody>
        </table>
      </div>
      <div class="flex flex-wrap items-center justify-between gap-3">
        <p role="status" class="text-sm text-slate-600"></p>
        <div class="flex gap-2">
          <button type="button" data-step="-1" class="rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-40">Zurück</button>
          <button type="button" data-step="1" class="rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-40">Weiter</button>
        </div>
      </div>
    </section>`
  const views = root.querySelector<HTMLElement>('[role="group"]')!
  const site = root.querySelector<HTMLSelectElement>('select')!
  const search = root.querySelector<HTMLInputElement>('input')!
  const head = root.querySelector<HTMLTableRowElement>('thead tr')!
  const body = root.querySelector<HTMLTableSectionElement>('tbody')!
  const count = root.querySelector<HTMLElement>('[role="status"]')!
  const previous = root.querySelector<HTMLButtonElement>('[data-step="-1"]')!
  const next = root.querySelector<HTMLButtonElement>('[data-step="1"]')!
  const people = new Map(data.employees.map((row) => [row.employee_number, `${row.last_name}, ${row.first_name}`]))
  const buttons = new Map<View, HTMLButtonElement>()
  let view: View = 'employees'
  let page = 0
  let exactEmployee: string | undefined
  const rows = {
    employees: data.employees.map((row) => ({ site: row.location_code, number: row.employee_number,
      cells: [row.employee_number, people.get(row.employee_number) ?? '', row.location_code,
        row.department_name || row.department_code] })),
    days: data.days.map((row) => ({ site: row.location_code, number: row.employee_number,
      cells: [row.date, row.employee_number, people.get(row.employee_number) ?? '', row.location_code, row.absence_code,
        row.duration, row.approval_status, row.review_status] })),
    unresolved: data.unresolved.map((row) => ({ site: row.source_location, number: '',
      cells: [row.date, row.source_location, row.absence_code, row.source_mark, row.source_sheet, row.source_cell] })),
  }

  function paint(): void {
    const query = search.value.trim().toLocaleLowerCase('de-CH')
    const matches = rows[view].filter((row) => (!site.value || row.site === site.value) &&
      (exactEmployee ? row.number === exactEmployee : row.cells.join(' ').toLocaleLowerCase('de-CH').includes(query)))
    head.replaceChildren(...headings[view].map((label) => {
      const cell = document.createElement('th')
      cell.scope = 'col'
      cell.textContent = label
      return cell
    }))
    body.replaceChildren()
    for (const entry of matches.slice(page * pageSize, (page + 1) * pageSize)) {
      const row = body.insertRow()
      row.className = 'border-t border-slate-200 even:bg-slate-50'
      for (const field of entry.cells) row.insertCell().textContent = field || '–'
      if (view === 'employees') {
        const link = document.createElement('button')
        link.type = 'button'
        link.className = 'text-brand-strong underline underline-offset-2'
        link.textContent = 'Abwesenheiten anzeigen'
        link.addEventListener('click', () => {
          site.value = ''
          search.value = entry.number
          exactEmployee = entry.number
          selectView('days')
          search.focus()
        })
        row.insertCell().append(link)
      }
    }
    const first = matches.length ? page * pageSize + 1 : 0
    count.textContent = matches.length ? `${first}–${Math.min((page + 1) * pageSize, matches.length)} von ${matches.length}` : 'Keine Treffer'
    previous.disabled = page === 0
    next.disabled = (page + 1) * pageSize >= matches.length
  }

  function selectView(selected: View): void {
    view = selected
    page = 0
    for (const [key, button] of buttons) button.setAttribute('aria-pressed', String(key === view))
    setFilterOptions(site, rows[view].map((row) => row.site).filter(Boolean))
    paint()
  }

  for (const key of Object.keys(fields) as View[]) {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'rounded-lg border border-slate-300 px-3 py-1.5 text-sm aria-pressed:border-brand aria-pressed:bg-brand aria-pressed:text-white'
    button.textContent = `${titles[key]} (${rows[key].length.toLocaleString('de-CH')})`
    button.addEventListener('click', () => { exactEmployee = undefined; selectView(key) })
    buttons.set(key, button)
    views.append(button)
  }
  search.addEventListener('input', () => { exactEmployee = undefined; page = 0; paint() })
  site.addEventListener('change', () => { page = 0; paint() })
  previous.addEventListener('click', () => { page--; paint() })
  next.addEventListener('click', () => { page++; paint() })
  selectView('employees')
}
