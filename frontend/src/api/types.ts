/**
 * Typed response models for the Strata HTTP API (base `/api`).
 *
 * The shapes follow the published contract. Everything the backend may omit
 * is marked optional so the UI degrades into a clear empty state rather than
 * crashing on a missing field.
 */

// ------------------------------------------------------------------ health
export type StrataLayer = 'ontology' | 'graph' | 'semantic' | 'context' | 'agents'

export interface HealthResponse {
  /** Whether this server requires an access token (STRATA_API_TOKENS). */
  auth?: { required: boolean }
  /** True while saved sources are re-opening in the background. */
  warming?: boolean
  /** Layers this server offers (the ontology is always on). Missing: all. */
  layers?: StrataLayer[]
  status: string
  sources: string[]
}

// ----------------------------------------------------------------- sources
export interface SourceSummary {
  id: string
  name?: string
  origin: string
  tables: number
  classes: number
  relations: number
  nodes: number
  edges: number
  status: string
  warnings: string[]
}

export interface SourcesResponse {
  sources: SourceSummary[]
}

export interface CreateSourceRequest {
  path: string
  name?: string
}

/** `POST /api/sources` returns the same summary shape as a listed source. */
export type CreateSourceResponse = SourceSummary

/** `POST /api/sources/upload` — file saved under data/uploads for onto/build. */
export interface SourceUploadResponse {
  path: string
  name: string
  suffix: string
  bytes: number
}

// ---------------------------------------------------------------- ontology
export interface OntologyClass {
  name: string
  table: string
  key: string
  /** Present on newer backends: the key was invented because none existed. */
  key_is_synthetic?: boolean
  time_column?: string | null
  count: number
  measures: string[]
  dimensions?: string[]
}

export interface OntologyRelation {
  name: string
  domain: string
  range: string
  /** "measured" means the source declared the link; anything else was derived. */
  provenance: string
  /** 0..1 on current backends; tolerated as 0..100 by the formatter. */
  confidence: number
  count: number
}

// ------------------------------------------------------------------- graph
export interface GraphNode {
  id: string
  key?: string
  label: string
  class: string
  degree: number
  source?: string
}

export interface GraphEdge {
  source: string
  target: string
  relation: string
  provenance?: string
}

// ---------------------------------------------------------------- semantic
export interface MetricSummary {
  name: string
  title: string
  description: string
  unit: string
  owner: string
  status: string
  /** Words people use for this metric; "sales" finds Revenue. */
  synonyms?: string[]
  dimensions?: string[]
  format?: string
  precision?: number
  higher_is_better?: boolean
  caveats?: string
}

export interface MetricsResponse {
  metrics: MetricSummary[]
}

export type MetricRow = unknown[] | Record<string, unknown>

export interface EvaluateMetricResponse {
  rows: MetricRow[]
  sql: string
  params?: unknown[]
  prior?: number | null
  change?: number | null
  change_pct?: number | null
  prior_rows?: MetricRow[]
  prior_window?: { from?: string; to?: string }
  direction?: string
  formatted?: string[]
  definition?: MetricSummary & Record<string, unknown>
  window?: { from?: string; to?: string }
}

export interface MetricHealthCheck {
  name: string
  passed: boolean
  detail: string
  severity?: string
}

export interface MetricContributor {
  key: string
  value: number | null
  prior: number | null
  change: number | null
  change_pct: number | null
  contribution_pct: number | null
}

export interface MetricInsightPoint {
  period: string
  value: number | null
}

export interface LoadJob {
  id: string
  status: 'running' | 'done' | 'failed'
  path: string
  name: string | null
  steps: Array<{ t: number; text: string }>
  result: CreateSourceResponse | null
  error: string | null
  elapsed_s: number
}

export interface MetricInsightsResponse {
  grain?: 'day' | 'week' | 'month' | 'quarter' | 'year'
  time_range?: { min: string | null; max: string | null }
  metric: string
  definition: MetricSummary
  current: EvaluateMetricResponse
  comparison: EvaluateMetricResponse
  trend: MetricInsightPoint[]
  contributors: MetricContributor[]
  dimension?: string | null
}

// ----------------------------------------------------------------- context
export interface ContextFocus {
  source?: string
  class?: string
  key?: string
  type?: string
  question?: string
  metric?: string
  period?: string
  filters?: Record<string, string>
}

export interface ContextFact {
  text: string
  provenance?: string
  citation?: string
  as_of?: string | null
  weight?: number
  relevance?: number
  confidence?: number
  kind?: string
  reason?: string
  [key: string]: unknown
}

export interface ContextCoverage {
  score: number
  present: string[]
  missing: string[]
}

/** yes / partial / no, checked before an answer is given. */
export interface Answerable {
  verdict: 'yes' | 'partial' | 'no'
  reason: string
  nearest_metric: string | null
}

export interface ReceiptLayer {
  layer: 'ontology' | 'graph' | 'semantic' | 'context'
  used: boolean
  summary: string
}

/** Which of the four layers an answer used, in plain words. */
export interface Receipt {
  layers: ReceiptLayer[]
  text: string
}

export interface ContextCharts {
  trend: Array<{ period: string; value: number | null }>
  breakdown: {
    dimension: string | null
    rows: Array<{ key: string; current: number | null; prior: number | null; change: number | null }>
  }
}

export interface SuggestedQuestion {
  text: string
  preset: string
  layer: string
}

export interface ContextSuggestions {
  source: string
  questions: SuggestedQuestion[]
  note: string
}

// ------------------------------------------------------------------- tools
export interface ToolSummary {
  name: string
  description: string
}

export interface ToolsResponse {
  tools: ToolSummary[]
}

// ------------------------------------------------------------------ agents
export const AGENT_SKILLS = [
  'explain_metric',
  'compare_periods',
  'breakdown_by',
  'graph_context',
  'evidence_search',
] as const

export type AgentSkill = (typeof AGENT_SKILLS)[number]

export interface SkillDefinition {
  id: string
  name?: string
  label?: string
  description: string
  builtin: boolean
  source?: string
  kind?: string
  metric?: string
  dimension?: string
  status?: string
}

export interface SkillsResponse {
  skills: SkillDefinition[]
}

export interface CertificationCheck {
  name: string
  passed: boolean
  detail: string
  severity: 'ok' | 'warning' | 'error' | string
}

export interface CertificationLayer {
  layer: string
  status: 'pass' | 'warn' | 'fail' | string
  passed: number
  total: number
  checks: CertificationCheck[]
}

export interface GuardrailSuggestion {
  id: string
  label: string
  instruction: string
  enabled: boolean
  source: string
}

export interface SourceGuardrailsResponse {
  source_id: string
  rules: GuardrailSuggestion[]
}

export interface GuardrailSuggestResponse {
  guardrails: GuardrailSuggestion[]
  configured: boolean
}

export interface CertificationResponse {
  source: string
  certified: boolean
  status: 'pass' | 'warn' | 'fail' | string
  generated_at: string
  metric_used?: string | null
  layers: CertificationLayer[]
  /** True when the server answered from its per-source cache. */
  cached?: boolean
  checked_at?: string
}

export interface Agent {
  id: string
  name: string
  purpose?: string
  problem_statement?: string
  instructions?: string
  metrics?: string[]
  /** Canonical source scope. Older payloads may only carry `source`. */
  sources?: string[]
  source?: string
  source_id?: string
  source_scope?: string
  guardrails?: string[]
  skills?: string[]
  status?: string
  published?: boolean
  preset?: string
  created_at?: string
  updated_at?: string
}

export interface AgentsResponse {
  agents: Agent[]
}

export interface AgentDraft {
  name: string
  purpose: string
  problem_statement: string
  instructions: string
  sources: string[]
  metrics: string[]
  guardrails: string[]
  skills: string[]
  preset?: string
}

export interface AgentPreset {
  id: string
  title: string
  job: string
  layers: Array<'ontology' | 'graph' | 'semantic' | 'context'>
  tools: string[]
  guardrails: string[]
  output: string
  examples: string[]
}

export interface PreviewRequest {
  question: string
}

export interface PreviewResponse {
  answer: AgentAnswer
  evidence?: Evidence
  latency_ms?: number
  preset?: string
  answerable?: Answerable
  receipt?: Receipt
}

// ------------------------------------------------------- agent connections
export interface AgentKey {
  id: string
  prefix: string
  label: string
  created_at: string
  last_used_at: string | null
  revoked: boolean
  revoked_at?: string | null
}

export interface AgentKeysResponse {
  keys: AgentKey[]
}

/** Returned once, when a key is issued. The secret is never shown again. */
export interface IssuedKey {
  id: string
  key: string
  prefix: string
  label: string
  created_at: string
}

export interface AgentCall {
  id: string
  tool: string
  summary: string
  ok: boolean
  error: string | null
  latency_ms: number | null
  created_at: string
}

export interface AgentUsageResponse {
  calls: AgentCall[]
}

export interface AgentConnection {
  agent_id: string
  name: string
  mcp_url: string
  server_name: string
  scope: { sources: string[]; metrics: string[] }
  tools: string[]
  snippets: {
    claude_desktop: string
    cursor: string
    curl: string
    powershell: string
    claude_code: string
  }
}

// ------------------------------------------------------------------ answers
export interface AnswerSections {
  summary?: string
  cause?: string
  impact?: string
  recommendation?: string
  [key: string]: unknown
}

export type AgentAnswer = string | AnswerSections

/** A fact as returned in agent evidence; tolerant of legacy string facts. */
export interface EvidenceFact {
  text?: string
  label?: string
  value?: unknown
  citation?: string
  provenance?: string
  as_of?: string | null
  [key: string]: unknown
}

export interface TraceStep {
  tool?: string
  name?: string
  args?: unknown
  result?: unknown
  args_summary?: string
  result_summary?: string
  latency_ms?: number
  [key: string]: unknown
}

export interface SourceRecord {
  table?: string
  columns?: string[]
  rows?: Array<Record<string, unknown>>
  redacted_columns?: string[]
}

export interface PriorEvidence {
  metric?: string
  title?: string
  prior?: number | null
  current?: number | null
  change?: number | null
  change_pct?: number | null
  prior_window?: { from?: string; to?: string }
  current_window?: { from?: string; to?: string }
}

export interface EvidenceLineage {
  definitions?: Array<{ metric?: string; definition?: Record<string, unknown> }>
  sql?: string[]
}

export interface Evidence {
  facts?: Array<EvidenceFact | string>
  trace?: TraceStep[]
  sources?: string[]
  confidence?: number
  relationships?: unknown[]
  source_records?: SourceRecord[]
  prior_evidence?: PriorEvidence[]
  lineage?: EvidenceLineage
  [key: string]: unknown
}

export interface AskResponse {
  run_id: string
  question?: string
  answer: AgentAnswer
  evidence: Evidence
  sources?: string[]
  latency_ms?: number
}

export type RunResponse = AskResponse

// ------------------------------------------------------- context factory
export interface FactoryAssetCounts {
  total: number
  by_status: Record<string, number>
  by_kind: Record<string, number>
}

export interface FactoryConsumer {
  id: string
  name: string
  kind: string
  config?: Record<string, unknown>
}

export interface FactoryOverview {
  source: string
  quality: number
  grade: string
  assets: FactoryAssetCounts
  conflicts: number
  documents: number
  consumers: number
  consumer_list: FactoryConsumer[]
  generated_at: string
}

export interface ContextAsset {
  id: string
  kind: 'term' | 'metric' | 'relationship' | 'policy' | 'hierarchy' | string
  name: string
  description: string
  source: string
  owner: string
  status: 'draft' | 'review' | 'approved' | 'deprecated' | string
  version: number
  data: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface AssetVersion {
  asset_id: string
  version: number
  snapshot: Record<string, unknown>
  status: string
  created_at: string
}

export interface FactoryAssetDetail {
  asset: ContextAsset
  versions: AssetVersion[]
}

export interface FactoryQualityDimension {
  dimension: string
  label: string
  passed: number
  total: number
  points: number
  score: number
}

export interface FactoryQualityGap {
  dimension: string
  points: number
  message: string
}

export interface FactoryQualityAsset {
  id: string
  kind: string
  name: string
  status: string
  owner: string
  score: number
  max: number
  checks: Record<string, boolean>
  gaps: FactoryQualityGap[]
}

export interface FactoryQualityReport {
  source: string
  score: number
  grade: string
  assets: FactoryQualityAsset[]
  dimensions: FactoryQualityDimension[]
  gap_count: number
  top_gaps: FactoryQualityGap[]
  generated_at: string
}

export interface FactoryConflictAsset {
  id?: string
  kind?: string
  name?: string
  status?: string
  description?: string
  owner?: string
  source?: string
  sql?: string
}

export interface FactoryConflict {
  id: string
  severity: string
  type: string
  title: string
  detail: string
  assets: FactoryConflictAsset[]
  recommendation: string
  document?: {
    id: string
    name: string
    path: string
    proposal: string
  }
}

export interface FactoryImpactNode {
  id: string
  label: string
  type: string
  kind?: string
  status?: string
  detail?: string
  relation?: string
}

export interface FactoryImpactEdge {
  source: string
  target: string
  relation: string
}

export interface FactoryImpact {
  asset: ContextAsset
  nodes: FactoryImpactNode[]
  edges: FactoryImpactEdge[]
  impacted: FactoryImpactNode[]
  summary: { total: number; agents: number; metrics: number; interfaces: number }
}

export interface FactoryDocument {
  id: string
  name: string
  path: string
  content_hash?: string
  status: string
  proposals?: Array<{ term?: string; definition?: string; origin?: string }>
  proposal_count?: number
  owner?: string
  created_at?: string
}

export interface FactoryDiscovery {
  source: string
  documents: FactoryDocument[]
  proposals: Array<{
    term: string
    definition: string
    origin: string
    document_id: string
    document_name: string
    owner: string
  }>
  total: number
}

export interface FactoryApplyResult {
  created: ContextAsset[]
  skipped: Array<{ term: string; reason: string; asset_id?: string }>
  created_count: number
  skipped_count: number
}

// --------------------------------------------- phases 4-6: ground/validate/learn
export interface GlossaryTerm {
  id: string
  kind: 'term' | 'metric' | string
  name: string
  description: string
  status: string
  owner: string
  version?: number
  synonyms: string[]
  columns: string[]
  table?: string | null
  metric_name?: string | null
  updated_at?: string
}

export interface GlossaryResponse {
  source: string
  terms: GlossaryTerm[]
}

export interface GlossaryUpdate {
  synonyms?: string[]
  columns?: string[]
  description?: string
}

export interface ValidationCheck {
  name: string
  passed: boolean
  detail: string
  severity: 'ok' | 'warning' | 'error' | string
}

export interface ValidationResult {
  status: 'pass' | 'warn' | 'fail' | string
  checks: ValidationCheck[]
  tables: string[]
  metric: string | null
  certified: { metric: string; value_expr: string; filters: string[]; measures: string[] } | null
  suggestion: string
}

export type FeedbackKind = 'wrong_number' | 'wrong_definition' | 'missing_context' | 'other' | 'proposal'

export interface FeedbackSubmit {
  source: string
  question: string
  correction: string
  kind: FeedbackKind
  answer?: string
  metric?: string | null
  agent_id?: string | null
}

export interface FeedbackItem {
  id: string
  status: string
  review_kind: string
  source: string
  question: string
  answer: string
  correction: string
  kind: FeedbackKind
  metric: string | null
  agent_id: string | null
  submitted_by?: string
  created_at: string
  /** Set on Steward proposals. */
  proposal?: { type: 'synonym'; synonym: string; metric: string } | { type: 'note'; text: string } | null
  /** Set on a decision: what was applied, if anything. */
  applied?: string | null
}

export interface MetricUsage {
  metric: string
  calls: number
  agents: number
  last_used_at: string
}

// ------------------------------------------------ ontology accelerator (/api/eo)
export type EoRole = 'source_system' | 'mdm_hub' | 'data_mart' | 'reference'

export interface EoSource {
  source_id: string
  role: EoRole
  owner_team: string
  cadence_days: number
}

export interface EoOntology {
  id: string
  name: string
  problem: string
  domain: string
  questions: string[]
  created_at: string
  sources: EoSource[]
  version?: number | null
  maturity?: number
}

export type EoStatus = 'proposed' | 'approved' | 'rejected'

export interface EoItem<P = Record<string, unknown>> {
  kind: string
  key: string
  payload: P
  status: EoStatus
  confidence: number | null
  evidence: string[]
  owner: string
  updated_at: string
}

export type EoStepStatus = 'done' | 'review' | 'ready' | 'waiting'

export interface EoStep {
  id: string
  title: string
  level: number
  what: string
  kinds: string[]
  status: EoStepStatus
  items: number
  pending: number
}

export interface EoFinding {
  key: string
  type: string
  column: string
  detail: string
  status: EoStatus
  [extra: string]: unknown
}

export interface EoCheck {
  name: string
  passed: boolean
  detail: string
}

export interface EoLevel {
  level: number
  name: string
  passed: boolean
  checks: EoCheck[]
}

export interface EoMaturity {
  ontology: string
  level: number
  level_name: string
  levels: EoLevel[]
  next_steps: string[]
}

export interface EoVersion {
  version: number
  published_at: string
  by: string
  notes: string
}

export interface EoState {
  ontology: EoOntology
  steps: EoStep[]
  counts: Record<string, Record<EoStatus, number>>
  findings: EoFinding[]
  versions: EoVersion[]
  roles: Array<{ user: string; role: string }>
  maturity: EoMaturity
}

export interface EoVersionInfo {
  ontology: string
  version: number
  published_at: string
  published_by: string
  notes: string
  counts: Record<string, number>
  versions: number[]
}

export interface EoDiff {
  from: number
  to: number
  added: Array<{ kind: string; key: string }>
  removed: Array<{ kind: string; key: string }>
  changed: Array<{ kind: string; key: string }>
}

export interface EoMapNode {
  id: string
  type: 'concept' | 'table' | 'hierarchy'
  label: string
  status?: EoStatus
  tier?: string | null
  owner?: string
  description?: string
  source?: string
  master?: boolean
}

export interface EoMapEdge {
  from: string
  to: string
  type: 'member' | 'relationship' | 'hierarchy'
  label: string
  detail?: string
}

export interface EoMap {
  nodes: EoMapNode[]
  edges: EoMapEdge[]
}

export interface EoGoldenValue {
  value: unknown
  source: string
  rule: string
  alternatives: Record<string, string>
}

export interface EoEntity {
  concept: string
  entity_id: string
  records: Record<string, string[]>
  methods: Record<string, { method: string; score: number }>
  golden: Record<string, EoGoldenValue>
}

export interface EoDriftChange {
  type: string
  table: string | null
  column: string | null
  detail: string
  suggestion: string
  [extra: string]: unknown
}

export interface EoDrift {
  version: number
  checked_at: string
  changes: EoDriftChange[]
}

export interface EoJob {
  id: string
  status: 'running' | 'done' | 'failed'
  label: string
  steps: Array<{ t: number; text: string }>
  result: Record<string, unknown> | null
  error: string | null
  elapsed_s: number
}

export interface EoIntake {
  id: string
  name: string
  problem: string
  domain: string
  questions: string[]
  sources: EoSource[]
}

export interface EoAuditEntry {
  kind: string
  key: string
  decision: string
  by: string
  note: string
  at: string
}

/* ------------------------------------------------------------------
 * The simple ontology flow (/api/onto): connect -> ontology -> use it.
 * ------------------------------------------------------------------ */
export type OntoCheck = 'verified' | 'conflict' | 'unchecked'
export type OntoSetBy = 'you' | 'metadata' | 'ai' | 'engine' | 'standard' | 'customer'

export interface OntoField {
  key: string
  table: string
  column: string
  label: string
  meaning: string
  role: string
  role_label: string
  unit: string | null
  type: string
  by: OntoSetBy
  check: OntoCheck
  proof: string
  confidence: number
  links_to: string | null
  /** The kind of personal data ("Email", "Phone number"...), when the field holds it. */
  personal?: string | null
  /** Review by exception: which group the claim is in, and whether it is in the spot-check sample. */
  review?: OntoReviewStatus
  spot_check?: boolean
  /** Person certified this column attribute for agents / Ask. */
  certified?: boolean
  certified_at?: string | null
  certified_by?: string | null
}

export interface OntoProcessEdge {
  predicate: 'produces' | 'uses' | string
  activity_id: string
  activity_name: string
  stage?: string
}

export interface OntoThing {
  key: string
  name: string
  description: string
  by: OntoSetBy
  /** The icon name for this kind of thing (ontology/look.py). */
  icon?: string
  /** The field a person chose as this thing's readable name, if any. */
  name_field?: string | null
  tables: string[]
  records: number
  fields: OntoField[]
  /** Person certified this term for agents and Ask. */
  certified?: boolean
  certified_at?: string | null
  certified_by?: string | null
  process_activity?: string | null
  process_stage?: string | null
  process_predicate?: string | null
  process_edges?: OntoProcessEdge[]
  /** Interface keys this thing implements (shared contracts). */
  implements?: string[]
}

export interface OntoInterfaceProp {
  name: string
  role?: string
}

/** Shared contract things can implement (Building ← Restaurant, Office…). */
export interface OntoInterface {
  key: string
  name: string
  description: string
  properties: OntoInterfaceProp[]
  required_links: string[]
  locked: boolean
  locked_at?: string | null
  locked_by?: string | null
  implements: string[]
  by?: string
  updated_at?: string | null
}

/** DRY / rule-of-three suggestion from near-duplicate things. */
export interface OntoDrySuggestion {
  id: string
  kind: 'interface' | 'merge'
  score: number
  things: Array<{ key: string; name: string }>
  shared_fields: string[]
  shared_links: string[]
  proposed_interface: string | null
  reason: string
}

export interface OntoProcessLink {
  key: string
  thing: string
  thing_key?: string
  predicate: string
  activity_id?: string
  activity_name?: string
  stage?: string
  check?: OntoCheck
  proof?: string[]
}

export interface OntoLink {
  key: string
  from_thing: string
  to_thing: string
  from: string
  to: string
  cardinality: string
  label: string
  match: number | null
  declared?: string | null
  proof: string[]
  /** Knowledge-graph links: the verb, the relation name and how many triples. */
  verb?: string | null
  relation?: string | null
  triples?: number | null
  check?: OntoCheck
  review?: OntoReviewStatus
  spot_check?: boolean
  /** True when the link was measured / verified against live data. */
  data_proved?: boolean
}

export interface OntoCalculation {
  key?: string
  name: string
  expression: string
  description?: string
  thing: string
  thing_key?: string
  status?: 'draft' | 'certified' | 'imported' | string
  certified_at?: string | null
  certified_by?: string | null
  validated?: boolean
  source?: 'term' | 'metadata' | string
}

export type OntoReviewStatus = 'needs_you' | 'confirmed' | 'disagrees' | 'set_by_you' | 'approved' | 'rejected'

export type OntoReviewCounts = Record<OntoReviewStatus, number> & { spot_checks: number }

export interface OntoReviewCard {
  target: string
  kind: 'field' | 'link'
  thing: string
  title: string
  column: string
  /** unproven: nothing in the data can settle it; spot_check: the data confirmed it, a person samples it. */
  why: 'unproven' | 'spot_check'
  evidence: { check: OntoCheck; proof: string; records?: number; match?: number | null }
  claim: { label: string; meaning?: string; role?: string; links_to?: string | null; by?: string }
  impact: number
}

export interface OntoReviewStats {
  decisions: number
  approved: number
  rejected: number
  acceptance_pct: number | null
  spot_checked: number
  checks_wrong_pct: number | null
}

export interface OntoReviewQueue {
  ontology: string
  counts: OntoReviewCounts
  cards: OntoReviewCard[]
  stats: OntoReviewStats
  rejected_links: OntoLink[]
}

/** A decision's answer: the new queue plus the whole ontology, so the screen redraws once. */
export type OntoReviewResult = Omit<OntoReviewQueue, 'ontology'> & {
  ontology: OntoView
  decided?: string[]
  version?: number | null
}

export interface OntoNote {
  key: string
  text: string
  by: string
  at: string
  method: 'ai' | 'rules'
  reply: string
  changes: Array<Record<string, string>>
}

export interface OntoAi {
  configured: boolean
  model: string
  samples_per_column: number
}

export interface OntoSummary {
  things: number
  fields: number
  links: number
  checks: Record<OntoCheck, number>
  by: Partial<Record<OntoSetBy, number>>
  review?: OntoReviewCounts
  confirmed_pct?: number
  certified_things?: number
  certified_fields?: number
  process_edges?: number
  sql_attributes?: number
  interfaces?: number
}

export interface OntoBuilt {
  at: string
  seconds: number
  version: number
  ai: { used: boolean; calls: number; errors: string[]; model: string | null }
  /** Knowledge graphs: rarer relations counted but not listed as links. */
  hidden_relations?: number
  hidden_triples?: number
}

export interface OntoView {
  id: string
  name: string
  domain: string
  problem: string
  created_at: string
  sources: string[]
  metadata: string[]
  version: number | null
  published_at: string | null
  built: OntoBuilt | null
  /** How it was built: from the data, from your ontology exactly, or keys only. */
  mode?: OntoBuildMode
  summary: OntoSummary
  things: OntoThing[]
  links: OntoLink[]
  /** Links a person rejected: no layer joins records through them. */
  rejected_links?: OntoLink[]
  /** Typed Process uses/produces edges after remap. */
  process_links?: OntoProcessLink[]
  hierarchies: Array<{ thing: string; levels: string[]; proof: string[] }>
  calculations: OntoCalculation[]
  notes: OntoNote[]
  findings: Array<{ type: string; detail: string }>
  /** Shared contracts; things list which ones they implement. */
  interfaces?: OntoInterface[]
  ai: OntoAi
  roles: Record<string, string>
}

export type OntoListRow = Pick<OntoView, 'id' | 'name' | 'domain' | 'sources' | 'metadata'
  | 'version' | 'published_at' | 'summary' | 'created_at'>

export interface OntoListResponse {
  ontologies: OntoListRow[]
  ai: OntoAi
  roles: Record<string, string>
}

export type OntoBuildMode = 'data' | 'model' | 'keys'

export interface OntoBuildRequest {
  name: string
  sources: string[]
  paths: Array<{ path: string; name?: string }>
  metadata: string[]
  domain?: string
  problem?: string
  mode?: OntoBuildMode
  /** A reference terminology repository to start from, e.g. "cpg_personal_care". */
  repository?: string | null
  /** The customer's own glossary (plain text); their definitions win over the standard. */
  customer_glossary?: string | null
  /** How this organisation works (plain-text process notes). */
  customer_process?: string | null
  /** Local paths to process docs (.md / .txt / …) merged with customer_process. */
  process_paths?: string[]
  /** Pasted warehouse / BI query history for join + measure mining. */
  query_history?: string | null
  /** Paths to .sql / .log / .json query-history exports. */
  query_history_paths?: string[]
}

export interface IndustryProcessActivity {
  id: string
  name: string
  synonyms?: string[]
  definition?: string
  stage?: string
  order?: number
  owner?: string
  inputs?: string[]
  outputs?: string[]
  relationships?: Array<{ predicate: string; target: string }>
}

export interface IndustryProcessPreview {
  industry: string
  meta: Record<string, unknown>
  activities: IndustryProcessActivity[]
}

/** A reference terminology repository offered at ontology creation. */
export interface OntoAlignment {
  repository: string | null
  /** Store key for the foundation API, e.g. "cpg_personal_care". Not the display label. */
  repository_key?: string | null
  concepts_matched: number
  concepts_total: number
  links_expected: number
  links_present: number
  links_missing: Array<{ predicate: string; from: string; to: string; text: string }>
  fit_pct: number | null
}

export interface KnowledgeRepository {
  name: string
  domain: string
  function: string
  subdomain: string
  version: number
  concepts: number
  description: string
}

export interface OntoContextResult {
  changes: Array<Record<string, string>>
  reply: string
  method: 'ai' | 'rules'
  version: number | null
  ontology: OntoView
  /** Business words the semantic layer learned from the note. */
  learned?: Array<{ word: string; metric: string }>
}

/** note: Add context · ask: questions · metric: define in words · search: values to find. */
export type SuggestKind = 'note' | 'ask' | 'metric' | 'search'

export interface OntoSuggestion {
  text: string
  /** The fact from the data behind it. */
  why: string
}

export interface OntoSuggestions {
  suggestions: OntoSuggestion[]
  method: 'ai' | 'data'
}

export interface OntoFieldEdit {
  key: string
  label?: string
  meaning?: string
  role?: string
  unit?: string
}

export interface OntoUse {
  ontology: string
  version: number | null
  nexus: { url: string; excel: string; tables: string[]; power_query: string;
    contract: Record<string, string[]> }
  agents: { mcp_url: string; tool: string; arguments: Record<string, string>;
    claude_code: string; keys: string }
  files: { json: string; model: string; ossie: string; owl: string; shacl: string; git_zip: string }
}

/** Ontology Ask: explain / query from this ontology only (never Semantic/Context/rules). */
export interface OntoAsk {
  ontology: string
  version: number | null
  question: string
  coverage: number
  things: string[]
  unknown_words: string[]
  answerable: boolean
  /** explain | query | out_of_scope — SQL/table only for query. */
  mode?: 'explain' | 'query' | 'out_of_scope'
  sql: string | null
  explanation: string
  columns: string[]
  rows: Array<Array<string | number | boolean | null>>
  row_count: number
  truncated: boolean
  seconds?: number
  repaired: boolean
  fields_used: Array<{ column: string; label: string; role: string; unit: string | null;
    check: OntoCheck; proof: string }>
  checks: Array<{ name: string; passed: boolean; detail: string; severity: string }>
  note: string
  rules_cited?: string[]
  /** Matched knowledge-graph records when the question names entities. */
  records?: Array<{ set: string; key: string; thing: string; label: string }>
  /** Certified metric used for the number, when any. */
  metric?: { name: string; title: string; owner?: string | null } | null
  /** Short proven facts cited in the answer. */
  facts?: Array<{ text: string; source: string; citation: string }>
  /** Which layers contributed. */
  layers_used?: Array<{ layer: string; what: string }>
  /** How the answer was formed — shown inline under the question. */
  thinking?: Array<{ title: string; detail: string; status?: 'ok' | 'warn' | 'todo' }>
  /** Structured answer blocks (headings change with the data). */
  sections?: Array<{ title: string; summary?: string; bullets?: string[] }>
  /** Optional artifacts the user can request after the text answer. */
  offers?: { table?: boolean; sql?: boolean; chart?: boolean }
  /** Data-driven title for the answer card. */
  headline?: string
  answer_status?: string
  /** Short supporting line under the headline answer. */
  detail?: string
  /** high | medium | low — after validation against live evidence. */
  confidence?: 'high' | 'medium' | 'low'
  /** data | ai_checked | facts | catalogue | records | none */
  answer_source?: string
}

// ---------------------------------------------------- knowledge graph tool
/** One entity: which entity set (a table of a thing, or `graph:<source>`) and its id. */
export interface KgRef {
  set: string
  key: string
}

export interface KgHealth {
  severity: 'warning' | 'info'
  kind: 'broken_link' | 'hub' | 'unused' | 'isolated'
  text: string
  link?: string
  entity?: KgRef
}

export interface KgConnectionStat {
  key: string
  label: string
  from_thing: string
  to_thing: string
  connections: number
  orphans: number
  missing: number
  parents: number
  parents_used: number
  declared?: string | null
  busiest?: { key: string; count: number }
}

export interface KgSchemaTable {
  thing: string
  table: string
  rows: number | null
  key: string[] | null
  columns: string[]
  graph?: boolean
}

/** Real records and their links, for the graph picture. */
export interface KgPicture {
  nodes: Array<KgRef & { id: string; thing: string; label: string | null }>
  edges: Array<{ id: string; source: string; target: string; label: string }>
}

/** The globe picture: records from every kind of thing, with real totals. */
export interface KgGlobe extends KgPicture {
  things: Array<{ thing: string; records: number; shown: number }>
}

/** A business rule: plain words, the check Strata read from them, and what the data says. */
export interface BizRule {
  id: string
  ontology: string
  text: string
  spec: {
    type: 'required' | 'range' | 'allowed' | 'unique' | 'exists' | 'excluded'
    field: string
    thing: string
    label: string
    column: string
    values?: string[]
    min?: number
    max?: number
    strict_min?: boolean
    strict_max?: boolean
  }
  status: 'proposed' | 'active' | 'retired'
  owner: string | null
  by: string
  decided_by: string | null
  created_at: string
  updated_at: string
  result: {
    checked?: number
    failed?: number
    passed_pct?: number
    affected?: number
    share_pct?: number
    examples?: Array<{ record: string | null; value: string | null }>
    at?: string
    error?: string
  }
}

export interface RulesListing {
  ontology: string
  rules: BizRule[]
  suggestions: Array<{ text: string; why: string; broken: number; spec: { type: string; field: string } }>
  conflicts: Array<{ rule: string; rule_text: string; metric: string; title: string; certified: boolean; text: string }>
  summary: { active: number; proposed: number; failing: number }
}

export type ImpactKind = 'field' | 'metric' | 'thing' | 'rule'

/** What depends on a field, metric, thing or rule, across every layer. */
export interface ImpactResult {
  ontology: string
  target: { kind: ImpactKind; key: string; title: string }
  summary: string
  total: number
  tell: string[]
  groups: Array<{ layer: string; title: string; items: Array<{ text: string; detail: string; ref: string }> }>
}

export type TrustLayer = 'ontology' | 'graph' | 'semantic' | 'context'

/** Why a layer can be trusted: the data's proof beside the people's knowledge. */
export interface LayerTrust {
  ontology: string
  layer: TrustLayer
  proof: { headline: string; steps: Array<{ title: string; text: string; status: 'ok' | 'warn' | 'todo' }> }
  people: {
    headline: string
    counts: Array<{ label: string; value: number }>
    recent: Array<{ text: string; by: string | null; at: string | null }>
    missing: Array<{ text: string; where: string }>
  }
}

export interface KgOverview {
  ontology: { id: string; name: string; version?: number }
  schema: KgSchemaTable[]
  summary: {
    entities: number
    connections: number
    things: number
    link_types: number
    broken_links: number
    connected_pct: number
  }
  things: Array<{ thing: string; entities: number; tables: string[]; icon?: string }>
  connections: KgConnectionStat[]
  graphs: Array<{
    source: string
    entities: number
    connections: number
    unconnected: number
    busiest: Array<{ key: string; label: string | null; degree: number }>
  }>
  health: KgHealth[]
}

export interface KgHit extends KgRef {
  thing: string
  label: string | null
  icon?: string
  /** Which field matched when it was not the id or name, e.g. "City: sao paulo". */
  matched?: string
}

export interface KgSearch {
  query: string
  results: KgHit[]
}

export interface KgSameAs {
  thing: string
  key: string
  canonical: string
  members: string[]
  resolved: boolean
  links: Array<{
    a_key: string
    b_key: string
    status: string
    method?: string | null
    confidence?: number | null
    decided_by?: string | null
  }>
}

export interface KgEntity extends KgRef {
  thing: string
  label: string | null
  /** One plain sentence about this record, built from its own values. */
  summary?: string
  icon?: string
  /** Approved same-as cluster — sticks for Semantic / Context counts. */
  same_as?: KgSameAs
  fields: Array<{
    column: string
    label: string
    role: string | null
    unit: string | null
    personal: string | null
    value: string | number | boolean | null
  }>
  connections: Array<{
    link: string
    direction: 'in' | 'out'
    text: string
    thing: string | null
    set: string
    count: number
    items: Array<KgRef & { label: string | null }>
    broken?: boolean
    value?: string | number | null
    /** Which role the link plays ("Bill-To Customer") when there is more than one way. */
    role?: string | null
  }>
}

/** One page of the records linked to a record through one link (drill-down). */
export interface KgConnectionPage {
  link: string
  direction: 'in' | 'out'
  thing: string
  role: string | null
  total: number
  matching: number
  offset: number
  items: Array<KgRef & { label: string | null }>
}

export interface KgStep extends KgRef {
  thing: string
  label: string | null
  via: string | null
}

export interface KgPath {
  found: boolean
  hops?: number
  steps?: KgStep[]
  text?: string
  hops_searched?: number
}

// ---------------------------------------------------------------- context tool
export interface CtxFact {
  n?: number
  text: string
  citation: string | null
  kind: string
  source: string
  reason?: string
}

export interface CtxBuild {
  /** Set when the question could not be answered: it is logged as a gap to fix. */
  gap?: { reason: string; label: string; detail: string } | null
  ontology: { id: string; name: string; version?: number }
  data_as_of: string | null
  question: string
  context: string
  timings_ms: Record<string, number>
  /** Same chat layout as Ontology Ask. */
  explanation?: string
  headline?: string
  detail?: string
  sections?: Array<{ title: string; summary?: string; bullets?: string[] }>
  layers_used?: Array<{ layer: string; what: string }>
  steps: {
    understand: {
      records: Array<KgHit & { phrase: string }>
      things: Array<{ name: string; why: string }>
      fields: Array<{ key: string; label: string; thing: string; why: string }>
      values: Array<{ phrase: string; value: string; label: string; thing: string; set: string; column: string; records: number }>
      unknown: string[]
      ambiguous: Array<{ phrase: string; things: string[] }>
      coverage: number
    }
    follow: {
      walks: Array<{
        from: KgRef & { label: string; thing: string }
        steps: Array<{ hop: number; reached: Array<{ thing: string; count: number; via: string }>; by_link?: Array<{ link: string; count: number }> }>
        records: number
      }>
      bridges: string[]
      in_scope: string[]
      joins: string[]
      not_looked_at: string[]
    }
    facts: {
      considered: number
      kept: CtxFact[]
      dropped: CtxFact[]
      quarantined: Array<{ what: string; why: string }>
      chars: number
      budget_chars: number
      sql?: string | null
      table?: { columns: string[]; rows: Array<Array<string | number | null>> } | null
    }
    answer: {
      status: 'answered' | 'not_enough' | 'unverified' | 'no_ai' | 'ai_busy' | 'ai_error'
      text: string
      cited: number[]
      warning?: string
      unsupported_numbers?: number[]
    }
  }
}

export interface CtxChart {
  id: string
  kind: 'bar' | 'line'
  title: string
  subtitle?: string
  x: string[]
  y: number[]
  y_label: string
  horizontal?: boolean
  question: string
}

export interface CtxInsights {
  ontology: { id: string; name: string }
  kpis: Array<{ label: string; value: number; unit?: string | null; question: string }>
  charts: CtxChart[]
  questions: string[]
}

/** Visual context graph — entities, actions, events, results. */
export interface CtxSeedFact {
  text: string
  kind?: string
  source?: string
  citation?: string
}

export interface CtxGraphNode {
  id: string
  label: string
  kind: 'entity' | 'event' | 'action' | 'result' | string
  detail?: string
  question?: string
  weight?: number
  seed_facts?: CtxSeedFact[]
  thing?: string
  period?: string
  value?: number
}
export interface CtxGraphLink {
  source: string
  target: string
  label: string
  kind?: string
}
export interface CtxGraphOverview {
  ontology: { id: string; name: string }
  summary: {
    entities: number
    events: number
    actions: number
    results: number
    links: number
  }
  nodes: CtxGraphNode[]
  links: CtxGraphLink[]
  questions: string[]
}

// ---------------------------------------------------------------- semantic tool
export interface SemCard {
  name: string
  title: string
  status: 'certified' | 'proposed' | 'retired'
  value: number | null
  unit: string | null
  format: string | null
  trend: Array<{ period: string; value: number | null }>
  thing: string | null
  synonyms: string[]
  drift: string[]
  owner: string | null
  dims: Array<{ name: string; label: string; thing: string }>
  words: string | null
  /** A people-written meaning specific to this company (differs from the usual one), if any. */
  company_meaning?: string | null
  /** False when overview skipped a full-table scan on a huge source. */
  live?: boolean
}

export interface SemDecision {
  word: string
  question: string
  sampled?: boolean
  candidates: Array<{
    name: string
    title: string
    value: number | null
    words: string | null
    thing: string | null
    sampled?: boolean
  }>
}

export interface SemOverview {
  ontology: { id: string; name: string }
  decisions: SemDecision[]
  metrics: SemCard[]
  summary: { certified: number; proposed: number; drift: number; live_values?: number }
}

export interface SemDetail extends SemCard {
  by: string | null
  /** True when value / breakdown came from a capped sample (huge tables). */
  sampled?: boolean
  breakdown: { by: string; rows: Array<[string | number | null, number | null]>; sampled?: boolean } | null
  receipt: {
    words: string
    formula: string
    filters: string[]
    joins: string[]
    safe_joins: string
    time: string | null
    owner: string | null
    certified_at: string | null
    certified_by: string | null
    note: string | null
    /** When approved same-as links exist for this metric's thing. */
    same_as?: string | null
    sql: string
  }
  verified: Array<{ key: string; question: string; metric: string; passed: boolean; why: string | null }>
}


// ------------------------------------------------------- ontology agents
/** How an agent answers (agent/catalog.py KINDS). */
export type OntoAgentKind = 'guide' | 'investigator' | 'metric' | 'insight' | 'trust' | 'steward' | 'privacy'

export interface OntoAgent {
  id: string
  ontology: string
  name: string
  kind: OntoAgentKind
  kind_title: string
  builtin: boolean
  /** The built-in this one was copied from. */
  base: string | null
  status: 'active' | 'retired'
  version: number
  job: string
  /** Why the data has this agent (built-ins). */
  why: string
  layers: string[]
  tools: string[]
  guardrails: string[]
  scope: { things: string[]; metrics: string[] }
  examples: Array<{ text: string; why: string }>
  instructions: string
  updated_at: string
}

export interface OntoAgentKindInfo {
  kind: OntoAgentKind
  title: string
  layers: string[]
  guardrails: string[]
}

export interface OntoAgentsList {
  ontology: string
  builtin: OntoAgent[]
  mine: OntoAgent[]
  kinds: OntoAgentKindInfo[]
  /** What an agent may be scoped to. */
  things: string[]
  metrics: Array<{ name: string; title: string; certified: boolean }>
}

export interface OntoAgentBody {
  name?: string
  kind?: OntoAgentKind
  job?: string
  instructions?: string
  scope?: { things: string[]; metrics: string[] }
  examples?: string[]
}

export interface OntoAgentAnswer {
  agent_id: string
  agent: string
  kind: OntoAgentKind
  question: string
  answer: { headline: string; text: string; confidence: 'high' | 'medium' | 'low' }
  answerable: { verdict: 'yes' | 'partial' | 'no'; reason: string; nearest: string | null }
  used: Array<{ layer: string; what: string }>
  facts: Array<{ text: string; source: string; citation: string }>
  table: { columns: string[]; rows: Array<Array<string | number | null>> } | null
  records: Array<{ set: string; key: string; thing: string; label: string }>
  proposal: { text: string; changes: Array<{ what: string; change: string }>; apply: string } | null
  metric: { name: string; title: string; owner: string | null } | null
  sql: string | null
  latency_ms: number
}

export interface OntoAgentConnection {
  mcp_url: string
  tools: string[]
  claude_code: string
  claude_desktop: unknown
  cursor: unknown
  curl: string
}

/* ------------------------------------------------ Report check (Context) */
export type CheckVerdict = 'pass' | 'wrong' | 'unit' | 'no_number' | 'refused_ok' | 'should_refuse' | 'error'

export interface ReportCheck {
  id: string
  question: string
  phrasings: string[]
  expected: number | null
  row_label: string | null
  unit: string | null
  digits: number
  refuse: boolean
  source: string | null
  created_at: string
}

export interface ReportCheckAnswer {
  phrasing: string
  got: number | null
  how: string
  verdict: CheckVerdict
  label: string
  certified: boolean
  metric: string | null
  silent: boolean
  sql: string | null
  ms: number
}

export interface ReportCheckSummary {
  checks: number
  asked: number
  passed: number
  accuracy_pct: number | null
  certified: { asked: number; pct: number | null }
  other: { asked: number; pct: number | null }
  refusals: { asked: number; pct: number | null }
  agreement_pct: number | null
  silent_wrong: number
  verdicts: Record<CheckVerdict, number>
  seconds?: number
}

export interface ReportCheckResult {
  id: string
  question: string
  expected: number | null
  unit: string | null
  row_label: string | null
  refuse: boolean
  source: string | null
  answers: ReportCheckAnswer[]
  passed: boolean
  agree: boolean
}

export interface ReportCheckOverview {
  checks: ReportCheck[]
  last_run: { id: string; at: string; summary: ReportCheckSummary; results: ReportCheckResult[] } | null
  history: Array<{ id: string; at: string; summary: ReportCheckSummary }>
  verdicts: Record<CheckVerdict, string>
}

export interface ReportCheckInput {
  question: string
  expected?: number | string | null
  row_label?: string | null
  unit?: string | null
  digits?: number | null
  refuse?: boolean
  phrasings?: string[]
  source?: string | null
}

/* ------------------------------------- Questions it could not answer */
export interface CtxGapGroup {
  key: string
  question: string
  count: number
  reason: string
  label: string
  detail: string
  things: string[]
  sources: string[]
  first: string
  last: string
  fix: { action: 'note' | 'metric'; text: string; note: string }
}

export interface CtxGaps {
  ontology: string
  total: number
  groups: CtxGapGroup[]
  reasons: Record<string, string>
}

/* ------------------------------------- Governed Domain / Process foundation */
export type KnowledgeStatus = 'Draft' | 'In Review' | 'Approved' | 'Published'
export type KnowledgeLayer = 'domain' | 'process'

export interface KnowledgeRel {
  predicate: string
  target: string
  direction?: string
  confidence?: number
}

export interface KnowledgeItem {
  id: string
  payload: Record<string, unknown>
  provenance: string[]
  relationships: KnowledgeRel[]
  approval_status: KnowledgeStatus
  version: number
  confidence: number
  owner: string
  created_by?: string
  updated_by?: string
  created_at?: string
  updated_at?: string
}

export interface KnowledgeFlow {
  stages: KnowledgeItem[]
  loops: Array<{ from: string; predicate: string; to: string; confidence?: number }>
}

export interface KnowledgeFoundation {
  repo: string
  label?: string
  description?: string
  domain: KnowledgeItem[]
  process: KnowledgeItem[]
  flow: KnowledgeFlow
}

export interface KnowledgeValidateIssue {
  code: string
  severity: 'error' | 'warning'
  layer?: string
  id?: string
  detail?: string
  message?: string
}

export interface KnowledgeValidateReport {
  ok: boolean
  issues: KnowledgeValidateIssue[]
  counts?: Record<string, number>
}

export interface KnowledgeVersionInfo {
  version: number
  published_at: string
  by_user?: string
  by?: string
  notes?: string
  items?: KnowledgeItem[]
}

export interface KnowledgeProposal {
  id: string
  payload: Record<string, unknown>
  provenance: string[]
  approval_status: KnowledgeStatus
  source_document?: string
}

export interface OntoGenerateConcept {
  id?: string
  label: string
  ontology_layer: string
  classification: string
  provenance: string[]
  approval_status?: string
  definition?: string
  relationships?: KnowledgeRel[]
}

export interface OntoGenerateDoc {
  concepts: OntoGenerateConcept[]
  process: Array<Record<string, unknown>>
  summary: Record<string, number>
  valid: boolean
  errors: string[]
  scope?: Record<string, unknown>
}

export interface KgValidateIssue {
  kind: string
  detail?: string
  message?: string
  text?: string
  edge?: string
}

export interface KgValidateReport {
  summary: {
    ok: boolean
    edges: number
    edges_sound: number
    edges_with_orphans?: number
    unresolved_references?: number
    resolved_references?: number
    duplicate_identities?: number
  }
  edges: Array<Record<string, unknown>>
  issues: KgValidateIssue[]
  identities?: Array<Record<string, unknown>>
}

/* ------------------------------------- Governed business Actions */
export type ActionIndustry = 'cpg' | 'pharma' | 'retail'
export type ActionOutcome = 'allowed' | 'denied' | 'needs_approval' | 'applied'

export interface ActionRule {
  effect: 'deny' | 'approval'
  when: string
  message: string
  role?: string
  policy?: string
}

export interface ActionDef {
  id: string
  label: string
  entity: string
  description: string
  runners: string[]
  set: Record<string, string | number>
  rules: ActionRule[]
  bound?: boolean
  thing?: string | null
  id_field?: string
  status_field?: string
  label_field?: string
}

export interface ActionPerson {
  id: string
  name: string
  role: string
}

export interface ActionRole {
  id: string
  label: string
}

export interface ActionListing {
  industry: ActionIndustry
  roles: ActionRole[]
  people: ActionPerson[]
  actions: ActionDef[]
  intro: string
}

export interface ActionOption {
  id: string
  label: string
  status?: string
}

export interface ActionOptions {
  entity: string
  bound: boolean
  thing?: string
  options: ActionOption[]
  message?: string
  id_field?: string
  label_field?: string
  status_field?: string
}

export interface ActionTraceEntry {
  effect: string
  when: string
  message: string
  role?: string
  policy?: string
  fired: boolean
}

export interface ActionResult {
  mode: 'dry_run' | 'run'
  industry: string
  action: ActionDef
  person: ActionPerson
  record: Record<string, unknown>
  record_id: string
  runner_ok: boolean
  outcome: ActionOutcome
  message: string
  needed_role?: string
  trace: ActionTraceEntry[]
  set?: Record<string, unknown>
  approval?: ActionApproval
}

export interface ActionApproval {
  id: string
  action_id: string
  action_label?: string
  record_id: string
  record_label?: string
  needed_role: string
  requested_by: string
  requested_by_role?: string
  status: string
  message?: string
  created_at?: string
  decided_by?: string
  decided_at?: string
  note?: string
}

export interface ActionApprovals {
  waiting: ActionApproval[]
  mine: ActionApproval[]
  decided: ActionApproval[]
}

export interface ActionAuditEntry {
  id: string
  industry: string
  action_id: string
  record_id: string
  outcome: string
  by: string
  role: string
  detail: Record<string, unknown>
  at: string
}

/* ------------------------------------- Ontology lifecycle + repository */
export type LifecycleState = 'draft' | 'in_review' | 'changes_requested' | 'certified' | 'published'
export type LifecycleAction = 'submit' | 'certify_self' | 'certify' | 'request_changes' | 'publish'

export interface LifecycleHistoryEntry {
  kind: string
  key: string
  decision: string
  by: string
  note: string
  at: string
}

export interface DataHealth {
  state: 'current' | 'stale' | 'unknown' | 'not_live'
  label: string
  data_changed?: boolean | null
  last_refresh?: string | null
  sources: Array<{
    source_id: string
    changed: boolean
    rows_then: number | null
    rows_now: number | null
    rows_delta: number | null
    built_at: string | null
    missing: boolean
  }>
}

export interface LifecycleRbac {
  role: string
  email: string
  open_access: boolean
  capabilities: string[]
  can_certify: boolean
  can_publish: boolean
  can_approve: boolean
  can_edit: boolean
}

export interface Lifecycle {
  ontology_id: string
  status: LifecycleState
  label: string
  recorded_status: LifecycleState
  note: string
  assigned_to: string
  submitted_by: string | null
  submitted_at: string | null
  review_note: string
  certified_by: string
  certified_at: string | null
  certify_note: string
  cert_mode: 'reviewer' | 'self' | 'legacy' | 'auto' | null
  live_version: number | null
  live_ref: string | null
  changes_since_live: { added: number; removed: number; changed: number; total: number }
  allowed: LifecycleAction[]
  owner: string
  /** Role + capability flags for certify / publish / approve. */
  rbac?: LifecycleRbac
  history: LifecycleHistoryEntry[]
  versions: Array<{ version: number; published_at: string; by: string; notes: string; state: string }>
  health: DataHealth
  published?: string
}

export interface RepositoryItem {
  id: string
  ref: string
  name: string
  domain: string
  owner: string
  version: number
  versions: number
  published_at: string
  published_by: string
  certified_by: string | null
  certified_at: string | null
  cert_mode: 'reviewer' | 'self' | 'legacy' | 'auto' | null
  sources: string[]
  counts: { things: number; fields: number; links: number; metrics: number }
  pending_changes: number
  status: LifecycleState
  status_label: string
  health: DataHealth
  mine: boolean
}

export interface RepositoryInbox {
  to_review: Array<{ id: string; name: string; submitted_by: string; submitted_at: string; note: string }>
  returned: Array<{ id: string; name: string; reviewer: string; note: string }>
}

export interface RepositoryResponse {
  ontologies: RepositoryItem[]
  count: number
  inbox: RepositoryInbox
}

export interface Neo4jLastPush {
  ontology_id: string
  ref: string
  at: string
  nodes: number
  relationships: number
  truncated: boolean
}

export interface Neo4jStatus {
  connected: boolean
  env_configured?: boolean
  browser_url?: string
  uri?: string
  username?: string
  database?: string | null
  updated_at?: string
  last_push?: Neo4jLastPush | null
}

export interface Neo4jOpenResult {
  ok: boolean
  mode: 'needs_connection' | 'pushed' | 'browser'
  needs_connection?: boolean
  ontology_id: string
  ref: string
  browser_url: string
  /** Neo4j Bloom scene (Desktop / Enterprise / Aura) when available. */
  bloom_url?: string | null
  /** Download Strata Bloom perspective (.bloom-perspective) for Import in Aura/Desktop. */
  bloom_perspective_url?: string | null
  bloom_search?: string
  bolt_uri?: string
  download_url?: string
  filename?: string
  pushed: boolean
  nodes: number
  relationships: number
  truncated: boolean
  hint: string
  explore?: string
  push_error?: string
}

export interface RepositoryDetail extends Partial<RepositoryItem> {
  history: Array<{
    version: number
    ref: string
    published_at: string
    published_by: string
    notes: string
    certified_by: string | null
    certified_at: string | null
    cert_mode: string | null
    counts: { things: number; fields: number; links: number; metrics: number }
    diff: { from: number; to: number; added: unknown[]; removed: unknown[]; changed: unknown[] } | null
  }>
}

export type RefreshPolicy = 'off' | 'notify' | 'auto'

export interface RefreshResult {
  at: string
  action: 'none' | 'sent_for_review' | 'draft_for_owner' | 'republished' | 'already_waiting' | 'error' | 'busy'
  changed: boolean
  summary?: string
  material?: number
  version?: number
  error?: string
}

export interface RefreshState {
  ontology: string
  every_hours: number | null
  policy: RefreshPolicy
  last_check_at: string | null
  last_refresh_at: string | null
  last_result: RefreshResult | null
  next_due_at: string | null
  health: DataHealth
}
