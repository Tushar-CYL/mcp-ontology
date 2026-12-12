import { EvidenceDrawer, type Evidence } from './EvidenceDrawer'

/**
 * Same evidence drawer, named for the trust plan: one place to answer
 * "who / when / source / proof" on any layer without changing page layout.
 * Additive only — open/close is owned by the caller.
 */
export function ProvenanceDrawer({
  evidence,
  onClose,
}: {
  evidence: Evidence | null
  onClose: () => void
}) {
  return <EvidenceDrawer evidence={evidence} onClose={onClose} />
}

export type { Evidence }
