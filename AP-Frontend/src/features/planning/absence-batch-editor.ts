import { BatchAbsenceConflict, fetchPlanning } from '../../api/planning-client.ts'
import type { VersionedDay } from '../../api/planning-client.ts'
import { isAbsenceCode } from '../../api/response.ts'
import { formatPeriod } from '../../lib/calendar.ts'
import { createAbsenceMarker } from '../../ui/absence-marker.ts'
import { absenceDisplay, baseAbsenceRevision } from './models.ts'
import type { AbsenceCode, EmployeePlanning, PlanningData } from './models.ts'

interface PreviewDay extends VersionedDay {
  currentCode: AbsenceCode
}

interface BatchPreview {
  employee: EmployeePlanning
  entries: PreviewDay[]
  code: AbsenceCode | null
}

export function createAbsenceBatchEditor(
  data: PlanningData,
  save: (employee: EmployeePlanning, days: readonly VersionedDay[], code: AbsenceCode | null) => Promise<void>,
) {
  const dialog = document.createElement('dialog')
  dialog.className = 'fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-lg overflow-auto rounded-xl border border-slate-200 bg-white p-5 shadow-xl backdrop:bg-slate-950/35'
  dialog.setAttribute('aria-labelledby', 'absence-batch-title')
  dialog.innerHTML = `
    <h2 id="absence-batch-title" class="text-lg font-semibold">Zeitraum bearbeiten</h2>
    <p class="mt-1 text-sm text-slate-600">Wähle die Person und den Zeitraum. Freie Tage bleiben frei.</p>
    <form class="mt-4 grid gap-4">
      <label class="filter-field">
        Mitarbeiter
        <select name="batch_employee" required><option value="">Mitarbeiter auswählen</option></select>
      </label>
      <div class="grid gap-3 min-[420px]:grid-cols-2">
        <label class="filter-field min-w-0 [&>input]:w-full">
          Von
          <input name="batch_start" type="date" required>
        </label>
        <label class="filter-field min-w-0 [&>input]:w-full">
          Bis
          <input name="batch_end" type="date" required>
        </label>
      </div>
      <label class="filter-field">
        Aktion
        <select name="batch_action">
          <option value="change">Kürzel ändern</option>
          <option value="delete">Einträge löschen</option>
        </select>
      </label>
      <label class="filter-field batch-code">
        Neues Kürzel
        <select name="batch_code" required><option value="">Kürzel auswählen</option></select>
      </label>
      <button type="submit" class="batch-preview-button justify-self-end rounded-md bg-[#26568b] px-3 py-2 text-sm font-semibold text-white hover:bg-[#1c4674] disabled:opacity-60">
        Vorschau anzeigen
      </button>
    </form>
    <section class="batch-preview mt-4" aria-label="Vorschau" hidden>
      <h3 class="batch-selection text-sm font-semibold text-slate-900" tabindex="-1"></h3>
      <p class="batch-skipped mt-1 text-xs text-slate-600 empty:hidden"></p>
      <div class="mt-3 max-h-[35dvh] overflow-auto rounded-md border border-slate-200" tabindex="0" role="region" aria-label="Betroffene Tage">
        <table class="w-full text-left text-sm [&_td]:px-3 [&_td]:py-2 [&_th]:px-3 [&_th]:py-2">
          <thead class="sticky top-0 bg-[#eaf0f7] text-xs text-slate-700">
            <tr><th scope="col">Datum</th><th scope="col">Vorher</th><th scope="col">Nachher</th></tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div class="mt-3 flex flex-wrap items-center justify-end gap-2">
        <button type="button" class="batch-reselect rounded-md border border-slate-300 px-3 py-2 text-sm font-semibold hover:bg-slate-100 disabled:opacity-60">Auswahl ändern</button>
        <button type="button" class="batch-confirm rounded-md px-3 py-2 text-sm font-semibold text-white disabled:opacity-60"></button>
      </div>
    </section>
    <p class="batch-feedback mt-3 text-sm text-slate-700 empty:hidden" role="status"></p>
    <div class="mt-3 flex justify-end border-t border-slate-200 pt-3">
      <button type="button" class="batch-cancel rounded-md border border-slate-300 px-3 py-2 text-sm font-semibold hover:bg-slate-100 disabled:opacity-60">Abbrechen</button>
    </div>
  `

  const form = dialog.querySelector('form')!
  const employee = form.querySelector<HTMLSelectElement>('[name="batch_employee"]')!
  const start = form.querySelector<HTMLInputElement>('[name="batch_start"]')!
  const end = form.querySelector<HTMLInputElement>('[name="batch_end"]')!
  const action = form.querySelector<HTMLSelectElement>('[name="batch_action"]')!
  const code = form.querySelector<HTMLSelectElement>('[name="batch_code"]')!
  const codeField = form.querySelector<HTMLElement>('.batch-code')!
  const previewButton = form.querySelector<HTMLButtonElement>('.batch-preview-button')!
  const previewSection = dialog.querySelector<HTMLElement>('.batch-preview')!
  const selectionLabel = dialog.querySelector<HTMLElement>('.batch-selection')!
  const skippedLabel = dialog.querySelector<HTMLElement>('.batch-skipped')!
  const rows = dialog.querySelector('tbody')!
  const reselect = dialog.querySelector<HTMLButtonElement>('.batch-reselect')!
  const confirm = dialog.querySelector<HTMLButtonElement>('.batch-confirm')!
  const feedback = dialog.querySelector<HTMLElement>('.batch-feedback')!
  const cancel = dialog.querySelector<HTMLButtonElement>('.batch-cancel')!
  let preview: BatchPreview | undefined
  let pending = false
  let stale = false

  start.min = data.calendar_start
  start.max = data.calendar_end
  end.max = data.calendar_end
  for (const person of data.employees.filter((employee) => employee.editable)) {
    employee.add(new Option(
      `${person.last_name} ${person.first_name} · ${person.employee_number}`, person.employee_number,
    ))
  }
  for (const [value, { label }] of Object.entries(absenceDisplay)) {
    code.add(new Option(`${value} · ${label}`, value))
  }

  function updateControls(): void {
    const deleting = action.value === 'delete'
    for (const control of [employee, start, end, action, previewButton, cancel, reselect]) control.disabled = pending
    codeField.hidden = deleting
    code.disabled = deleting || pending
    confirm.disabled = pending || stale
  }

  function resetPreview(): void {
    preview = undefined
    stale = false
    form.hidden = false
    previewSection.hidden = true
    feedback.textContent = ''
    updateControls()
  }

  function open(employeeNumber?: string): void {
    form.reset()
    employee.value = employeeNumber ?? ''
    end.min = data.calendar_start
    resetPreview()
    dialog.showModal()
    if (employeeNumber) start.focus()
  }

  function showPreview(result: BatchPreview, free: number, unchanged: number): void {
    const { entries, code: next } = result
    preview = result
    const { first_name, last_name } = result.employee
    selectionLabel.textContent = `${first_name} ${last_name} · ${entries.length === 1 ? '1 Eintrag' : `${entries.length} Einträge`}`
    const skipped = []
    if (free) skipped.push(free === 1 ? 'Ein freier Tag bleibt frei' : `${free} freie Tage bleiben frei`)
    if (unchanged) skipped.push(
      unchanged === 1 ? 'Ein Eintrag hat bereits das gewählte Kürzel' : `${unchanged} Einträge haben bereits das gewählte Kürzel`,
    )
    skippedLabel.textContent = skipped.length ? `${skipped.join('. ')}.` : ''
    rows.replaceChildren()
    for (const entry of entries) {
      const row = rows.insertRow()
      row.className = 'border-t border-slate-100 even:bg-slate-50'
      row.insertCell().textContent = formatPeriod([entry.day])
      for (const label of [entry.currentCode, next]) {
        const cell = row.insertCell()
        if (label === null) {
          cell.textContent = 'Leer'
        } else {
          const marker = createAbsenceMarker(label)
          marker.classList.add('legend-marker')
          cell.append(marker)
        }
      }
    }
    confirm.textContent = next === null ? 'Einträge löschen' : 'Änderungen speichern'
    confirm.classList.toggle('bg-red-700', next === null)
    confirm.classList.toggle('hover:bg-red-800', next === null)
    confirm.classList.toggle('bg-[#26568b]', next !== null)
    confirm.classList.toggle('hover:bg-[#1c4674]', next !== null)
    form.hidden = true
    previewSection.hidden = false
    feedback.textContent = ''
    selectionLabel.focus()
  }

  async function loadPreview(): Promise<void> {
    if (pending) return
    const selectedEmployee = data.employees.find((person) => person.employee_number === employee.value)
    const next = action.value === 'delete' ? null : code.value
    if (!selectedEmployee || (next !== null && !isAbsenceCode(next))) return

    pending = true
    updateControls()
    feedback.textContent = 'Vorschau wird geladen …'
    try {
      const current = await fetchPlanning({ start: start.value, end: end.value })
      const person = current.employees.find((employee) => employee.employee_number === selectedEmployee.employee_number)
      if (!person) throw new Error('Employee not in planning preview')
      const entries: PreviewDay[] = []
      let free = 0
      let unchanged = 0
      for (const day of current.days) {
        const currentCode = person.absences[day]
        if (currentCode === undefined) {
          free++
        } else if (currentCode === next) {
          unchanged++
        } else {
          entries.push({ day, currentCode, expected_revision: person.manual_absence_revisions[day] ?? baseAbsenceRevision })
        }
      }
      if (entries.length === 0) {
        feedback.textContent = unchanged
          ? 'Alle belegten Tage haben bereits das gewählte Kürzel.'
          : 'Für diese Person sind im Zeitraum keine Einträge vorhanden.'
        return
      }
      showPreview({ employee: selectedEmployee, entries, code: next }, free, unchanged)
    } catch {
      feedback.textContent = 'Die Vorschau konnte nicht geladen werden. Prüfe den Zeitraum und versuche es erneut.'
    } finally {
      pending = false
      updateControls()
    }
  }

  async function applyPreview(): Promise<void> {
    if (!preview || stale || pending) return
    pending = true
    updateControls()
    feedback.textContent = 'Wird gespeichert …'
    try {
      const { employee: person, entries, code: next } = preview
      await save(person, entries, next)
      dialog.close()
    } catch (error) {
      if (error instanceof BatchAbsenceConflict) {
        stale = true
        const dates = error.days.map((day) => formatPeriod([day])).join(', ')
        feedback.textContent = `Inzwischen geändert: ${dates}. Es wurde kein Eintrag geändert. Lade über «Auswahl ändern» eine neue Vorschau.`
      } else {
        feedback.textContent = 'Die Änderung konnte nicht bestätigt werden. Prüfe die Verbindung und lade die Vorschau erneut.'
        stale = true
      }
    } finally {
      pending = false
      updateControls()
    }
  }

  start.addEventListener('change', () => { end.min = start.value || data.calendar_start })
  action.addEventListener('change', updateControls)
  cancel.addEventListener('click', () => dialog.close())
  dialog.addEventListener('cancel', (event) => {
    if (pending) event.preventDefault()
  })
  reselect.addEventListener('click', () => {
    resetPreview()
    start.focus()
  })
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    void loadPreview()
  })
  confirm.addEventListener('click', () => void applyPreview())

  return { dialog, open }
}
