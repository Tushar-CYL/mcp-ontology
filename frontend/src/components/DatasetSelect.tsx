import { ChevronDown } from 'lucide-react'
import { cx } from '../utils/cx'

/** Shared ontology/dataset picker — compact in the topbar, fuller in side panels. */
export function DatasetSelect({
  oid,
  name,
  choices,
  onSwitch,
  id = 'dataset-select',
  compact = false,
  allowAll = false,
}: {
  oid: string
  name: string
  choices: Array<{ id: string; name: string }>
  onSwitch: (id: string) => void
  id?: string
  compact?: boolean
  /** When true, first option is “All” with empty value. */
  allowAll?: boolean
}) {
  if (!allowAll && choices.length <= 1) {
    return (
      <div className={cx('dataset-select', compact && 'dataset-select--compact')}>
        {!compact ? <span className="dataset-select__label">Dataset</span> : null}
        <p className="dataset-select__solo" title={name}>{name}</p>
      </div>
    )
  }
  return (
    <div className={cx('dataset-select', compact && 'dataset-select--compact')}>
      {!compact ? (
        <label className="dataset-select__label" htmlFor={id}>Dataset</label>
      ) : null}
      <div className="dataset-select__control">
        <select
          id={id}
          className="dataset-select__input"
          value={oid}
          title={name}
          aria-label="Choose dataset"
          onChange={(e) => onSwitch(e.target.value)}
        >
          {allowAll ? <option value="">All</option> : null}
          {choices.map((x) => (
            <option key={x.id} value={x.id}>{x.name}</option>
          ))}
        </select>
        <ChevronDown size={14} className="dataset-select__chevron" aria-hidden="true" />
      </div>
    </div>
  )
}
