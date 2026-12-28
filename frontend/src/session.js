import { createContext } from 'react'

export const Viewer = createContext(null)
export const categories = ['Music', 'Comedy', 'Sports', 'Theatre', 'Festival']

export async function request(path, body, token, method = 'POST') {
  const response = await fetch('/api/' + path, {
    method, signal: AbortSignal.timeout(45000),
    headers: {'Content-Type': 'application/json', ...(token && {Authorization: 'Bearer ' + token})},
    body: JSON.stringify(body),
  })
  if (response.status === 204) return
  if (response.ok && response.headers.get('Content-Type')?.includes('application/pdf')) return response.blob()
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const message = Array.isArray(data.detail)
      ? data.detail.map(e => e.loc.at(-1) + ': ' + e.msg).join('. ')
      : data.detail
    throw Object.assign(new Error(message || 'Service unavailable. Please try again.'), {status:response.status})
  }
  return data
}

// Refresh cookies rotate on use. Queue requests across tabs and share the response on this page.
let pending
export function refreshSession() {
  if (!pending) {
    const renew = () => request('auth/refresh')
    pending = (navigator.locks ? navigator.locks.request('ticketflow-session', renew) : renew())
      .finally(() => { pending = null })
  }
  return pending
}

export function initials(name) {
  return name.trim().split(/\s+/).slice(0,2).map(word => Array.from(word)[0]).join('').toUpperCase()
}
