export function createStatus(title: string, description: string, retry?: () => void): HTMLElement {
  const status = document.createElement('div')
  status.className = 'panel grid min-h-48 content-center justify-items-center gap-2 p-6 text-center'
  status.setAttribute('role', retry ? 'alert' : 'status')

  const heading = document.createElement('h2')
  heading.className = 'text-sm font-semibold text-slate-900'
  heading.textContent = title
  const detail = document.createElement('p')
  detail.className = 'max-w-md text-sm text-slate-600'
  detail.textContent = description
  status.append(heading, detail)

  if (retry) {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'button-primary mt-2'
    button.textContent = 'Erneut laden'
    button.addEventListener('click', retry)
    status.append(button)
  }
  return status
}
