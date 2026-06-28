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
    pce_yoy REAL,
    core_pce_yoy REAL,
    gdp_value REAL,
    treasury_2y REAL,
    treasury_10y REAL,
    treasury_30y REAL,
    dxy REAL,
    gold REAL,
    wti REAL,
    brent REAL
);

CREATE TABLE IF NOT EXISTS asset_snapshots (
    asset_snapshot_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    close_price REAL,
    day_change_pct REAL,
    high_price REAL,
    low_price REAL,
    volume REAL,
    ma20 REAL,
    ma50 REAL,
    ma100 REAL,
    ma200 REAL,
    rsi REAL
);

CREATE TABLE IF NOT EXISTS holding_snapshots (
    holding_snapshot_id TEXT PRIMARY KEY,
    market_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    close_price REAL,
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
    current_price_num REAL,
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
    day_1_return REAL,
    day_3_return REAL,
    day_5_return REAL,
    latest_price_num REAL,
    latest_price_date TEXT,
    review_style TEXT,
    review_note TEXT,
    FOREIGN KEY(signal_id) REFERENCES trading_signals(signal_id)
);

CREATE TABLE IF NOT EXISTS delivery_logs (
    delivery_id TEXT PRIMARY KEY,
    report_id TEXT,
    channel TEXT NOT NULL,
    recipient TEXT,
    delivery_type TEXT,
    success INTEGER NOT NULL,
    sent_at TEXT NOT NULL,
    error_message TEXT,
    FOREIGN KEY(report_id) REFERENCES reports(report_id)
);
