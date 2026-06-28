"use client";

import { useEffect, useState } from "react";

import { AppShell } from "@/components/app-shell";
import { MetricCard, Panel } from "@/components/cards";
import { apiFetch } from "@/lib/api";

type MarketOverview = {
  report?: { report_date?: string; title?: string; summary?: string };
  snapshot?: { traffic_light?: string; risk_level?: string; style_summary?: string };
  macro?: { treasury_10y?: number; dxy?: number; wti?: number; gold?: number };
  assets?: Array<{ symbol: string; close_price?: number; day_change_pct?: number }>;
  focus?: { three_points?: string[] };
};

type ChartPayload = {
  dates: string[];
  indices: Array<{ label: string; values: Array<number | null> }>;
  holdings: Array<{ label: string; values: Array<number | null> }>;
};

export default function MarketPage() {
  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [charts, setCharts] = useState<ChartPayload | null>(null);
  const [modules, setModules] = useState<Array<{ title: string; description?: string }>>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      try {
        const [overviewData, chartData, moduleData] = await Promise.all([
          apiFetch<MarketOverview>("/api/market/overview"),
          apiFetch<ChartPayload>("/api/market/charts"),
          apiFetch<{ modules: Array<{ title: string; description?: string }> }>("/api/market/modules"),
        ]);
        setOverview(overviewData);
        setCharts(chartData);
        setModules(moduleData.modules);
      } catch (err) {
        setError(err instanceof Error ? err.message : "加载失败");
      }
    }
    load();
  }, []);

  return (
    <AppShell
      title="市场模块"
      description="市场总览、图表中心和可扩展模块在这里汇总，首页只保留当期核心信息。"
    >
      {error ? <p className="form-error">{error}</p> : null}
      <section className="metric-grid">
        <MetricCard label="最新报告" value={overview?.report?.report_date || "暂无"} accent="amber" />
        <MetricCard label="市场灯号" value={overview?.snapshot?.traffic_light || "暂无"} accent="green" />
        <MetricCard label="综合风险" value={overview?.snapshot?.risk_level || "暂无"} accent="blue" />
        <MetricCard
          label="10Y 美债"
          value={overview?.macro?.treasury_10y ? `${overview.macro.treasury_10y}` : "暂无"}
          accent="stone"
        />
      </section>

      <div className="two-column">
        <Panel title="市场摘要" subtitle={overview?.report?.title || "当期市场摘要"}>
          <p className="lead-copy">{overview?.snapshot?.style_summary || "暂无可靠数据"}</p>
          <ul className="bullet-list">
            {(overview?.focus?.three_points || []).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </Panel>
        <Panel title="关键资产" subtitle="当前已接入的数据源">
          <div className="asset-grid">
            {(overview?.assets || []).map((asset) => (
              <article key={asset.symbol} className="asset-card">
                <strong>{asset.symbol}</strong>
                <span>{asset.close_price ?? "暂无"}</span>
                <em>{asset.day_change_pct !== undefined && asset.day_change_pct !== null ? `${asset.day_change_pct}%` : "暂无可靠数据"}</em>
              </article>
            ))}
          </div>
        </Panel>
      </div>

      <Panel title="图表中心" subtitle="当前优先接入指数与持仓序列">
        <div className="chart-grid">
          <article className="chart-card">
            <h4>主要指数</h4>
            <pre>{JSON.stringify(charts?.indices || [], null, 2)}</pre>
          </article>
          <article className="chart-card">
            <h4>持仓序列</h4>
            <pre>{JSON.stringify(charts?.holdings || [], null, 2)}</pre>
          </article>
        </div>
      </Panel>

      <Panel title="扩展模块预留" subtitle="后续市场分析能力扩展口">
        <div className="module-grid">
          {modules.map((item) => (
            <article key={item.title} className="module-card">
              <h4>{item.title}</h4>
              <p>{item.description || "暂无说明"}</p>
            </article>
          ))}
        </div>
      </Panel>
    </AppShell>
  );
}
