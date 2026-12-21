import { absenceDisplay } from '../features/planning/models.ts'
import type { AbsenceCode } from '../features/planning/models.ts'

export function createAbsenceMarker(code: AbsenceCode, inLegend = false): HTMLElement {
  const { label, background, foreground } = absenceDisplay[code]
  const marker = document.createElement(inLegend ? 'span' : 'abbr')
  marker.className = 'absence-marker'
  marker.style.backgroundColor = background
  marker.style.color = foreground
  marker.textContent = code
  if (!inLegend) {
    marker.title = label
    marker.setAttribute('aria-label', `${code}, ${label}`)
  }
  return marker
}

export function createAbsenceLegend(): HTMLElement {
  const legend = document.createElement('section')
  legend.className = 'flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3'
  legend.setAttribute('aria-label', 'Abwesenheitslegende')
  const heading = document.createElement('h2')
  heading.className = 'text-xs font-semibold text-slate-800'
  heading.textContent = 'Legende'

  const entries = document.createElement('ul')
  entries.className = 'flex flex-wrap gap-x-4 gap-y-2'
  for (const [code, { label }] of Object.entries(absenceDisplay)) {
    const item = document.createElement('li')
    item.className = 'flex items-center gap-1.5 text-xs text-slate-600'
    const marker = createAbsenceMarker(code as AbsenceCode, true)
    marker.classList.add('legend-marker')
    item.append(marker, label)
    entries.append(item)
  }
  legend.append(heading, entries)
  return legend
}
