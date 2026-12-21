import { OccupiedPlanningPeriod, VacationApprovalConflict } from '../../api/planning-client.ts'
import { isAbsenceCode } from '../../api/response.ts'
import { listCalendarDays } from '../../lib/calendar.ts'
import { absenceDisplay } from './models.ts'
import type { AbsenceCode, EmployeePlanning, PlanningData } from './models.ts'

const dateFormatter = new Intl.DateTimeFormat('de-CH', {
  timeZone: 'UTC', day: '2-digit', month: '2-digit', year: 'numeric',
})

export function createAbsencePeriodEditor(
  data: PlanningData,
  save: (employee: EmployeePlanning, days: readonly string[], code: AbsenceCode) => Promise<void>,
  approve: (employee: EmployeePlanning, days: readonly string[]) => Promise<void>,
) {
  const dialog = document.createElement('dialog')
  dialog.className = 'fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto rounded-xl border border-slate-200 bg-white p-5 shadow-xl backdrop:bg-slate-950/35'
  dialog.setAttribute('aria-labelledby', 'absence-period-title')
  dialog.innerHTML = `
    <form class="grid gap-4">
      <div>
        <h2 id="absence-period-title" class="text-lg font-semibold">Zeitraum erfassen</h2>
        <p class="period-description mt-1 text-sm text-slate-600"></p>
      </div>
      <label class="filter-field">
        Mitarbeiter
        <select name="employee" required><option value="">Mitarbeiter auswählen</option></select>
      </label>
      <div class="grid gap-3 min-[420px]:grid-cols-2">
        <label class="filter-field min-w-0 [&>input]:w-full">
          Von
          <input name="start" type="date" required>
        </label>
        <label class="filter-field min-w-0 [&>input]:w-full">
          Bis
          <input name="end" type="date" required>
        </label>
      </div>
      <label class="period-code filter-field">
        Abwesenheitsart
        <select name="code" required><option value="">Kürzel auswählen</option></select>
      </label>
      <p class="period-feedback text-sm text-slate-700 empty:hidden" role="status"></p>
      <div class="flex flex-wrap justify-end gap-2">
        <button type="button" class="period-cancel rounded-md border border-slate-300 px-3 py-2 text-sm font-semibold hover:bg-slate-100 disabled:opacity-60">Abbrechen</button>
        <button type="submit" class="rounded-md bg-[#26568b] px-3 py-2 text-sm font-semibold text-white hover:bg-[#1c4674] disabled:opacity-60">Zeitraum speichern</button>
      </div>
    </form>
  `
  const form = dialog.querySelector('form')!
  const title = form.querySelector<HTMLElement>('#absence-period-title')!
  const description = form.querySelector<HTMLElement>('.period-description')!
  const employee = form.querySelector<HTMLSelectElement>('[name="employee"]')!
  const start = form.querySelector<HTMLInputElement>('[name="start"]')!
  const end = form.querySelector<HTMLInputElement>('[name="end"]')!
  const code = form.querySelector<HTMLSelectElement>('[name="code"]')!
  const codeField = form.querySelector<HTMLElement>('.period-code')!
  const feedback = form.querySelector<HTMLElement>('.period-feedback')!
  const cancel = form.querySelector<HTMLButtonElement>('.period-cancel')!
  const submit = form.querySelector<HTMLButtonElement>('[type="submit"]')!
  let saving = false
  let approvalDay: string | undefined

  for (const person of data.employees.filter((employee) => employee.editable)) {
    employee.add(new Option(
      `${person.last_name} ${person.first_name} · ${person.employee_number}`, person.employee_number,
    ))
  }
  for (const [value, { label }] of Object.entries(absenceDisplay)) {
    code.add(new Option(`${value} · ${label}`, value))
  }

  function open(employeeNumber?: string, dayToApprove?: string): void {
    form.reset()
    approvalDay = dayToApprove
    const isApproval = dayToApprove !== undefined
    title.textContent = isApproval ? 'Ferien genehmigen' : 'Zeitraum erfassen'
    description.textContent = isApproval
      ? 'Wähle die provisorischen Ferientage für die Genehmigung. Die Kalendertage bleiben gleich.'
      : 'Der Zeitraum umfasst alle Kalendertage, einschliesslich Wochenenden.'
    employee.value = employeeNumber ?? ''
    employee.disabled = isApproval
    code.disabled = isApproval
    codeField.hidden = isApproval
    start.min = isApproval ? (data.days[0] ?? data.calendar_start) : data.calendar_start
    start.max = dayToApprove ?? data.calendar_end
    end.min = dayToApprove ?? data.calendar_start
    end.max = isApproval ? (data.days.at(-1) ?? data.calendar_end) : data.calendar_end
    if (dayToApprove) start.value = end.value = dayToApprove
    submit.textContent = isApproval ? 'Ferien genehmigen' : 'Zeitraum speichern'
    feedback.textContent = ''
    dialog.showModal()
    if (employeeNumber) start.focus()
  }

  start.addEventListener('change', () => {
    end.min = approvalDay ?? (start.value || data.calendar_start)
    if (!end.value) end.value = start.value
  })
  cancel.addEventListener('click', () => dialog.close())
  dialog.addEventListener('cancel', (event) => {
    if (saving) event.preventDefault()
  })

  async function submitPeriod(): Promise<void> {
    if (saving) return
    const selectedEmployee = data.employees.find((person) => person.employee_number === employee.value)
    const isApproval = approvalDay !== undefined
    const selectedCode = isApproval ? 'F' : code.value
    const days = isApproval
      ? data.days.filter((day) => start.value <= day && day <= end.value)
      : listCalendarDays(start.value, end.value)
    if (!selectedEmployee || !isAbsenceCode(selectedCode) || days[0] !== start.value || days.at(-1) !== end.value) {
      feedback.textContent = 'Wähle einen Mitarbeiter, ein Kürzel und einen gültigen Zeitraum.'
      return
    }

    if (isApproval && days.some((day) => selectedEmployee.absences[day] !== 'PF')) {
      feedback.textContent = 'Der gewählte Zeitraum muss ausschliesslich provisorische Ferientage (PF) enthalten.'
      return
    }

    saving = true
    submit.disabled = true
    cancel.disabled = true
    feedback.textContent = 'Wird gespeichert …'
    try {
      if (isApproval) await approve(selectedEmployee, days)
      else await save(selectedEmployee, days, selectedCode)
      dialog.close()
    } catch (error) {
      if (error instanceof OccupiedPlanningPeriod) {
        feedback.textContent = `Bereits belegt: ${formatDays(error.days)}. Es wurde kein Tag gespeichert.`
      } else if (error instanceof VacationApprovalConflict) {
        feedback.textContent = `Nicht mehr provisorisch oder inzwischen geändert: ${formatDays(error.days)}. Es wurde kein Tag genehmigt. Lade die Planung neu.`
      } else {
        feedback.textContent = 'Der Zeitraum konnte nicht bestätigt werden. Prüfe die Verbindung und lade die Planung neu.'
      }
    } finally {
      saving = false
      submit.disabled = false
      cancel.disabled = false
    }
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault()
    void submitPeriod()
  })

  return { dialog, open }
}

function formatDays(days: readonly string[]): string {
  return days.map((day) => dateFormatter.format(new Date(`${day}T00:00:00Z`))).join(', ')
}
