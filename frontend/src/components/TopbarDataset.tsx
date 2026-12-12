import { useMemo } from 'react'
import { createPortal } from 'react-dom'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { DatasetSelect } from './DatasetSelect'

type Section = {
  base: string
  kind: 'path' | 'search'
}

function resolveSection(pathname: string): Section | null {
  if (pathname.startsWith('/tools/ontology')) {
    if (pathname === '/tools/ontology/new' || pathname === '/tools/ontology/all') return null
    return { base: '/tools/ontology', kind: 'path' }
  }
  if (pathname.startsWith('/tools/graph')) return { base: '/tools/graph', kind: 'path' }
  if (pathname.startsWith('/tools/semantic')) return { base: '/tools/semantic', kind: 'path' }
  if (pathname.startsWith('/tools/context')) return { base: '/tools/context', kind: 'path' }
  if (pathname.startsWith('/chat')) return { base: '/chat', kind: 'path' }
  if (pathname.startsWith('/repository')) return { base: '/repository', kind: 'search' }
  return null
}

function oidFromPath(pathname: string, base: string): string | null {
  const rest = pathname.slice(base.length).replace(/^\//, '')
  const id = rest.split('/')[0]
  if (!id || id === 'new' || id === 'all') return null
  return decodeURIComponent(id)
}

/**
 * Global dataset picker in the upper nav for Ontology, Knowledge graph,
 * Semantic, Context, Chat, and Repository. Picking one opens that dataset
 * in the section you are already on.
 */
export function TopbarDataset() {
  const location = useLocation()
  const navigate = useNavigate()
  const section = useMemo(() => resolveSection(location.pathname), [location.pathname])
  const list = useAsync((signal) => api.ontoList(signal), [])
  const choices = useMemo(
    () => (list.data?.ontologies ?? []).map((o) => ({ id: o.id, name: o.name })),
    [list.data],
  )

  const oid = useMemo(() => {
    if (!section) return null
    if (section.kind === 'search') {
      return new URLSearchParams(location.search).get('oid')
    }
    return oidFromPath(location.pathname, section.base)
  }, [section, location.pathname, location.search])

  const host = typeof document !== 'undefined'
    ? document.getElementById('topbar-dataset')
    : null

  if (!section || !host || !choices.length) return null

  // Path sections wait until a concrete oid is in the URL (pages auto-redirect).
  if (section.kind === 'path' && !oid) return null

  const known = oid && choices.some((c) => c.id === oid)
  const value = section.kind === 'search'
    ? (oid && known ? oid : '')
    : (known ? oid! : choices[0].id)
  const name = choices.find((c) => c.id === value)?.name
    ?? (section.kind === 'search' && !value ? 'All' : choices[0].name)

  const onSwitch = (id: string) => {
    if (section.kind === 'search') {
      navigate(id ? `${section.base}?oid=${encodeURIComponent(id)}` : section.base)
      return
    }
    navigate(`${section.base}/${encodeURIComponent(id)}`)
  }

  return createPortal(
    <DatasetSelect
      id="topbar-dataset-select"
      compact
      allowAll={section.kind === 'search'}
      oid={value}
      name={name}
      choices={choices}
      onSwitch={onSwitch}
    />,
    host,
  )
}
