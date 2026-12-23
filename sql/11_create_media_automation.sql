-- Media automation foundation. Additive migration; does not alter trading tables.
CREATE SCHEMA IF NOT EXISTS media;

CREATE TABLE IF NOT EXISTS media.research_snapshots (
    snapshot_id BIGSERIAL PRIMARY KEY,
    strategy_key TEXT NOT NULL,
    strategy_version TEXT,
    as_of_date DATE NOT NULL,
    period_start DATE,
    period_end DATE,
    data_source TEXT NOT NULL,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    limitations TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (strategy_key, strategy_version, as_of_date, data_source)
);

CREATE TABLE IF NOT EXISTS media.video_topics (
    topic_id BIGSERIAL PRIMARY KEY,
    topic TEXT NOT NULL,
    content_pillar TEXT NOT NULL DEFAULT 'quant_research',
    status TEXT NOT NULL DEFAULT 'idea'
        CHECK (status IN ('idea','research_ready','scripted','approved','rendered','scheduled','published','rejected')),
    source_snapshot_ids BIGINT[] NOT NULL DEFAULT '{}',
    target_format TEXT NOT NULL DEFAULT 'long_form'
        CHECK (target_format IN ('long_form','short')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media.video_scripts (
    script_id BIGSERIAL PRIMARY KEY,
    topic_id BIGINT NOT NULL REFERENCES media.video_topics(topic_id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1,
    language TEXT NOT NULL DEFAULT 'en',
    script_markdown TEXT NOT NULL,
    fact_check_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (fact_check_status IN ('pending','passed','failed')),
    reviewer_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (topic_id, version)
);

CREATE TABLE IF NOT EXISTS media.video_jobs (
    job_id BIGSERIAL PRIMARY KEY,
    topic_id BIGINT NOT NULL REFERENCES media.video_topics(topic_id) ON DELETE CASCADE,
    stage TEXT NOT NULL CHECK (stage IN ('script','voiceover','render','thumbnail','upload')),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued','running','succeeded','failed','cancelled')),
    output_path TEXT,
    error_message TEXT,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media.youtube_uploads (
    upload_id BIGSERIAL PRIMARY KEY,
    topic_id BIGINT NOT NULL REFERENCES media.video_topics(topic_id) ON DELETE CASCADE,
    youtube_video_id TEXT UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private','unlisted','public')),
    scheduled_at TIMESTAMPTZ,
    published_at TIMESTAMPTZ,
    upload_status TEXT NOT NULL DEFAULT 'draft'
        CHECK (upload_status IN ('draft','awaiting_approval','uploaded','published','failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media.youtube_analytics (
    analytics_id BIGSERIAL PRIMARY KEY,
    upload_id BIGINT NOT NULL REFERENCES media.youtube_uploads(upload_id) ON DELETE CASCADE,
    captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    views BIGINT,
    watch_time_minutes NUMERIC(14,2),
    subscribers_gained INTEGER,
    impressions BIGINT,
    ctr NUMERIC(8,4),
    UNIQUE (upload_id, captured_at)
);

CREATE INDEX IF NOT EXISTS idx_media_topics_status ON media.video_topics(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_snapshots_asof ON media.research_snapshots(as_of_date DESC);
CREATE INDEX IF NOT EXISTS idx_media_jobs_status ON media.video_jobs(status, created_at DESC);
