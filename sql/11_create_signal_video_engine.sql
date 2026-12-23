-- Signal-to-video MVP. Additive only: does not alter trading or signal models.
CREATE SCHEMA IF NOT EXISTS content;

CREATE TABLE IF NOT EXISTS content.signal_video_jobs (
    job_id BIGSERIAL PRIMARY KEY,
    configuration_id INTEGER NOT NULL,
    strategy_id TEXT NOT NULL,
    signal_frequency TEXT NOT NULL,
    signal_date DATE NOT NULL,
    execution_date DATE,
    market_data_as_of DATE,
    security_id BIGINT,
    symbol TEXT NOT NULL,
    exchange TEXT,
    signal TEXT NOT NULL CHECK (signal IN ('BUY', 'SELL', 'HOLD')),
    current_rank INTEGER,
    previous_rank INTEGER,
    previous_weight NUMERIC(12,8),
    current_weight NUMERIC(12,8),
    composite_score NUMERIC(14,10),
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    script_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'SCRIPTED'
        CHECK (status IN ('SCRIPTED', 'RENDERED', 'APPROVED', 'PUBLISHED', 'REJECTED', 'FAILED')),
    output_path TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_signal_video_identity
        UNIQUE (configuration_id, strategy_id, signal_frequency, signal_date, symbol)
);

CREATE INDEX IF NOT EXISTS ix_signal_video_jobs_status_date
    ON content.signal_video_jobs (status, signal_date DESC);

CREATE INDEX IF NOT EXISTS ix_signal_video_jobs_symbol_date
    ON content.signal_video_jobs (symbol, signal_date DESC);
