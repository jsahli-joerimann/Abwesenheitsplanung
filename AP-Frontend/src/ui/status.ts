export function createStatus(title: string, description: string, retry?: () => void): HTMLElement {
  const status = document.createElement('div')
  status.className = 'grid min-h-48 content-center justify-items-center gap-2 rounded-lg border border-slate-200 bg-white p-6 text-center'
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
    button.className = 'mt-2 rounded-md bg-[#26568b] px-3 py-2 text-sm font-semibold text-white hover:bg-[#1c4674]'
    button.textContent = 'Erneut laden'
    button.addEventListener('click', retry)
    status.append(button)
  }
  return status
}
