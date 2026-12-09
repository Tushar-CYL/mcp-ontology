const KEY = 'strata-signed-in'

export type SignedIn = { email: string }

export function readSession(): SignedIn | null {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as SignedIn
    return parsed.email ? parsed : null
  } catch {
    return null
  }
}

/** Drop browser caches that could leak the previous account's workspace. */
export function clearWorkspaceCaches() {
  const doomed: string[] = []
  for (let i = 0; i < localStorage.length; i += 1) {
    const key = localStorage.key(i)
    if (!key || key === KEY) continue
    if (
      key.startsWith('global-chat-store:')
      || key.startsWith('layer-ask-store:')
      || key.startsWith('onto-ask-store:')
      || key.startsWith('strata-')
    ) {
      doomed.push(key)
    }
  }
  for (const key of doomed) localStorage.removeItem(key)
}

export function writeSession(email: string) {
  const next = email.trim().toLowerCase()
  const prev = readSession()?.email?.trim().toLowerCase()
  if (prev && prev !== next) clearWorkspaceCaches()
  localStorage.setItem(KEY, JSON.stringify({ email: next }))
}

export function clearSession() {
  clearWorkspaceCaches()
  localStorage.removeItem(KEY)
}
