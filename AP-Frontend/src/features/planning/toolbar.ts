import { setOrganizationOptions } from '../../ui/filter-select.ts'
import type { PlanningData } from './models.ts'
import type { PlanningFilters } from './state.ts'

export function createToolbar(
  data: PlanningData, filters: PlanningFilters, onChange: (filters: PlanningFilters) => void,
  periodActions?: { create: () => void; edit: () => void },
) {
  const toolbar = document.createElement('div')
  toolbar.className = 'panel flex flex-wrap items-end justify-between gap-x-6 gap-y-3 px-4 py-3'
  toolbar.innerHTML = `
    <div class="planning-filters" role="group" aria-label="Planung filtern">
      <label class="filter-field min-w-0">
        Standort
        <select name="location"><option value="">Alle Standorte</option></select>
      </label>
      <label class="filter-field min-w-0">
        Firma
        <select name="company"><option value="">Alle Firmen</option></select>
      </label>
      <label class="filter-field min-w-0">
        Abteilung
        <select name="department"><option value="">Alle Abteilungen</option></select>
      </label>
      <label class="filter-field min-w-0">
        Mitarbeitersuche
        <input type="search" name="search" placeholder="Name oder Nr." autocomplete="off">
      </label>
    </div>
    <div class="flex flex-wrap items-center gap-x-2 gap-y-2 sm:gap-x-5">
      <div class="basis-full pb-0.5 text-left sm:basis-auto sm:text-right">
        <p class="employee-count text-xs text-slate-600 tabular-nums" role="status" aria-live="polite"></p>
      </div>
      <button type="button" class="create-absence-period button-primary" hidden>
        Zeitraum erfassen
      </button>
      <button type="button" class="edit-absence-period button-secondary" hidden>
        Zeitraum bearbeiten
      </button>
    </div>
  `

  const location = toolbar.querySelector<HTMLSelectElement>('[name="location"]')!
  const company = toolbar.querySelector<HTMLSelectElement>('[name="company"]')!
  const department = toolbar.querySelector<HTMLSelectElement>('[name="department"]')!
  const organization = { location, company, department }
  const search = toolbar.querySelector<HTMLInputElement>('[name="search"]')!
  const count = toolbar.querySelector<HTMLElement>('.employee-count')!
  const periodButton = toolbar.querySelector<HTMLButtonElement>('.create-absence-period')!
  const editButton = toolbar.querySelector<HTMLButtonElement>('.edit-absence-period')!

  if (periodActions) {
    periodButton.hidden = false
    periodButton.addEventListener('click', periodActions.create)
    editButton.hidden = false
    editButton.addEventListener('click', periodActions.edit)
  }
  setOrganizationOptions(organization, data.employees, filters)
  search.value = filters.search
  toolbar.addEventListener('input', (event) => {
    if (event.target === location || event.target === company) {
      setOrganizationOptions(organization, data.employees, readFilters())
    }
    onChange(readFilters())
  })

  function readFilters(): PlanningFilters {
    return { location: location.value, company: company.value, department: department.value, search: search.value }
  }

  function updateCount(visible: number): void {
    count.textContent = `${visible} von ${data.employees.length} Mitarbeitenden`
  }

  return { toolbar, updateCount, selectedFilters: readFilters() }
}
