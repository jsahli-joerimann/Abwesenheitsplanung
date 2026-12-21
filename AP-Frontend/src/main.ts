import './style.css'

import { developmentLogin, fetchAuthConfig, fetchSession, logout } from './api/session.ts'
import brandWordmark from './assets/joerimann_gruppe_dunkel.png'
import { mountCapacity } from './features/capacity/capacity.ts'
import { mountHistory } from './features/history/history.ts'
import { mountMasterPreview } from './features/master/master-preview.ts'
import { mountPlanning } from './features/planning/planning.ts'
import { createStatus } from './ui/status.ts'

const planning = document.querySelector<HTMLDivElement>('#app')!
const capacity = document.querySelector<HTMLDivElement>('#capacity')!
const history = document.querySelector<HTMLDivElement>('#history')!
const master = document.querySelector<HTMLDivElement>('#master')!
const masterLink = document.querySelector<HTMLAnchorElement>('a[href="#masterbestand"]')!
const heading = document.querySelector<HTMLHeadingElement>('main h1')!
const navigation = document.querySelectorAll<HTMLAnchorElement>('header nav a')
const authentication = document.querySelector<HTMLElement>('#authentication')!
const application = document.querySelector<HTMLElement>('#application')!
const header = document.querySelector<HTMLElement>('#application-header')!
const footer = document.querySelector<HTMLElement>('#application-footer')!
const logoutButton = document.querySelector<HTMLButtonElement>('#logout')!
const backToTopButton = document.querySelector<HTMLButtonElement>('#back-to-top')!
const sessionName = document.querySelector<HTMLElement>('#session-name')!
let hasPlanning = false
const viewTitles = { '#planung': 'Planung', '#auswertung': 'Auswertung', '#historie': 'Historie', '#masterbestand': 'Masterbestand' } as const
let activeView: keyof typeof viewTitles | undefined
let reloadCapacity: (() => void) | undefined
let hasMaster = false

function showView(): void {
  const hash = location.hash
  const view = hash === '#historie' || hash === '#auswertung' || (hash === '#masterbestand' && !masterLink.hidden)
    ? hash : '#planung'
  if (view === activeView) return
  const firstView = activeView === undefined
  activeView = view
  const title = viewTitles[view]
  heading.textContent = title
  document.title = `${title} · Abwesenheitsplanung`
  for (const link of navigation) {
    if (link.hash === view) link.setAttribute('aria-current', 'page')
    else link.removeAttribute('aria-current')
  }

  planning.hidden = view !== '#planung'
  capacity.hidden = view !== '#auswertung'
  history.hidden = view !== '#historie'
  master.hidden = view !== '#masterbestand'
  if (planning.hidden) {
    planning.querySelector<HTMLElement>('[popover]:popover-open')?.hidePopover()
  }
  if (view === '#historie') {
    const viewRoot = document.createElement('div')
    history.replaceChildren(viewRoot)
    mountHistory(viewRoot)
  } else if (view === '#auswertung') {
    if (reloadCapacity) reloadCapacity()
    else reloadCapacity = mountCapacity(capacity)
  } else if (view === '#masterbestand') {
    if (!hasMaster) mountMasterPreview(master)
    hasMaster = true
  } else if (!hasPlanning) {
    mountPlanning(planning)
    hasPlanning = true
  }
  if (!firstView) heading.focus({ preventScroll: true })
}

async function showLogin(): Promise<void> {
  const config = await fetchAuthConfig()
  const card = document.createElement('div')
  card.className = 'login-card'
  card.innerHTML = `
    <img src="${brandWordmark}" alt="Jörimann Gruppe" width="771" height="50" class="mb-7 h-auto w-full max-w-64">
    <h1 class="text-2xl leading-tight font-semibold tracking-tight text-brand-ink">Abwesenheitsplanung</h1>
    <p class="mt-2 text-sm text-slate-600">Melde dich an, um die Planung zu öffnen.</p>
    <p class="login-feedback mt-3 text-sm text-red-800 empty:hidden" role="status"></p>
  `
  const feedback = card.querySelector<HTMLElement>('.login-feedback')!
  if (location.hash === '#login-fehler') {
    feedback.textContent = 'Die Anmeldung konnte nicht abgeschlossen werden.'
  } else if (location.hash === '#konto-nicht-freigeschaltet') {
    feedback.textContent = 'Die Microsoft-Anmeldung war erfolgreich. Dein Firmenkonto ist für die Abwesenheitsplanung noch nicht freigeschaltet.'
  }
  if (config.provider === 'entra') {
    const link = document.createElement('a')
    link.href = '/auth/login'
    link.textContent = 'Mit Microsoft anmelden'
    link.className = 'button-primary mt-6 min-h-10 w-full'
    card.append(link)
  } else {
    const form = document.createElement('form')
    form.className = 'mt-4 grid gap-3'
    form.innerHTML = `
      <label class="filter-field">Lokales Testprofil<select required name="profile"></select></label>
      <button class="button-primary justify-self-start">Anmelden</button>
    `
    const select = form.querySelector('select')!
    const button = form.querySelector('button')!
    select.add(new Option('Testprofil auswählen', ''))
    for (const { id, name } of config.profiles) select.add(new Option(name, id))
    form.addEventListener('submit', async (event) => {
      event.preventDefault()
      button.disabled = true
      try {
        await developmentLogin(select.value)
        location.reload()
      } catch {
        feedback.textContent = 'Das Testprofil konnte nicht angemeldet werden.'
        button.disabled = false
      }
    })
    card.append(form)
  }
  authentication.replaceChildren(card)
}

async function start(): Promise<void> {
  authentication.replaceChildren(createStatus('Anmeldung wird geprüft', 'Die Anwendung prüft deine Sitzung.'))
  try {
    const session = await fetchSession()
    if (!session) {
      await showLogin()
      return
    }
    sessionName.textContent = session.displayName
    header.hidden = false
    if (session.role !== 'supervisor') {
      for (const link of navigation) link.hidden = true
      authentication.replaceChildren(createStatus('Zugriff eingeschränkt', 'Für diese Rolle sind noch keine Planungsrechte hinterlegt.'))
      return
    }
    authentication.hidden = true
    application.hidden = false
    footer.hidden = false
    masterLink.hidden = !session.masterView
    window.addEventListener('hashchange', showView)
    showView()
  } catch {
    authentication.replaceChildren(createStatus('Anmeldung nicht verfügbar', 'Prüfe, ob das Backend läuft, und versuche es erneut.', start))
  }
}

backToTopButton.addEventListener('click', () => {
  window.scrollTo({ top: 0 })
  heading.focus({ preventScroll: true })
})

logoutButton.addEventListener('click', async () => {
  logoutButton.disabled = true
  try {
    await logout()
    history.replaceChildren()
    window.history.replaceState(null, '', '/')
    location.reload()
  } catch {
    logoutButton.disabled = false
    logoutButton.textContent = 'Abmelden erneut versuchen'
  }
})

void start()
