import { useEffect } from 'react'

/** Set the document title for the current screen. */
export function useDocumentTitle(title?: string): void {
  useEffect(() => {
    const t = (title || '').trim()
    // Avoid "Strata · Strata" on the home/landing screen.
    if (!t || /^strata$/i.test(t)) {
      document.title = 'EY Strata'
      return
    }
    document.title = `${t} · EY Strata`
  }, [title])
}
