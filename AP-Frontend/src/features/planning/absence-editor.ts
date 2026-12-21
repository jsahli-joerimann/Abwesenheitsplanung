import { OccupiedPlanningDay, StaleAbsence } from '../../api/planning-client.ts'
import { createAbsenceMarker } from '../../ui/absence-marker.ts'
import { absenceDisplay } from './models.ts'
import type { AbsenceCode } from './models.ts'

interface EditTarget {
  trigger: HTMLButtonElement
  employeeName: string
  dayLabel: string
  currentCode?: AbsenceCode
  approve?: () => void
  save: (code: AbsenceCode | null) => Promise<HTMLElement | null>
}

export function createAbsenceEditor(status: HTMLElement) {
  const popup = document.createElement('div')
  popup.id = 'absence-editor'
  popup.className = 'absence-editor rounded-lg border border-slate-200 bg-white p-4 shadow-lg'
  popup.popover = 'auto'
  popup.setAttribute('role', 'dialog')
  popup.setAttribute('aria-labelledby', 'absence-editor-title')
  popup.setAttribute('aria-describedby', 'absence-editor-target')
  popup.innerHTML = `
    <div class="flex items-center justify-between gap-3">
      <h2 id="absence-editor-title" class="text-sm font-semibold">Abwesenheit erfassen</h2>
      <button type="button"
        class="min-h-9 shrink-0 rounded-md bg-[#17385d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#214e7c]">
        Schliessen
      </button>
    </div>
    <p id="absence-editor-target" class="mt-2 text-xs text-slate-600"></p>
    <p class="absence-current mt-2 text-xs font-medium text-slate-700 empty:hidden"></p>
    <button type="button" hidden
      class="absence-approve mt-3 min-h-9 w-full rounded-md bg-[#26568b] px-3 py-1.5 text-sm font-semibold text-white hover:bg-[#1c4674] disabled:opacity-60">
      Ferien genehmigen
    </button>
    <div class="absence-options mt-3 grid gap-1" role="group" aria-label="Abwesenheitsart"></div>
    <div class="absence-actions mt-3 grid gap-2" hidden>
      <button type="button"
        class="absence-confirm min-h-9 rounded-md bg-[#26568b] px-3 py-1.5 text-sm font-semibold text-white hover:bg-[#1c4674] disabled:opacity-60">
        Änderung speichern
      </button>
      <button type="button"
        class="absence-remove min-h-9 rounded-md border border-red-200 px-3 py-1.5 text-sm font-semibold text-red-700 hover:bg-red-50 disabled:opacity-60">
        Eintrag löschen
      </button>
    </div>
    <div class="absence-delete-confirmation mt-3" hidden>
      <p class="text-sm font-medium text-slate-900">Diesen Eintrag löschen?</p>
      <div class="mt-3 flex flex-wrap justify-end gap-2">
        <button type="button"
          class="absence-cancel-delete min-h-9 rounded-md border border-slate-200 px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-60">
          Abbrechen
        </button>
        <button type="button"
          class="absence-confirm-delete min-h-9 rounded-md bg-red-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-red-800 disabled:opacity-60">
          Jetzt löschen
        </button>
      </div>
    </div>
    <p class="absence-feedback mt-3 text-xs font-medium text-slate-700 empty:hidden" aria-live="polite"></p>
  `
  const title = popup.querySelector<HTMLElement>('#absence-editor-title')!
  const dismiss = popup.querySelector<HTMLButtonElement>('button')!
  const targetLabel = popup.querySelector<HTMLElement>('#absence-editor-target')!
  const currentLabel = popup.querySelector<HTMLElement>('.absence-current')!
  const options = popup.querySelector<HTMLElement>('.absence-options')!
  const feedback = popup.querySelector<HTMLElement>('.absence-feedback')!
  const actions = popup.querySelector<HTMLElement>('.absence-actions')!
  const confirm = popup.querySelector<HTMLButtonElement>('.absence-confirm')!
  const approve = popup.querySelector<HTMLButtonElement>('.absence-approve')!
  const remove = popup.querySelector<HTMLButtonElement>('.absence-remove')!
  const deleteConfirmation = popup.querySelector<HTMLElement>('.absence-delete-confirmation')!
  const cancelDelete = popup.querySelector<HTMLButtonElement>('.absence-cancel-delete')!
  const confirmDelete = popup.querySelector<HTMLButtonElement>('.absence-confirm-delete')!
  const optionButtons = new Map<AbsenceCode, HTMLButtonElement>()
  let target: EditTarget | undefined
  let selectedCode: AbsenceCode | undefined
  let saving = false
  let positioning: AbortController | undefined

  function clearTarget(): void {
    target?.trigger.setAttribute('aria-expanded', 'false')
    positioning?.abort()
    target = undefined
  }

  function close(restoreFocus = false): void {
    const trigger = target?.trigger
    popup.hidePopover()
    clearTarget()
    if (restoreFocus) trigger?.focus({ preventScroll: true })
  }

  function placePopup(): void {
    if (!target) return
    const { left, top, bottom } = target.trigger.getBoundingClientRect()
    const { clientWidth, clientHeight } = document.documentElement
    const gap = 6
    const { width, height } = popup.getBoundingClientRect()
    popup.style.left = `${Math.max(gap, Math.min(left, clientWidth - width - gap))}px`
    const below = bottom + gap
    const above = top - height - gap
    const y = below + height <= clientHeight - gap ? below : above
    popup.style.top = `${Math.max(gap, Math.min(y, clientHeight - height - gap))}px`
  }

  function updateSelection(): void {
    const isEdit = target?.currentCode !== undefined
    for (const [code, button] of optionButtons) {
      if (isEdit) button.setAttribute('aria-pressed', String(code === selectedCode))
      else button.removeAttribute('aria-pressed')
    }
    confirm.disabled = saving || selectedCode === target?.currentCode
    approve.disabled = saving
    remove.disabled = saving
    cancelDelete.disabled = saving
    confirmDelete.disabled = saving
  }

  function showDeleteConfirmation(show: boolean): void {
    deleteConfirmation.hidden = !show
    actions.hidden = show || target?.currentCode === undefined
    approve.hidden = show || target?.approve === undefined
    options.hidden = show
  }

  function open(next: EditTarget): void {
    if (saving) return
    close()
    target = next
    selectedCode = next.currentCode
    target.trigger.setAttribute('aria-expanded', 'true')
    title.textContent = next.currentCode ? 'Abwesenheit bearbeiten' : 'Abwesenheit erfassen'
    targetLabel.textContent = `${next.employeeName} · ${next.dayLabel}`
    currentLabel.textContent = next.currentCode
      ? `Aktuell: ${next.currentCode} · ${absenceDisplay[next.currentCode].label}`
      : ''
    feedback.textContent = ''
    showDeleteConfirmation(false)
    updateSelection()
    popup.showPopover()
    placePopup()
    const firstOption = selectedCode ? optionButtons.get(selectedCode) : options.querySelector('button')
    firstOption?.focus({ preventScroll: true })
    positioning = new AbortController()
    window.addEventListener('resize', placePopup, { signal: positioning.signal })
    window.addEventListener('scroll', (event) => {
      if (event.target instanceof Node && popup.contains(event.target)) return
      close()
    }, { capture: true, signal: positioning.signal })
  }

  async function saveCode(code: AbsenceCode | null): Promise<void> {
    if (!target || saving) return
    const current = target
    saving = true
    updateSelection()
    options.setAttribute('aria-disabled', 'true')
    feedback.textContent = code === null ? 'Wird gelöscht …' : 'Wird gespeichert …'
    status.textContent = ''
    placePopup()
    try {
      const control = await current.save(code)
      if (popup.matches(':popover-open')) {
        close()
        control?.focus({ preventScroll: true })
      }
      status.textContent = code === null
        ? 'Abwesenheit gelöscht.'
        : `Abwesenheit gespeichert: ${absenceDisplay[code].label}.`
    } catch (error) {
      let message = code === null
        ? 'Die Löschung konnte nicht bestätigt werden. Prüfe die Verbindung und lade die Planung neu.'
        : 'Der Eintrag konnte nicht bestätigt werden. Prüfe die Verbindung und lade die Planung neu.'
      if (error instanceof StaleAbsence) {
        message = 'Der Eintrag ist nicht mehr aktuell. Lade die Seite neu, um den aktuellen Stand zu sehen.'
      } else if (error instanceof OccupiedPlanningDay) {
        message = 'Der Tag ist bereits belegt. Lade die Seite neu, um den aktuellen Eintrag zu sehen.'
      }
      if (popup.matches(':popover-open')) {
        feedback.textContent = message
        placePopup()
      } else {
        status.textContent = message
      }
    } finally {
      saving = false
      options.removeAttribute('aria-disabled')
      updateSelection()
    }
  }

  for (const code of Object.keys(absenceDisplay) as AbsenceCode[]) {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'flex min-h-8 items-center gap-2.5 rounded px-2 py-1 text-left text-sm hover:bg-slate-100 aria-pressed:bg-blue-100'
    const marker = createAbsenceMarker(code, true)
    marker.classList.add('legend-marker')
    button.append(marker, absenceDisplay[code].label)
    button.addEventListener('click', () => {
      if (!target || saving) return
      if (target.currentCode) {
        selectedCode = code
        updateSelection()
      } else {
        void saveCode(code)
      }
    })
    optionButtons.set(code, button)
    options.append(button)
  }

  dismiss.addEventListener('click', () => close(true))
  approve.addEventListener('click', () => {
    const openApproval = target?.approve
    if (saving || !openApproval) return
    close(true)
    openApproval()
  })
  confirm.addEventListener('click', () => {
    if (selectedCode && selectedCode !== target?.currentCode) void saveCode(selectedCode)
  })
  remove.addEventListener('click', () => {
    feedback.textContent = ''
    showDeleteConfirmation(true)
    placePopup()
    cancelDelete.focus({ preventScroll: true })
  })
  cancelDelete.addEventListener('click', () => {
    feedback.textContent = ''
    showDeleteConfirmation(false)
    placePopup()
    remove.focus({ preventScroll: true })
  })
  confirmDelete.addEventListener('click', () => void saveCode(null))
  popup.addEventListener('toggle', () => {
    if (!popup.matches(':popover-open')) clearTarget()
  })
  popup.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      close(true)
    }
  })

  return { popup, open, close }
}
