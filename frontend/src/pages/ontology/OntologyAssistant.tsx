import { AskAboutButton, LayerAskAssistant } from '../../components/LayerAskAssistant'
import type { OntoView } from '../../api/types'
import { formatCount } from '../../utils/onto'

function suggestions(view: OntoView): string[] {
  const terms = view.things.slice(0, 4)
  const out: string[] = [
    `What do the ${formatCount(view.things.length)} concepts in ${view.name} cover?`,
    'Which concepts still need a look, and why?',
  ]
  for (const t of terms) {
    out.push(`Explain ${t.name}: meaning, fields, links, and records.`)
    if (t.records) out.push(`How many ${t.name} records are there, and what drives that count?`)
  }
  return out.filter((t, i, a) => a.indexOf(t) === i).slice(0, 6)
}

/** Ontology ask panel body (opened from the Ask FAB / drawer). */
export function OntologyAssistant({ view, seedQuestion, onSeedConsumed }: {
  view: OntoView
  seedQuestion?: string | null
  onSeedConsumed?: () => void
}) {
  const confirmed = view.things.filter((t) => {
    const bad = t.fields.filter((f) => f.check === 'conflict' || f.check === 'unchecked').length
    return bad === 0
  }).length

  return (
    <LayerAskAssistant
      oid={view.id}
      layer="ontology"
      seedQuestion={seedQuestion}
      onSeedConsumed={onSeedConsumed}
      suggestions={suggestions(view)}
      stats={(
        <p>
          I see <b>{formatCount(view.things.length)}</b> terms
          {view.summary?.fields != null ? <> · <b>{formatCount(view.summary.fields)}</b> fields</> : null}
          {' '}· <b>{confirmed}</b> fully confirmed.
        </p>
      )}
    />
  )
}

export { AskAboutButton }
