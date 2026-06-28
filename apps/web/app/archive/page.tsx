"use client";

import { useEffect, useMemo, useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Panel } from "@/components/cards";
import { apiFetch } from "@/lib/api";

type ReportRow = {
  report_date: string;
  market_status?: string;
  title: string;
  summary?: string;
};

type ReportDetail = {
  metadata: { report_date: string; title: string; summary?: string };
  traffic_light?: string;
  risk_level?: string;
  style_summary?: string;
  toc?: Array<{ title: string; slug: string; level: number }>;
  html: string;
};

export default function ArchivePage() {
  const [reports, setReports] = useState<ReportRow[]>([]);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string>("");
  const [detail, setDetail] = useState<ReportDetail | null>(null);

  useEffect(() => {
    apiFetch<{ reports: ReportRow[] }>("/api/reports").then((payload) => {
      setReports(payload.reports);
      if (payload.reports[0]) {
        setSelected(payload.reports[0].report_date);
      }
    });
  }, []);

  useEffect(() => {
    if (!selected) return;
    apiFetch<ReportDetail>(`/api/reports/${selected}`).then(setDetail);
  }, [selected]);

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return reports;
    return reports.filter((row) =>
      [row.report_date, row.title, row.summary || ""].some((field) => field.toLowerCase().includes(term))
    );
  }, [reports, search]);

  return (
    <AppShell
      title="历史归档"
      description="历史日报默认从首页折叠出去，保留为独立归档中心，需要时再深读。"
    >
      <div className="archive-layout">
        <Panel title="历史日报列表" subtitle="按日期与标题检索">
          <input
            className="search-input"
            placeholder="搜索日期或标题"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <div className="stack">
            {filtered.map((row) => (
              <button
                key={row.report_date}
                className={selected === row.report_date ? "archive-item active" : "archive-item"}
                onClick={() => setSelected(row.report_date)}
              >
                <strong>{row.report_date}</strong>
                <span>{row.title}</span>
                <em>{row.market_status || "状态待补"}</em>
              </button>
            ))}
          </div>
        </Panel>

        <Panel title={detail?.metadata?.title || "报告详情"} subtitle={detail?.style_summary || "保留目录导航和深读结构"}>
          <div className="archive-detail-head">
            <span>灯号：{detail?.traffic_light || "暂无"}</span>
            <span>风险：{detail?.risk_level || "暂无"}</span>
          </div>
          <div className="toc-strip">
            {(detail?.toc || []).map((item) => (
              <a key={item.slug} href={`#${item.slug}`} className="toc-pill">
                {item.title}
              </a>
            ))}
          </div>
          <article className="prose-card" dangerouslySetInnerHTML={{ __html: detail?.html || "" }} />
        </Panel>
      </div>
    </AppShell>
  );
}
