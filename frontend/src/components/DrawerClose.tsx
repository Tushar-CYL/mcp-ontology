import { X } from 'lucide-react'

/** Shared top-right dismiss control for drawers and popups. */
export function DrawerClose({
  onClose,
  label = 'Close',
}: {
  onClose: () => void
  label?: string
}) {
  return (
    <button type="button" className="drawer-close" aria-label={label} onClick={onClose}>
      <X size={18} strokeWidth={2.25} aria-hidden="true" />
    </button>
  )
}
