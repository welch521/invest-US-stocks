"use client";

import { useEffect, useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Panel } from "@/components/cards";
import { apiFetch } from "@/lib/api";

type PortfolioPayload = {
  market_date?: string;
  holdings: Array<Record<string, string | number | null>>;
  push_history: Array<Record<string, string | number | null>>;
};

type SignalPayload = {
  market_date?: string;
  signals: Array<Record<string, string | number | null>>;
};

export default function PersonalPage() {
  const [portfolio, setPortfolio] = useState<PortfolioPayload | null>(null);
  const [signals, setSignals] = useState<SignalPayload | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      try {
        const [portfolioData, signalData] = await Promise.all([
          apiFetch<PortfolioPayload>("/api/personal/portfolio"),
          apiFetch<SignalPayload>("/api/personal/signals"),
        ]);
        setPortfolio(portfolioData);
        setSignals(signalData);
      } catch (err) {
        setError(err instanceof Error ? err.message : "加载失败");
      }
    }
    load();
  }, []);

  return (
    <AppShell
      title="个人模块"
      description="把你的持仓、买卖建议和推送命中历史分开呈现，避免和大盘信息混在一起。"
    >
      {error ? <p className="form-error">{error}</p> : null}
      <div className="two-column">
        <Panel title="持仓总览" subtitle={portfolio?.market_date ? `数据日期 ${portfolio.market_date}` : "当前持仓"}>
          <div className="stack">
            {(portfolio?.holdings || []).map((row) => (
              <article key={String(row.symbol)} className="holding-card">
                <div className="holding-top">
                  <strong>{String(row.symbol)}</strong>
                  <span>{String(row.action_label || "观察")}</span>
                </div>
                <p>关键位：{String(row.key_level || "暂无可靠数据")}</p>
                <p>先做：{String(row.do_first || "暂无可靠数据")}</p>
                <p>别做：{String(row.avoid_first || "暂无可靠数据")}</p>
              </article>
            ))}
          </div>
        </Panel>

        <Panel title="推送摘要卡" subtitle="今天命中过哪些规则">
          <div className="stack">
            {(portfolio?.push_history || []).map((row, index) => (
              <article key={`${row.event_key}-${index}`} className="event-card">
                <strong>{String(row.title || row.event_key || "事件")}</strong>
                <p>状态：{String(row.status || "未知")}</p>
                <p>时间：{String(row.sent_at || "暂无")}</p>
                {row.error_message ? <p>错误：{String(row.error_message)}</p> : null}
              </article>
            ))}
          </div>
        </Panel>
      </div>

      <Panel title="买卖建议" subtitle={signals?.market_date ? `信号日期 ${signals.market_date}` : "当前信号"}>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>标的</th>
                <th>当前价</th>
                <th>信号</th>
                <th>强度</th>
                <th>方向</th>
                <th>触发</th>
                <th>入场</th>
                <th>止损</th>
              </tr>
            </thead>
            <tbody>
              {(signals?.signals || []).map((row) => (
                <tr key={String(row.symbol)}>
                  <td>{String(row.symbol)}</td>
                  <td>{String(row.current_price_text || "暂无可靠数据")}</td>
                  <td>{String(row.signal_label || "")}</td>
                  <td>{String(row.strength || "")}</td>
                  <td>{String(row.direction || "")}</td>
                  <td>{String(row.trigger_text || "")}</td>
                  <td>{String(row.entry_zone || "")}</td>
                  <td>{String(row.invalidation_level || "")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </AppShell>
  );
}
