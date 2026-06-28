# 投资 Agent 数据模型

## 设计原则

- 一个事实只存一次
- 报告和邮件尽量由结构化数据渲染
- 每个结论都能回溯到数据和来源
- 每个交易信号都能被后续复盘

## 核心实体

### 1. reports

用于记录日报、盘前、缺报提醒等报告级对象。

关键字段：
- report_id
- report_type
- report_date
- market_date
- market_status
- title
- summary
- markdown_path
- generated_at

### 2. market_snapshots

用于记录每日市场总览。

关键字段：
- snapshot_id
- market_date
- status
- traffic_light
- risk_level
- style_summary
- confidence

### 3. macro_snapshots

用于记录宏观数据、利率、美元、油价等。

关键字段：
- macro_id
- market_date
- pce_yoy
- core_pce_yoy
- gdp_now
- treasury_2y
- treasury_10y
- treasury_30y
- dxy
- gold
- wti
- brent

### 4. asset_snapshots

用于记录指数、ETF、个股的当日行情快照。

关键字段：
- asset_snapshot_id
- market_date
- symbol
- asset_type
- close_price
- day_change_pct
- high_price
- low_price
- volume
- ma20
- ma50
- ma100
- ma200
- rsi

### 5. holding_snapshots

用于记录你的持仓当日状态。

关键字段：
- holding_snapshot_id
- market_date
- symbol
- close_price
- relative_strength_text
- trend_label
- risk_level
- action_label
- key_level
- do_first
- avoid_first

### 6. news_events

用于记录重要新闻或事件。

关键字段：
- event_id
- market_date
- symbol
- event_type
- headline
- source_name
- source_url
- importance_level
- summary

### 7. trading_signals

用于记录每日生成的交易信号。

关键字段：
- signal_id
- market_date
- symbol
- signal_label
- strength
- direction
- trigger_text
- entry_zone
- invalidation_level
- target_1
- target_2
- risk_reward_text
- position_sizing_text
- risk_level
- confidence

### 8. signal_reviews

用于记录事后复盘。

关键字段：
- review_id
- signal_id
- review_date
- triggered
- hit_stop
- hit_t1
- hit_t2
- day_1_return
- day_3_return
- day_5_return
- review_note

### 9. delivery_logs

用于记录邮件 / 飞书 / 缺报提醒发送情况。

关键字段：
- delivery_id
- report_id
- channel
- recipient
- delivery_type
- success
- sent_at
- error_message

## 推荐主键策略

- 报告：`report_YYYYMMDD_close`
- 持仓信号：`signal_YYYYMMDD_SYMBOL`
- 缺报提醒：`report_YYYYMMDD_missing_alert`

优点：
- 便于人工识别
- 便于不同模型之间引用相同对象

## 结构化输出建议

日报生成时同步输出：

- `reports/YYYY-MM-DD-report.json`
- `reports/YYYY-MM-DD-market.json`
- `reports/YYYY-MM-DD-holdings.json`
- `reports/YYYY-MM-DD-signals.json`

这样未来可以：
- 邮件直接从 JSON 渲染
- 周报自动汇总
- Claude / Gemini 读取同一份结构化输入

## 多模型协同时的输入输出约束

### 给 Claude

输入：
- market snapshot
- holdings snapshot
- selected news events
- selected signals

输出：
- 长文本深度解释
- 风险与情景分析

### 给 Gemini

输入：
- 多来源新闻材料
- 多个公司或板块对比信息

输出：
- 归纳版信息块
- 事件比较表

### 给 Codex

输入：
- 明确 schema
- 文件路径
- 自动化目标

输出：
- 脚本
- 邮件模板
- 数据库存储
- 调度和日志系统

## 第一阶段最小可用数据集

如果想尽快启动数据库，先只存：

- reports
- market_snapshots
- holding_snapshots
- trading_signals
- delivery_logs

这是最小但已经很有价值的一版。
