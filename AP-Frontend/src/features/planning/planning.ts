import {
  approveVacation, changeAbsencePeriod, deleteAbsence, fetchPlanning,
  InvalidPlanningResponse, saveAbsence, saveAbsencePeriod,
} from '../../api/planning-client.ts'
import { swissToday } from '../../lib/calendar.ts'
import type { DateRange } from '../../lib/calendar.ts'
import { createAbsenceLegend } from '../../ui/absence-marker.ts'
import { createStatus } from '../../ui/status.ts'
import { createAbsenceBatchEditor } from './absence-batch-editor.ts'
import { createAbsencePeriodEditor } from './absence-period-editor.ts'
import { createCalendarNavigation } from './calendar-navigation.ts'
import { createMatrix } from './matrix.ts'
import { baseAbsenceRevision } from './models.ts'
import type { AbsenceCode, EmployeePlanning } from './models.ts'
import { filterEmployees } from './state.ts'
import type { PlanningFilters, PlanningState } from './state.ts'
import { createToolbar } from './toolbar.ts'

export function mountPlanning(root: HTMLElement): void {
  const content = document.createElement('div')
  content.className = 'grid min-w-0 gap-4 [&>[hidden]]:hidden'
  root.replaceChildren(content)
  let state: PlanningState = { kind: 'loading' }
  let filters: PlanningFilters = { location: '', company: '', department: '', search: '' }
  let navigation: HTMLElement | undefined
  let requestedRange: DateRange | undefined
  let requestedFocus: string | undefined
  let request: AbortController | undefined
  const writes = new Set<Promise<unknown>>()

  async function trackWrite<T>(write: Promise<T>): Promise<T> {
    writes.add(write)
    try {
      return await write
    } finally {
      writes.delete(write)
    }
  }

  function render(focusDay?: string): void {
    if (state.kind === 'loading') {
      content.replaceChildren(createStatus('Planung wird geladen', 'Die Planungsdaten werden vom Backend abgerufen.'))
      return
    }
    if (state.kind === 'error') {
      const status = state.invalid
        ? createStatus('Ungültige API-Antwort', 'Das Backend hat Planungsdaten in einem unerwarteten Format geliefert.', load)
        : createStatus('Planung konnte nicht geladen werden', 'Prüfe, ob das lokale Backend läuft, und versuche es erneut.', load)
      content.replaceChildren(status)
      return
    }

    const { data } = state
    const daysInView = new Set(data.days)
    if (data.employees.length === 0) {
      const { toolbar, updateCount } = createToolbar(data, filters, () => {})
      for (const control of toolbar.querySelectorAll<HTMLInputElement | HTMLSelectElement>('input, select')) {
        control.disabled = true
      }
      updateCount(0)
      content.replaceChildren(toolbar, createStatus('Keine Planungsdaten vorhanden', 'Das Backend hat keine Mitarbeitenden für diese Ansicht geliefert.'))
      return
    }

    const panel = document.createElement('section')
    panel.className = 'overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xs'
    panel.setAttribute('aria-label', 'Planungsmatrix')
    const matrix = createMatrix(data.days, data.site_absences, async (employee, day, code, revision) => {
      if (code === null) {
        await trackWrite(deleteAbsence(employee.employee_number, day, revision ?? baseAbsenceRevision))
        delete employee.absences[day]
        delete employee.manual_absence_revisions[day]
        return
      }
      const savedRevision = await trackWrite(saveAbsence(employee.employee_number, day, code, revision))
      if (savedRevision > baseAbsenceRevision) employee.manual_absence_revisions[day] = savedRevision
      employee.absences[day] = code
    }, (employee, day) => {
      periodStatus.textContent = ''
      period.open(employee.employee_number, day)
    })
    const periodStatus = document.createElement('p')
    periodStatus.className = 'rounded-md border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-900 empty:hidden'
    periodStatus.setAttribute('role', 'status')
    const period = createAbsencePeriodEditor(data, async (employee, days, code) => {
      const entries = await trackWrite(saveAbsencePeriod(employee.employee_number, days, code))
      applyPeriodUpdate(employee, entries, code)
      periodStatus.textContent = entries.length === 1
        ? `Ein Tag für ${employee.first_name} ${employee.last_name} erfasst.`
        : `${entries.length} Tage für ${employee.first_name} ${employee.last_name} erfasst.`
    }, async (employee, days) => {
      const entries = await trackWrite(approveVacation(employee, days))
      applyPeriodUpdate(employee, entries, 'F')
      periodStatus.textContent = entries.length === 1
        ? `Ein Ferientag für ${employee.first_name} ${employee.last_name} genehmigt.`
        : `${entries.length} Ferientage für ${employee.first_name} ${employee.last_name} genehmigt.`
    })
    const empty = createStatus('Keine Treffer', 'Passe die Filter oder den Suchbegriff an.')
    const availabilityNote = document.createElement('p')
    availabilityNote.className = 'border-t border-slate-200 px-4 py-2 text-xs text-slate-600'
    availabilityNote.textContent = 'Ausserhalb deines Verantwortungsbereichs bedeutet – nicht verfügbar und ½ teilweise verfügbar.'
    const siteNote = document.createElement('p')
    siteNote.className = availabilityNote.className
    siteNote.textContent = '* Standortweiter Eintrag'
    siteNote.hidden = !Object.keys(data.site_absences).length
    let visibleEmployees = data.employees
    const batch = createAbsenceBatchEditor(data, async (employee, days, code) => {
      const entries = await trackWrite(changeAbsencePeriod(employee.employee_number, days, code))
      applyPeriodUpdate(employee, entries, code)
      const count = entries.length === 1 ? '1 Eintrag' : `${entries.length} Einträge`
      periodStatus.textContent = `${count} für ${employee.first_name} ${employee.last_name} ${code === null ? 'gelöscht' : 'geändert'}.`
    })
    const periodActions = {
      create: () => {
        periodStatus.textContent = ''
        period.open(singleEditableEmployee())
      },
      edit: () => {
        periodStatus.textContent = ''
        batch.open(singleEditableEmployee())
      },
    }
    const { toolbar, updateCount, selectedFilters } = createToolbar(
      data, filters, updateFilters, data.employees.some((employee) => employee.editable) ? periodActions : undefined,
    )
    panel.append(matrix.viewport, matrix.editor, createAbsenceLegend(), siteNote, availabilityNote, matrix.status)
    content.replaceChildren(toolbar, periodStatus, panel, empty, period.dialog, batch.dialog)
    updateFilters(selectedFilters)
    if (focusDay) matrix.scrollToDay(focusDay)

    function singleEditableEmployee(): string | undefined {
      return visibleEmployees.length === 1 && visibleEmployees[0].editable ? visibleEmployees[0].employee_number : undefined
    }

    function applyPeriodUpdate(
      employee: EmployeePlanning, entries: readonly { day: string; revision: number }[], code: AbsenceCode | null,
    ): void {
      for (const { day, revision } of entries) {
        if (!daysInView.has(day)) continue
        if (code === null) {
          delete employee.absences[day]
          delete employee.manual_absence_revisions[day]
        } else {
          employee.absences[day] = code
          employee.manual_absence_revisions[day] = revision
        }
      }
      if (state.kind === 'ready') updateResults(state.filters)
    }

    function updateResults(filters: PlanningFilters): void {
      visibleEmployees = filterEmployees(data.employees, filters)
      updateCount(visibleEmployees.length)
      matrix.updateEmployees(visibleEmployees)
      availabilityNote.hidden = !visibleEmployees.some((employee) => !employee.editable)
      panel.hidden = visibleEmployees.length === 0
      empty.hidden = visibleEmployees.length > 0
    }

    function updateFilters(next: PlanningFilters): void {
      if (state.kind !== 'ready') return
      filters = next
      state = { ...state, filters }
      updateResults(filters)
    }
  }

  async function load(): Promise<void> {
    request?.abort()
    const current = new AbortController()
    request = current
    const range = requestedRange
    const focus = requestedFocus
    state = { kind: 'loading' }
    render()
    try {
      await Promise.allSettled(writes)
      if (current.signal.aborted) return
      const data = await fetchPlanning(range, current.signal)
      if (current.signal.aborted) return
      state = { kind: 'ready', data, filters }
      if (!navigation) {
        const today = swissToday()
        const initialDay = data.days.includes(today) ? today : (data.days[0] ?? data.calendar_start)
        navigation = createCalendarNavigation({ start: data.calendar_start, end: data.calendar_end }, initialDay, (next, day) => {
          requestedRange = next
          requestedFocus = day
          void load()
        })
        root.prepend(navigation)
      }
    } catch (error) {
      if (current.signal.aborted) return
      state = { kind: 'error', invalid: error instanceof InvalidPlanningResponse }
    }
    render(focus)
  }

  void load()
}
