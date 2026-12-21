const collator = new Intl.Collator('de-CH')

export function setFilterOptions(
  select: HTMLSelectElement, values: readonly string[], selected = select.value,
): void {
  const options = [...new Set(values.filter(Boolean))].sort(collator.compare)
  select.options.length = 1
  for (const option of options) select.add(new Option(option, option))
  select.value = options.includes(selected) ? selected : ''
}

export interface OrganizationFilters {
  location: string
  company: string
  department: string
}

export function setOrganizationOptions(
  controls: Record<keyof OrganizationFilters, HTMLSelectElement>,
  rows: readonly OrganizationFilters[],
  selected: OrganizationFilters,
): OrganizationFilters {
  setFilterOptions(controls.location, rows.map((row) => row.location), selected.location)
  const location = controls.location.value
  const atLocation = rows.filter((row) => !location || row.location === location)
  setFilterOptions(controls.company, atLocation.map((row) => row.company), selected.company)
  const company = controls.company.value
  const atCompany = atLocation.filter((row) => !company || row.company === company)
  setFilterOptions(controls.department, atCompany.map((row) => row.department), selected.department)
  return { location, company, department: controls.department.value }
}
