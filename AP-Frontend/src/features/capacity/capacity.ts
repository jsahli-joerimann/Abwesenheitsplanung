import { fetchCapacity } from '../../api/capacity-client.ts'
import type { CapacityFilters, CapacityReport } from '../../api/capacity-client.ts'
import { formatPeriod } from '../../lib/calendar.ts'
import { setOrganizationOptions } from '../../ui/filter-select.ts'
import type { OrganizationFilters } from '../../ui/filter-select.ts'
import { createStatus } from '../../ui/status.ts'
import { createCapacitySummary, renderCapacityTable } from './capacity-table.ts'
import type { CapacityView } from './capacity-table.ts'

export function mountCapacity(root: HTMLElement): () => void {
  root.className = 'grid min-w-0 gap-4'
  root.innerHTML = `
    <form class="capacity-filters flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-xs" hidden>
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
      <label class="filter-field [&>input]:w-38">
        Von
        <input name="start_day" type="date" required>
      </label>
      <label class="filter-field [&>input]:w-38">
        Bis
        <input name="end_day" type="date" required>
      </label>
      <button type="submit" class="rounded-md bg-[#26568b] px-3 py-2 text-sm font-semibold text-white hover:bg-[#1c4674] disabled:opacity-60">
        Auswerten
      </button>
      <p class="capacity-scope min-w-0 flex-1 text-xs text-slate-600 sm:pb-2 sm:text-right" role="status"></p>
    </form>
    <div class="capacity-results grid min-w-0 gap-4"></div>
    <details class="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-slate-800">
      <summary class="cursor-pointer font-semibold text-blue-950">Berechnungsregeln</summary>
      <ul class="mt-2 grid gap-1.5 pl-5 marker:text-blue-600 [&>li]:list-disc">
        <li>Montag bis Freitag zählt pro Person ein Soll-Personentag. Wochenenden und erfasste Standortfeiertage zählen nicht zum Soll. Standortweite Ferien reduzieren die Verfügbarkeit.</li>
        <li>Ohne Eintrag ist eine Person ganztägig verfügbar. Bei <strong>HF</strong> zählt sie als verfügbar und trägt einen halben Personentag bei. Alle anderen Abwesenheitskürzel, einschliesslich <strong>PF</strong> und <strong>F</strong>, ergeben für den betreffenden Tag keine Verfügbarkeit.</li>
        <li>Die Wochenwerte summieren die Personentage des gewählten Zeitraums. Individuelle Arbeitszeitmodelle folgen nach der fachlichen Klärung.</li>
        <li>Die Ferienkennzahlen umfassen die Mitarbeitenden im eigenen Verantwortungsbereich. Die allgemeine Verfügbarkeit ist standortübergreifend sichtbar.</li>
      </ul>
    </details>
  `
  const form = root.querySelector<HTMLFormElement>('.capacity-filters')!
  const location = form.querySelector<HTMLSelectElement>('[name="location"]')!
  const company = form.querySelector<HTMLSelectElement>('[name="company"]')!
  const department = form.querySelector<HTMLSelectElement>('[name="department"]')!
  const organization = { location, company, department }
  const start = form.querySelector<HTMLInputElement>('[name="start_day"]')!
  const end = form.querySelector<HTMLInputElement>('[name="end_day"]')!
  const submit = form.querySelector<HTMLButtonElement>('[type="submit"]')!
  const scope = form.querySelector<HTMLElement>('.capacity-scope')!
  const results = root.querySelector<HTMLElement>('.capacity-results')!
  let filters: CapacityFilters = { start_day: '', end_day: '', location: '', company: '', department: '' }
  let organizations: OrganizationFilters[] = []
  let view: CapacityView = 'day'
  let loading: AbortController | undefined

  function showReport(report: CapacityReport): void {
    if (form.hidden) {
      start.min = report.calendar_start
      start.max = report.calendar_end
      end.max = report.calendar_end
      form.hidden = false
    }

    organizations = report.organizations ?? report.locations.flatMap((site) =>
      (report.departments_by_location[site].length ? report.departments_by_location[site] : [''])
        .map((team) => ({ location: site, company: '', department: team })))
    filters = { ...setOrganizationOptions(organization, organizations, filters), start_day: report.start_day, end_day: report.end_day }
    start.value = report.start_day
    end.min = report.start_day
    end.value = report.end_day
    scope.textContent = `${formatPeriod([report.start_day, report.end_day])} · ${report.selected_people} Mitarbeitende`

    if (report.selected_people === 0) {
      results.replaceChildren(createStatus('Keine Mitarbeitenden für diese Auswahl', 'Passe die Organisationsfilter an.'))
      return
    }
    const table = document.createElement('section')
    function setView(selection: CapacityView): void {
      view = selection
      renderCapacityTable(table, report, view, setView)
    }
    setView(view)
    results.replaceChildren(createCapacitySummary(report), table)
  }

  async function load(): Promise<void> {
    loading?.abort()
    const request = new AbortController()
    loading = request
    submit.disabled = true
    scope.textContent = ''
    results.replaceChildren(createStatus('Auswertung wird geladen', 'Die Kapazität wird aus den aktuellen Planungseinträgen berechnet.'))
    try {
      const report = await fetchCapacity(filters, request.signal)
      if (!request.signal.aborted) showReport(report)
    } catch {
      if (!request.signal.aborted) {
        results.replaceChildren(createStatus(
          'Auswertung konnte nicht geladen werden',
          'Prüfe die Verbindung zum Backend und versuche es erneut.',
          load,
        ))
      }
    } finally {
      if (!request.signal.aborted) submit.disabled = false
    }
  }

  function updateOrganization(): void {
    setOrganizationOptions(organization, organizations, { location: location.value, company: company.value, department: department.value })
  }

  location.addEventListener('input', updateOrganization)
  company.addEventListener('input', updateOrganization)
  start.addEventListener('change', () => { end.min = start.value || start.min })
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    filters = { start_day: start.value, end_day: end.value, location: location.value, company: company.value, department: department.value }
    void load()
  })

  void load()
  return () => { void load() }
}
