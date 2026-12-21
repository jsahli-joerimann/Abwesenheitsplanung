import { describeDays, groupDays } from '../../lib/calendar.ts'
import type { CalendarGroup } from '../../lib/calendar.ts'
import { createAbsenceMarker } from '../../ui/absence-marker.ts'
import { createAbsenceEditor } from './absence-editor.ts'
import { absenceDisplay, baseAbsenceRevision } from './models.ts'
import type { AbsenceCode, EmployeePlanning, PlanningData } from './models.ts'

const employeeColumns = [
  { key: 'employee_number', label: 'Personalnummer', style: 'employee-number' },
  { key: 'last_name', label: 'Nachname', style: 'last-name' },
  { key: 'first_name', label: 'Vorname', style: 'first-name' },
] as const

function appendGroupHeaders(row: HTMLTableRowElement, groups: CalendarGroup[]): string[] {
  return groups.flatMap((group, index) => {
    const cell = document.createElement('th')
    cell.id = `planning-${row.className}-${index}`
    cell.colSpan = group.length
    cell.className = 'calendar-group'
    cell.textContent = group.label
    row.append(cell)
    return Array<string>(group.length).fill(cell.id)
  })
}

export function createMatrix(
  isoDays: readonly string[],
  siteAbsences: PlanningData['site_absences'],
  save: (employee: EmployeePlanning, day: string, code: AbsenceCode | null, revision?: number) => Promise<void>,
  approve: (employee: EmployeePlanning, day: string) => void,
) {
  const days = describeDays(isoDays)
  const viewport = document.createElement('div')
  viewport.className = 'planning-viewport'
  viewport.tabIndex = 0
  viewport.setAttribute('role', 'region')
  viewport.setAttribute('aria-label', 'Abwesenheitskalender')
  const status = document.createElement('p')
  status.className = 'px-4 text-xs text-slate-700 empty:hidden'
  status.setAttribute('role', 'status')
  const editor = createAbsenceEditor(status)

  const table = document.createElement('table')
  table.className = 'planning-table'
  table.style.setProperty('--day-count', String(days.length))
  table.createCaption().textContent = 'Planungsmatrix nach Mitarbeitenden und Kalendertag'
  table.caption?.classList.add('sr-only')

  const employeeColumnGroup = document.createElement('colgroup')
  for (const { style } of employeeColumns) {
    const col = document.createElement('col')
    col.className = style
    employeeColumnGroup.append(col)
  }
  const dateColumnGroup = document.createElement('colgroup')
  const dateColumn = document.createElement('col')
  dateColumn.className = 'calendar-date'
  dateColumn.span = days.length
  dateColumnGroup.append(dateColumn)
  table.append(employeeColumnGroup, dateColumnGroup)

  const head = table.createTHead()
  const months = head.insertRow()
  months.className = 'calendar-months'
  const weeks = head.insertRow()
  weeks.className = 'calendar-weeks'
  const dates = head.insertRow()
  dates.className = 'calendar-days'
  const body = table.createTBody()

  const employeeGroupHeader = document.createElement('th')
  employeeGroupHeader.className = 'employee-group'
  employeeGroupHeader.scope = 'colgroup'
  employeeGroupHeader.colSpan = employeeColumns.length
  employeeGroupHeader.rowSpan = 2
  employeeGroupHeader.textContent = 'Mitarbeitende'
  months.append(employeeGroupHeader)

  for (const { key, label, style } of employeeColumns) {
    const cell = document.createElement('th')
    cell.id = `planning-column-${key}`
    cell.className = `employee-column ${style}`
    cell.scope = 'col'
    cell.textContent = label
    dates.append(cell)
  }

  const monthIds = appendGroupHeaders(months, groupDays(days, (day) => ({ key: day.month, label: day.month })))
  const weekIds = appendGroupHeaders(weeks, groupDays(days, (day) => day.week))
  const dateColumns = days.map((day, index) => {
    const cell = document.createElement('th')
    cell.id = `planning-day-${day.iso}`
    cell.scope = 'col'
    cell.setAttribute('headers', `${monthIds[index]} ${weekIds[index]}`)
    cell.setAttribute('aria-label', day.label)
    cell.title = day.label
    const classes = ['calendar-date']
    if (day.weekend) classes.push('weekend')
    if (day.today) {
      classes.push('today')
      cell.setAttribute('aria-current', 'date')
    }
    if (index > 0 && days[index - 1]?.week.key !== day.week.key) classes.push('week-start')
    cell.className = classes.join(' ')
    const weekday = document.createElement('span')
    weekday.className = 'weekday'
    weekday.textContent = day.weekday
    const number = document.createElement('span')
    number.className = 'day-number'
    number.textContent = String(day.number)
    cell.append(weekday, number)
    dates.append(cell)
    return {
      iso: day.iso,
      label: day.label,
      classes,
      headers: `${monthIds[index]} ${weekIds[index]} ${cell.id}`,
    }
  })

  function siteMarker(code: 'F' | 'FT'): HTMLElement {
    const marker = createAbsenceMarker(code)
    const label = `Standortweit: ${absenceDisplay[code].label}`
    marker.textContent = `${code}*`
    marker.title = label
    marker.setAttribute('aria-label', label)
    return marker
  }

  function renderAbsenceCell(
    cell: HTMLElement, employee: EmployeePlanning, iso: string, label: string,
  ): HTMLButtonElement {
    const code = employee.absences[iso]
    const siteCode = siteAbsences[employee.location]?.[iso]
    const revision = code ? (employee.manual_absence_revisions[iso] ?? baseAbsenceRevision) : undefined

    const trigger = document.createElement('button')
    const employeeName = `${employee.first_name} ${employee.last_name}`
    trigger.type = 'button'
    trigger.className = code || siteCode
      ? 'block w-full cursor-pointer rounded-sm hover:brightness-90'
      : 'add-absence'
    trigger.setAttribute('aria-haspopup', 'dialog')
    trigger.setAttribute('aria-expanded', 'false')
    trigger.setAttribute('aria-controls', editor.popup.id)
    const action = code ? `${code} bearbeiten` : 'Abwesenheit erfassen'
    const siteLabel = siteCode ? `, standortweit ${absenceDisplay[siteCode].label}` : ''
    trigger.setAttribute('aria-label', `${action} für ${employeeName}, ${label}${siteLabel}`)
    if (code) trigger.append(createAbsenceMarker(code))
    if (siteCode) trigger.append(siteMarker(siteCode))
    trigger.addEventListener('click', () => editor.open({
      trigger,
      employeeName,
      dayLabel: label,
      currentCode: code,
      approve: code === 'PF' ? () => approve(employee, iso) : undefined,
      save: async (selected) => {
        await save(employee, iso, selected, revision)
        const visibleCell = document.getElementById(cell.id)
        return visibleCell ? renderAbsenceCell(visibleCell, employee, iso, label) : null
      },
    }))
    cell.replaceChildren(trigger)
    return trigger
  }

  function renderAvailability(cell: HTMLElement, employee: EmployeePlanning, day: string): void {
    const partial = employee.partial_days.includes(day)
    const unavailable = employee.unavailable_days.includes(day)
    cell.title = partial ? 'Teilweise verfügbar' : unavailable ? 'Nicht verfügbar' : 'Verfügbar'
    if (!partial && !unavailable) return
    const marker = document.createElement('span')
    marker.className = 'block rounded-sm bg-slate-200 px-1 py-0.5 text-xs font-semibold text-slate-700'
    marker.setAttribute('aria-label', cell.title)
    marker.textContent = partial ? '½' : '–'
    cell.append(marker)
  }

  function updateEmployees(employees: readonly EmployeePlanning[]): void {
    editor.close()
    const rows = document.createDocumentFragment()
    for (const [index, employee] of employees.entries()) {
      const row = document.createElement('tr')
      const rowHeader = `planning-employee-${index}`
      for (const { key, style } of employeeColumns) {
        const cell = document.createElement(key === 'last_name' ? 'th' : 'td')
        cell.className = `employee-column ${style}`
        cell.textContent = employee[key]
        cell.title = employee[key]
        if (key === 'last_name') {
          cell.id = rowHeader
          cell.scope = 'row'
        }
        row.append(cell)
      }
      for (const { iso, label, classes, headers } of dateColumns) {
        const cell = row.insertCell()
        cell.id = `planning-cell-${encodeURIComponent(employee.employee_number)}-${iso}`
        cell.className = classes.join(' ')
        cell.setAttribute('headers', `${rowHeader} ${headers}`)
        if (employee.editable) renderAbsenceCell(cell, employee, iso, label)
        else {
          const siteCode = siteAbsences[employee.location]?.[iso]
          if (siteCode) cell.append(siteMarker(siteCode))
          else renderAvailability(cell, employee, iso)
        }
      }
      rows.append(row)
    }
    body.replaceChildren(rows)
  }

  function scrollToDay(iso: string): void {
    const day = document.getElementById(`planning-day-${iso}`)
    if (day) {
      const frozenEdge = employeeGroupHeader.getBoundingClientRect().right
      viewport.scrollLeft += day.getBoundingClientRect().left - frozenEdge
    }
  }

  viewport.append(table)
  return { viewport, editor: editor.popup, status, updateEmployees, scrollToDay }
}
