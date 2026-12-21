import { setOrganizationOptions } from '../../ui/filter-select.ts'
import type { PlanningData } from './models.ts'
import type { PlanningFilters } from './state.ts'

export function createToolbar(
  data: PlanningData, filters: PlanningFilters, onChange: (filters: PlanningFilters) => void,
  periodActions?: { create: () => void; edit: () => void },
) {
  const toolbar = document.createElement('div')
  toolbar.className = 'flex flex-wrap items-end justify-between gap-x-6 gap-y-3 rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-xs'
  toolbar.innerHTML = `
    <div class="flex flex-wrap items-end gap-3" role="group" aria-label="Planung filtern">
      <label class="filter-field">
        Standort
        <select name="location"><option value="">Alle Standorte</option></select>
      </label>
      <label class="filter-field">
        Firma
        <select name="company"><option value="">Alle Firmen</option></select>
      </label>
      <label class="filter-field">
        Abteilung
        <select name="department"><option value="">Alle Abteilungen</option></select>
      </label>
      <label class="filter-field">
        Mitarbeitersuche
        <input type="search" name="search" placeholder="Name oder MA-Nr." autocomplete="off">
      </label>
    </div>
    <div class="flex flex-wrap items-center gap-x-5 gap-y-2">
      <div class="pb-0.5 text-left sm:text-right">
        <p class="employee-count text-xs text-slate-600" role="status" aria-live="polite"></p>
      </div>
      <button type="button" class="create-absence-period rounded-md bg-[#26568b] px-3 py-2 text-sm font-semibold text-white hover:bg-[#1c4674]" hidden>
        Zeitraum erfassen
      </button>
      <button type="button" class="edit-absence-period rounded-md border border-slate-300 px-3 py-2 text-sm font-semibold text-[#18385f] hover:bg-slate-100" hidden>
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
