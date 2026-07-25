-- Autonomous Digital Product Intelligence Platform
-- Neon (Postgres) schema — Section 5.2 of the spec, made idempotent for repeated migration runs.

CREATE TABLE IF NOT EXISTS agent_decisions (
    id BIGSERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL,
    decision_type TEXT NOT NULL,
    related_table TEXT,
    related_id BIGINT,
    inputs JSONB NOT NULL,
    reasoning TEXT,
    output JSONB NOT NULL,
    confidence NUMERIC(4,3),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_agent_decisions_agent ON agent_decisions(agent_name, created_at DESC);

CREATE TABLE IF NOT EXISTS opportunities (
    id BIGSERIAL PRIMARY KEY,
    niche TEXT NOT NULL,
    customer_problem TEXT,
    source_channel TEXT,
    raw_signals JSONB,
    estimated_demand TEXT,
    competition_level TEXT,
    trend_direction TEXT,
    seasonal_behavior TEXT,
    seasonal_lead_weeks INTEGER,     -- spec Section 2 (Agent 2 decision rule): recommended
    seasonal_target_month TEXT,      -- development lead time so this reaches the CEO with
                                     -- enough runway before the season starts.
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new','scored','pursued','rejected','archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Idempotent migration for databases created before this change:
ALTER TABLE opportunities ADD COLUMN IF NOT EXISTS seasonal_lead_weeks INTEGER;
ALTER TABLE opportunities ADD COLUMN IF NOT EXISTS seasonal_target_month TEXT;

CREATE TABLE IF NOT EXISTS intelligence_scores (
    id BIGSERIAL PRIMARY KEY,
    opportunity_id BIGINT NOT NULL REFERENCES opportunities(id),
    scoring_model_version TEXT NOT NULL,
    opportunity_score NUMERIC(5,2),
    risk_score NUMERIC(5,2),
    profitability_score NUMERIC(5,2),
    scalability_score NUMERIC(5,2),
    confidence_score NUMERIC(5,2),
    justification JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS concepts (
    id BIGSERIAL PRIMARY KEY,
    opportunity_id BIGINT NOT NULL REFERENCES opportunities(id),
    differentiation_angle TEXT,
    target_audience TEXT,
    format TEXT,
    status TEXT NOT NULL DEFAULT 'proposed'
        CHECK (status IN ('proposed','approved','rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS products (
    id BIGSERIAL PRIMARY KEY,
    concept_id BIGINT REFERENCES concepts(id),
    title TEXT NOT NULL,
    content_version INT NOT NULL DEFAULT 1,
    content JSONB,
    design_asset_refs JSONB,
    lifecycle_stage TEXT DEFAULT 'new'
        CHECK (lifecycle_stage IN ('new','growing','mature','declining','sunset')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS qa_reports (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id),
    content_version INT NOT NULL,
    passed BOOLEAN NOT NULL,
    issues JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS listings (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id),
    marketplace TEXT NOT NULL,
    marketplace_listing_id TEXT,
    title TEXT,
    tags TEXT[],
    description TEXT,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','pending_approval','live','paused','removed','failed')),
    version INT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pricing_history (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL REFERENCES listings(id),
    price NUMERIC(10,2) NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    is_test BOOLEAN NOT NULL DEFAULT false,
    test_result JSONB,
    effective_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- product_id is nullable and opportunity_id exists so the CEO can consult a forecast
-- BEFORE a product exists (spec Section 2, Agent 1 lists this as a CEO input at
-- approval time) — the original product_id-only schema could only forecast after
-- Milestone 4 had already created a product, too late for the approval decision itself.
CREATE TABLE IF NOT EXISTS financial_forecasts (
    id BIGSERIAL PRIMARY KEY,
    opportunity_id BIGINT REFERENCES opportunities(id),
    product_id BIGINT REFERENCES products(id),
    forecast_revenue NUMERIC(12,2),
    forecast_cost NUMERIC(12,2),
    forecast_margin NUMERIC(12,2),
    scenario TEXT CHECK (scenario IN ('conservative','base','optimistic')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT financial_forecasts_has_a_subject CHECK (opportunity_id IS NOT NULL OR product_id IS NOT NULL)
);
-- Idempotent migration for databases created before this change:
ALTER TABLE financial_forecasts ADD COLUMN IF NOT EXISTS opportunity_id BIGINT REFERENCES opportunities(id);
ALTER TABLE financial_forecasts ALTER COLUMN product_id DROP NOT NULL;
DO $$ BEGIN
    ALTER TABLE financial_forecasts
        ADD CONSTRAINT financial_forecasts_has_a_subject CHECK (opportunity_id IS NOT NULL OR product_id IS NOT NULL);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS financial_actuals (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id),
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    actual_revenue NUMERIC(12,2),
    actual_cost NUMERIC(12,2),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS marketing_campaigns (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT REFERENCES products(id),
    channel TEXT NOT NULL,
    content_ref TEXT,
    attributed_revenue NUMERIC(12,2),
    launched_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS customer_events (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT REFERENCES products(id),
    event_type TEXT NOT NULL CHECK (event_type IN ('support_ticket','review','refund')),
    root_cause_tag TEXT,
    rating INT,
    content TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS risk_screenings (
    id BIGSERIAL PRIMARY KEY,
    related_table TEXT NOT NULL,
    related_id BIGINT NOT NULL,
    severity TEXT CHECK (severity IN ('none','low','medium','high')),
    findings JSONB,
    cleared BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS workflow_state (
    id BIGSERIAL PRIMARY KEY,
    workflow_type TEXT NOT NULL,
    related_id BIGINT,
    current_stage TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress','waiting_approval','stalled','completed','failed')),
    stage_history JSONB NOT NULL DEFAULT '[]',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS lessons_learned (
    id BIGSERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL,
    decision_type TEXT,
    predicted JSONB,
    actual JSONB,
    variance NUMERIC(10,4),
    proposed_adjustment TEXT,
    approved BOOLEAN DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS artifacts (
    id BIGSERIAL PRIMARY KEY,
    related_table TEXT,
    related_id BIGINT,
    artifact_type TEXT,
    storage_path TEXT NOT NULL,
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS credentials (
    id BIGSERIAL PRIMARY KEY,
    service_name TEXT NOT NULL UNIQUE,
    encrypted_payload TEXT NOT NULL,
    expires_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS budget_ledger (
    id BIGSERIAL PRIMARY KEY,
    agent_name TEXT NOT NULL,
    period DATE NOT NULL,
    tokens_used BIGINT NOT NULL DEFAULT 0,
    usd_spent NUMERIC(10,4) NOT NULL DEFAULT 0,
    UNIQUE(agent_name, period)
);

CREATE TABLE IF NOT EXISTS approvals (
    id BIGSERIAL PRIMARY KEY,
    related_table TEXT NOT NULL,
    related_id BIGINT NOT NULL,
    requested_by_agent TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','rejected')),
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
