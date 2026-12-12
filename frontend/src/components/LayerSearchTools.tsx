import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Search, X } from 'lucide-react'
import { cx } from '../utils/cx'

type Props = {
  /** Shown in the expanded search field. */
  placeholder: string
  /** Count text in the topbar (e.g. "12 of 40 metrics"). */
  countLabel?: string
  /** Live search query (applied). */
  query: string
  onQueryChange: (next: string) => void
  /** Extra topbar actions (All / New, etc.). */
  actions?: ReactNode
}

/**
 * Search chrome portaled into `#topbar-workspace` — same control on every layer.
 */
export function LayerSearchTools({
  placeholder,
  countLabel,
  query,
  onQueryChange,
  actions,
}: Props) {
  const [host, setHost] = useState<HTMLElement | null>(null)
  const [searchOpen, setSearchOpen] = useState(false)
  const [draft, setDraft] = useState(query)
  const searchBox = useRef<HTMLDivElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    setHost(document.getElementById('topbar-workspace'))
    return () => setHost(null)
  }, [])

  useEffect(() => { setDraft(query) }, [query])
  useEffect(() => {
    if (searchOpen) searchInput.current?.focus()
  }, [searchOpen])

  useEffect(() => {
    if (!searchOpen) return
    const close = (event: MouseEvent) => {
      const t = event.target as Node
      if (searchBox.current && !searchBox.current.contains(t)) setSearchOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setSearchOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [searchOpen])

  const searching = query.trim().length > 0

  const runSearch = () => {
    onQueryChange(draft.trim())
  }

  if (!host) return null

  const toolbar = (
    <div className="onto-toolbar onto-toolbar--topbar">
      {countLabel ? (
        <div className="onto-toolbar__count">
          <p className="onto-toolbar__count-text">{countLabel}</p>
        </div>
      ) : null}
      <div className="onto-toolbar__tools">
        <div className="term-tools__actions" ref={searchBox}>
          {searchOpen ? (
            <form
              className="term-search__inline"
              onSubmit={(event) => { event.preventDefault(); runSearch() }}
            >
              <Search size={14} aria-hidden="true" />
              <input
                ref={searchInput}
                value={draft}
                placeholder={placeholder}
                aria-label={placeholder}
                onChange={(e) => {
                  setDraft(e.target.value)
                  if (!e.target.value.trim()) onQueryChange('')
                }}
              />
              {draft ? (
                <button
                  type="button"
                  aria-label="Clear search"
                  onClick={() => { setDraft(''); onQueryChange('') }}
                >
                  <X size={13} />
                </button>
              ) : null}
              <button
                type="button"
                className="term-search__inline-close"
                aria-label="Close search"
                onClick={() => setSearchOpen(false)}
              >
                <X size={14} />
              </button>
            </form>
          ) : (
            <button
              type="button"
              className={cx('term-icon-btn', searching && 'is-on')}
              aria-label="Search"
              aria-expanded={false}
              onClick={() => setSearchOpen(true)}
            >
              <Search size={16} />
            </button>
          )}
        </div>
      </div>
      {actions}
    </div>
  )

  return createPortal(toolbar, host)
}

/** True when needle matches title, or body when descriptions are included. */
export function textHit(needle: string, title: string, body = '', inDescription = true): boolean {
  if (!needle) return true
  const q = needle.toLowerCase()
  if (title.toLowerCase().includes(q)) return true
  return inDescription && body.toLowerCase().includes(q)
}
