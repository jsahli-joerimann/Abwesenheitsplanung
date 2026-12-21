import type { EmployeePlanning, PlanningData } from './models.ts'
import type { OrganizationFilters } from '../../ui/filter-select.ts'

export interface PlanningFilters extends OrganizationFilters {
  search: string
}

export type PlanningState =
  | { kind: 'loading' }
  | { kind: 'error'; invalid: boolean }
  | { kind: 'ready'; data: PlanningData; filters: PlanningFilters }

function normalizeSearch(value: string): string {
  return value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('de-CH')
}

export function filterEmployees(
  employees: readonly EmployeePlanning[],
  filters: PlanningFilters,
): EmployeePlanning[] {
  const terms = normalizeSearch(filters.search).trim().split(/\s+/).filter(Boolean)
  return employees.filter((employee) => {
    if (filters.location && employee.location !== filters.location) return false
    if (filters.company && employee.company !== filters.company) return false
    if (filters.department && employee.department !== filters.department) return false
    const searchable = normalizeSearch(
      `${employee.employee_number} ${employee.first_name} ${employee.last_name}`,
    )
    return terms.every((term) => searchable.includes(term))
  })
}
