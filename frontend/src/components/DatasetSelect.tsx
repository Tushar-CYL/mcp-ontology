import { ChevronDown } from 'lucide-react'

/** Shared ontology/dataset picker — same look on Chat, Graph, Semantic, Context. */
export function DatasetSelect({
  oid,
  name,
  choices,
  onSwitch,
  id = 'dataset-select',
}: {
  oid: string
  name: string
  choices: Array<{ id: string; name: string }>
  onSwitch: (id: string) => void
  id?: string
}) {
  if (choices.length <= 1) {
    return (
      <div className="dataset-select">
        <span className="dataset-select__label">Dataset</span>
        <p className="dataset-select__solo" title={name}>{name}</p>
      </div>
    )
  }
  return (
    <div className="dataset-select">
      <label className="dataset-select__label" htmlFor={id}>Dataset</label>
      <div className="dataset-select__control">
        <select
          id={id}
          className="dataset-select__input"
          value={oid}
          title={name}
          aria-label="Choose dataset"
          onChange={(e) => onSwitch(e.target.value)}
        >
          {choices.map((x) => (
            <option key={x.id} value={x.id}>{x.name}</option>
          ))}
        </select>
        <ChevronDown size={14} className="dataset-select__chevron" aria-hidden="true" />
      </div>
    </div>
  )
}
