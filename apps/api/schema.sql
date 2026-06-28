CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    report_type TEXT NOT NULL,
    report_date TEXT NOT NULL,
    market_date TEXT,
    market_status TEXT,
    title TEXT NOT NULL,
    summary TEXT,
    markdown_path TEXT,
    generated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS market_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    status TEXT,
    traffic_light TEXT,
    risk_level TEXT,
    style_summary TEXT,
    confidence TEXT
);

CREATE TABLE IF NOT EXISTS macro_snapshots (
    macro_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    pce_yoy DOUBLE PRECISION,
    core_pce_yoy DOUBLE PRECISION,
    gdp_value DOUBLE PRECISION,
    treasury_2y DOUBLE PRECISION,
    treasury_10y DOUBLE PRECISION,
    treasury_30y DOUBLE PRECISION,
    dxy DOUBLE PRECISION,
    gold DOUBLE PRECISION,
    wti DOUBLE PRECISION,
    brent DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS asset_snapshots (
    asset_snapshot_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    close_price DOUBLE PRECISION,
    day_change_pct DOUBLE PRECISION,
    high_price DOUBLE PRECISION,
    low_price DOUBLE PRECISION,
    volume DOUBLE PRECISION,
    ma20 DOUBLE PRECISION,
    ma50 DOUBLE PRECISION,
    ma100 DOUBLE PRECISION,
    ma200 DOUBLE PRECISION,
    rsi DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS holding_snapshots (
    holding_snapshot_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    close_price DOUBLE PRECISION,
    relative_strength_text TEXT,
    trend_label TEXT,
    risk_level TEXT,
    action_label TEXT,
    key_level TEXT,
    do_first TEXT,
    avoid_first TEXT
);

CREATE TABLE IF NOT EXISTS news_events (
    event_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    symbol TEXT,
    event_type TEXT,
    headline TEXT NOT NULL,
    source_name TEXT,
    source_url TEXT,
    importance_level TEXT,
    summary TEXT
);

CREATE TABLE IF NOT EXISTS trading_signals (
    signal_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    current_price_text TEXT,
    current_price_num DOUBLE PRECISION,
    signal_label TEXT NOT NULL,
    strength TEXT,
    direction TEXT,
    trigger_text TEXT,
    entry_zone TEXT,
    invalidation_level TEXT,
    target_1 TEXT,
    target_2 TEXT,
    risk_reward_text TEXT,
    position_sizing_text TEXT,
    risk_level TEXT,
    confidence TEXT
);

CREATE TABLE IF NOT EXISTS signal_reviews (
    review_id TEXT PRIMARY KEY,
    signal_id TEXT NOT NULL,
    review_date TEXT NOT NULL,
    triggered INTEGER,
    hit_stop INTEGER,
    hit_t1 INTEGER,
    hit_t2 INTEGER,
    day_1_return DOUBLE PRECISION,
    day_3_return DOUBLE PRECISION,
    day_5_return DOUBLE PRECISION,
    latest_price_num DOUBLE PRECISION,
    latest_price_date TEXT,
    review_style TEXT,
    review_note TEXT
);

CREATE TABLE IF NOT EXISTS delivery_logs (
    delivery_id TEXT PRIMARY KEY,
    report_id TEXT,
    channel TEXT NOT NULL,
    recipient TEXT,
    delivery_type TEXT,
    success INTEGER NOT NULL,
    sent_at TEXT NOT NULL,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS app_users (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS push_rules (
    rule_id TEXT PRIMARY KEY,
    event_key TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    channels_json TEXT NOT NULL,
    summary_sections_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS push_recipients (
    recipient_id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    label TEXT NOT NULL,
    target TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    config_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS push_events (
    event_id TEXT PRIMARY KEY,
    event_key TEXT NOT NULL,
    status TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    channels_json TEXT NOT NULL,
    report_date TEXT,
    sent_at TEXT,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS module_registry (
    module_id TEXT PRIMARY KEY,
    module_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS system_jobs (
    job_key TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    last_run_at TEXT,
    last_error TEXT,
    last_duration_ms INTEGER,
    metadata_json TEXT,
    updated_at TEXT NOT NULL
);
