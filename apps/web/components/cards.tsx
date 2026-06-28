import type { ReactNode } from "react";

import { cn } from "@/lib/api";

export function MetricCard({
  label,
  value,
  accent = "amber",
}: {
  label: string;
  value: string;
  accent?: "amber" | "green" | "blue" | "stone";
}) {
  return (
    <article className={cn("metric-card", `accent-${accent}`)}>
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}

export function Panel({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h3>{title}</h3>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
      </div>
      {children}
    </section>
  );
}
