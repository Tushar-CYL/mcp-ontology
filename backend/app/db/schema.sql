-- The reporting database (DuckDB). One file, created on first use, safe to run again.
--
--   app / audit        people, conversations, saved reports, query log
--   ontology           the loaded ontology as tables (classes, properties, synonyms)
--   semantic           governed metrics, dimensions, glossary (with its embeddings), views v_*
--   analytics          the CPG demo tables the v_* views read
--   graph              the concept graph (a Concept per table, "references" edges)
--   main               the chatbot's sessions, turns, preferences and long-term memory
--
-- Foreign keys are not declared: DuckDB cannot cascade deletes, so the app owns the order
-- of its writes. Everything is one tenant, "default".

CREATE SCHEMA IF NOT EXISTS app;

CREATE SCHEMA IF NOT EXISTS audit;

CREATE TABLE IF NOT EXISTS app.app_user (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  email TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('director', 'manager', 'reviewer', 'viewer')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE SEQUENCE IF NOT EXISTS seq_app_role_scope_id;

CREATE TABLE IF NOT EXISTS app.role_scope (
  id BIGINT PRIMARY KEY DEFAULT NEXTVAL('seq_app_role_scope_id'),
  tenant_id TEXT NOT NULL DEFAULT 'default',
  role TEXT NOT NULL,
  org_unit TEXT NOT NULL,
  UNIQUE (
    tenant_id,
    role,
    org_unit
  )
);

CREATE TABLE IF NOT EXISTS app.conversation (
  id UUID PRIMARY KEY DEFAULT UUID(),
  tenant_id TEXT NOT NULL DEFAULT 'default',
  user_id TEXT NOT NULL,
  ontology_id TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT 'New chat',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE SEQUENCE IF NOT EXISTS seq_app_conversation_turn_id;

CREATE TABLE IF NOT EXISTS app.conversation_turn (
  id BIGINT PRIMARY KEY DEFAULT NEXTVAL('seq_app_conversation_turn_id'),
  tenant_id TEXT NOT NULL DEFAULT 'default',
  conversation_id UUID NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS app.report_instance (
  id UUID PRIMARY KEY DEFAULT UUID(),
  tenant_id TEXT NOT NULL DEFAULT 'default',
  blueprint_id TEXT NOT NULL,
  blueprint_version TEXT NOT NULL,
  blueprint_hash TEXT NOT NULL,
  data_snapshot JSON NOT NULL DEFAULT CAST('{}' AS JSON),
  narrative JSON NOT NULL DEFAULT CAST('{}' AS JSON),
  chart_specs JSON NOT NULL DEFAULT CAST('{}' AS JSON),
  research_notes JSON NOT NULL DEFAULT CAST('[]' AS JSON),
  approval_state TEXT NOT NULL DEFAULT 'draft',
  created_by TEXT,
  approved_by TEXT,
  exported_by TEXT,
  trace_id TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS app.user_preference (
  user_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  prefs JSON NOT NULL DEFAULT CAST('{}' AS JSON),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE SEQUENCE IF NOT EXISTS seq_audit_query_log_id;

CREATE TABLE IF NOT EXISTS audit.query_log (
  id BIGINT PRIMARY KEY DEFAULT NEXTVAL('seq_audit_query_log_id'),
  tenant_id TEXT NOT NULL DEFAULT 'default',
  trace_id TEXT,
  question TEXT,
  intent TEXT,
  sql_hash TEXT,
  row_count INT,
  latency_ms INT,
  presentation TEXT,
  report_version TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE SCHEMA IF NOT EXISTS ontology;

CREATE TABLE IF NOT EXISTS ontology.ontology_class (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  ontology_id TEXT NOT NULL,
  label TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  source_table TEXT,
  record_count BIGINT
);

CREATE TABLE IF NOT EXISTS ontology.ontology_property (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  class_id TEXT NOT NULL,
  label TEXT NOT NULL,
  column_name TEXT NOT NULL,
  meaning TEXT NOT NULL DEFAULT ''
);

CREATE SEQUENCE IF NOT EXISTS seq_ontology_ontology_constraint_id;

CREATE TABLE IF NOT EXISTS ontology.ontology_constraint (
  id BIGINT PRIMARY KEY DEFAULT NEXTVAL('seq_ontology_ontology_constraint_id'),
  tenant_id TEXT NOT NULL DEFAULT 'default',
  from_class TEXT NOT NULL,
  to_class TEXT NOT NULL,
  label TEXT NOT NULL,
  data_proved BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE SEQUENCE IF NOT EXISTS seq_ontology_ontology_synonym_id;

CREATE TABLE IF NOT EXISTS ontology.ontology_synonym (
  id BIGINT PRIMARY KEY DEFAULT NEXTVAL('seq_ontology_ontology_synonym_id'),
  tenant_id TEXT NOT NULL DEFAULT 'default',
  class_id TEXT NOT NULL,
  synonym TEXT NOT NULL
);

CREATE SCHEMA IF NOT EXISTS semantic;

CREATE TABLE IF NOT EXISTS semantic.metric_definition (
  metric_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  ontology_id TEXT NOT NULL,
  name TEXT NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL,
  unit TEXT,
  base_sql TEXT,
  value_expr TEXT,
  dimension TEXT,
  dimension2 TEXT,
  UNIQUE (
    ontology_id,
    name
  )
);

CREATE TABLE IF NOT EXISTS semantic.metric_version (
  metric_id TEXT NOT NULL,
  version INT NOT NULL,
  title TEXT NOT NULL,
  value_expr TEXT,
  certified_at TIMESTAMPTZ,
  PRIMARY KEY (metric_id, version)
);

CREATE TABLE IF NOT EXISTS semantic.dimension (
  dimension_id TEXT PRIMARY KEY,
  metric_id TEXT NOT NULL,
  label TEXT NOT NULL,
  column_name TEXT NOT NULL
);

CREATE SEQUENCE IF NOT EXISTS seq_semantic_join_path_id;

CREATE TABLE IF NOT EXISTS semantic.join_path (
  id BIGINT PRIMARY KEY DEFAULT NEXTVAL('seq_semantic_join_path_id'),
  metric_id TEXT,
  from_view TEXT NOT NULL,
  to_view TEXT NOT NULL,
  on_sql TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS semantic.glossary_term (
  term_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  term TEXT NOT NULL,
  definition TEXT NOT NULL DEFAULT '',
  embedding REAL[]
);

CREATE SEQUENCE IF NOT EXISTS seq_semantic_sensitivity_flag_id;

CREATE TABLE IF NOT EXISTS semantic.sensitivity_flag (
  id BIGINT PRIMARY KEY DEFAULT NEXTVAL('seq_semantic_sensitivity_flag_id'),
  metric_id TEXT NOT NULL,
  sensitivity TEXT NOT NULL DEFAULT 'internal'
);

CREATE SCHEMA IF NOT EXISTS analytics;

CREATE TABLE IF NOT EXISTS analytics.brand (
  brand_id TEXT PRIMARY KEY,
  brand_name TEXT,
  business_unit TEXT
);

CREATE TABLE IF NOT EXISTS analytics.category (
  category_id TEXT PRIMARY KEY,
  category_name TEXT,
  segment TEXT
);

CREATE TABLE IF NOT EXISTS analytics.plant (
  plant_id TEXT PRIMARY KEY,
  plant_name TEXT,
  country TEXT
);

CREATE TABLE IF NOT EXISTS analytics.supplier (
  supplier_id TEXT PRIMARY KEY,
  supplier_name TEXT,
  country TEXT,
  risk_rating TEXT,
  approved TEXT
);

CREATE TABLE IF NOT EXISTS analytics.product (
  product_id TEXT PRIMARY KEY,
  product_name TEXT,
  brand_id TEXT,
  category_id TEXT,
  pack_size_ml TEXT,
  gtin TEXT,
  launch_status TEXT,
  net_weight_g TEXT
);

CREATE TABLE IF NOT EXISTS analytics.raw_material (
  material_id TEXT PRIMARY KEY,
  material_name TEXT,
  material_type TEXT,
  supplier_id TEXT,
  unit_of_measure TEXT,
  hazard_class TEXT
);

CREATE TABLE IF NOT EXISTS analytics.ingredient (
  ingredient_id TEXT PRIMARY KEY,
  ingredient_name TEXT,
  inci_name TEXT,
  material_id TEXT,
  function TEXT
);

CREATE TABLE IF NOT EXISTS analytics.formula (
  formula_id TEXT PRIMARY KEY,
  formula_code TEXT,
  product_id TEXT,
  version TEXT,
  status TEXT,
  created_at TEXT
);

CREATE TABLE IF NOT EXISTS analytics.formula_ingredient (
  formula_id TEXT,
  ingredient_id TEXT,
  percentage TEXT,
  phase TEXT
);

CREATE TABLE IF NOT EXISTS analytics.packaging_component (
  pack_id TEXT PRIMARY KEY,
  product_id TEXT,
  component_type TEXT,
  material TEXT,
  recyclable TEXT
);

CREATE TABLE IF NOT EXISTS analytics.specification (
  spec_id TEXT PRIMARY KEY,
  product_id TEXT,
  spec_type TEXT,
  target_value TEXT,
  unit TEXT,
  approved TEXT
);

CREATE TABLE IF NOT EXISTS analytics.claim (
  claim_id TEXT PRIMARY KEY,
  product_id TEXT,
  claim_text TEXT,
  claim_type TEXT,
  approved TEXT
);

CREATE TABLE IF NOT EXISTS analytics.production_order (
  production_order_id TEXT PRIMARY KEY,
  product_id TEXT,
  plant_id TEXT,
  quantity TEXT,
  order_date TEXT,
  status TEXT
);

CREATE TABLE IF NOT EXISTS analytics.batch (
  batch_id TEXT PRIMARY KEY,
  production_order_id TEXT,
  formula_id TEXT,
  manufacture_date TEXT,
  quantity_kg TEXT,
  disposition TEXT
);

CREATE TABLE IF NOT EXISTS analytics.quality_check (
  qc_id TEXT PRIMARY KEY,
  batch_id TEXT,
  check_type TEXT,
  result TEXT,
  measured_value TEXT,
  spec_min TEXT,
  spec_max TEXT
);

CREATE TABLE IF NOT EXISTS analytics.trial (
  trial_id TEXT PRIMARY KEY,
  formula_id TEXT,
  trial_type TEXT,
  trial_date TEXT,
  outcome TEXT
);

CREATE TABLE IF NOT EXISTS analytics.trial_result (
  result_id TEXT PRIMARY KEY,
  trial_id TEXT,
  metric TEXT,
  measured_value TEXT,
  unit TEXT,
  pass_fail TEXT
);

CREATE OR REPLACE VIEW semantic.v_brand AS
SELECT
  *
FROM analytics.brand;

CREATE OR REPLACE VIEW semantic.v_category AS
SELECT
  *
FROM analytics.category;

CREATE OR REPLACE VIEW semantic.v_plant AS
SELECT
  *
FROM analytics.plant;

CREATE OR REPLACE VIEW semantic.v_supplier AS
SELECT
  *
FROM analytics.supplier;

CREATE OR REPLACE VIEW semantic.v_product AS
SELECT
  *
FROM analytics.product;

CREATE OR REPLACE VIEW semantic.v_raw_material AS
SELECT
  *
FROM analytics.raw_material;

CREATE OR REPLACE VIEW semantic.v_ingredient AS
SELECT
  *
FROM analytics.ingredient;

CREATE OR REPLACE VIEW semantic.v_formula AS
SELECT
  *
FROM analytics.formula;

CREATE OR REPLACE VIEW semantic.v_formula_ingredient AS
SELECT
  *
FROM analytics.formula_ingredient;

CREATE OR REPLACE VIEW semantic.v_packaging_component AS
SELECT
  *
FROM analytics.packaging_component;

CREATE OR REPLACE VIEW semantic.v_specification AS
SELECT
  *
FROM analytics.specification;

CREATE OR REPLACE VIEW semantic.v_claim AS
SELECT
  *
FROM analytics.claim;

CREATE OR REPLACE VIEW semantic.v_production_order AS
SELECT
  *
FROM analytics.production_order;

CREATE OR REPLACE VIEW semantic.v_batch AS
SELECT
  *
FROM analytics.batch;

CREATE OR REPLACE VIEW semantic.v_quality_check AS
SELECT
  *
FROM analytics.quality_check;

CREATE OR REPLACE VIEW semantic.v_trial AS
SELECT
  *
FROM analytics.trial;

CREATE OR REPLACE VIEW semantic.v_trial_result AS
SELECT
  *
FROM analytics.trial_result;

CREATE OR REPLACE VIEW semantic.v_formula_ingredient_link AS
SELECT
  fi.formula_id,
  fi.ingredient_id,
  fi.percentage,
  fi.phase,
  f.formula_code,
  f.product_id,
  f.status
FROM analytics.formula_ingredient AS fi
JOIN analytics.formula AS f
  ON f.formula_id = fi.formula_id;

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.data_source (
  source_id TEXT PRIMARY KEY,
  schema_name TEXT NOT NULL,
  origin TEXT,
  tables JSON NOT NULL DEFAULT '{}',
  loaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE SCHEMA IF NOT EXISTS graph;

CREATE TABLE IF NOT EXISTS graph.concept_node (
  cid TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS graph.concept_edge (
  from_cid TEXT NOT NULL,
  to_cid TEXT NOT NULL,
  predicate TEXT NOT NULL,
  source TEXT NOT NULL
);

-- ---- the chatbot's memory (main schema) ------------------------------------

CREATE TABLE IF NOT EXISTS chat_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  ontology_id TEXT NOT NULL,
  user_key TEXT NOT NULL DEFAULT 'anonymous',
  title TEXT NOT NULL DEFAULT 'New chat',
  prefs JSON NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS seq_chat_turns_id;
CREATE TABLE IF NOT EXISTS chat_turns (
  id BIGINT PRIMARY KEY DEFAULT nextval('seq_chat_turns_id'),
  session_id UUID,
  ontology_id TEXT NOT NULL,
  user_key TEXT NOT NULL DEFAULT 'anonymous',
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  meta JSON NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chat_preferences (
  user_key TEXT PRIMARY KEY,
  prefs JSON NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS seq_long_term_memory_id;
CREATE TABLE IF NOT EXISTS long_term_memory (
  id BIGINT PRIMARY KEY DEFAULT nextval('seq_long_term_memory_id'),
  ontology_id TEXT NOT NULL,
  user_key TEXT NOT NULL DEFAULT 'anonymous',
  kind TEXT NOT NULL DEFAULT 'fact',
  content TEXT NOT NULL,
  meta JSON NOT NULL DEFAULT '{}',
  embedding FLOAT[],
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS seq_chat_audit_id;
CREATE TABLE IF NOT EXISTS chat_audit (
  id BIGINT PRIMARY KEY DEFAULT nextval('seq_chat_audit_id'),
  ontology_id TEXT,
  user_key TEXT,
  event TEXT NOT NULL,
  detail JSON NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
