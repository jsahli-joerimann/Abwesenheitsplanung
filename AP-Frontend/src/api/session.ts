import { isNonEmptyString, isRecord } from './response.ts'

export interface Session {
  displayName: string
  role: 'supervisor' | 'hr' | 'administrator'
  csrf: string
  masterView: boolean
}

export interface AuthConfig {
  provider: 'development' | 'entra'
  profiles: { id: string; name: string }[]
}

let active: Session | undefined

export async function fetchSession(): Promise<Session | undefined> {
  const response = await fetch('/auth/session', { cache: 'no-store' })
  if (response.status === 401) return undefined
  if (!response.ok) throw new Error('Session check failed')
  const value: unknown = await response.json()
  if (!isRecord(value) || !isRecord(value.user) || !isNonEmptyString(value.user.display_name) ||
    !isNonEmptyString(value.csrf_token)) {
    throw new Error('Invalid session')
  }
  const role = value.user.role
  if (role !== 'supervisor' && role !== 'hr' && role !== 'administrator') throw new Error('Invalid role')
  active = { displayName: value.user.display_name, role, csrf: value.csrf_token, masterView: value.master_view === true }
  return active
}

export async function fetchAuthConfig(): Promise<AuthConfig> {
  const response = await fetch('/auth/config', { cache: 'no-store' })
  if (!response.ok) throw new Error('Authentication is unavailable')
  const value: unknown = await response.json()
  if (!isRecord(value) || (value.provider !== 'development' && value.provider !== 'entra') ||
    !Array.isArray(value.profiles) || !value.profiles.every(
      (profile: unknown) => isRecord(profile) && isNonEmptyString(profile.id) && isNonEmptyString(profile.name),
    )) throw new Error('Invalid authentication configuration')
  return { provider: value.provider, profiles: value.profiles }
}

export async function developmentLogin(account: string): Promise<void> {
  const response = await fetch('/auth/development', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ account }),
  })
  if (!response.ok) throw new Error('Login failed')
}

export async function apiFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  if (active && init.method && !['GET', 'HEAD'].includes(init.method.toUpperCase())) {
    headers.set('X-CSRF-Token', active.csrf)
  }
  const response = await fetch(url, { ...init, headers, cache: 'no-store' })
  if (response.status === 401 && active) {
    active = undefined
    window.location.reload()
  }
  return response
}

export async function logout(): Promise<void> {
  const response = await apiFetch('/auth/logout', { method: 'POST' })
  if (!response.ok && response.status !== 401) throw new Error('Logout failed')
  active = undefined
}
