"use client";

import { useEffect, useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Panel } from "@/components/cards";
import { apiFetch } from "@/lib/api";

type Rule = {
  rule_id: string;
  display_name: string;
  enabled: boolean;
  channels: string[];
  summary_sections: string[];
};

type Recipient = {
  recipient_id: string;
  channel: string;
  label: string;
  target: string;
  enabled: boolean;
  config: Record<string, string>;
};

export default function SettingsPage() {
  const [rules, setRules] = useState<Rule[]>([]);
  const [recipients, setRecipients] = useState<Recipient[]>([]);
  const [history, setHistory] = useState<Array<Record<string, string>>>([]);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    async function load() {
      const [configPayload, historyPayload] = await Promise.all([
        apiFetch<{ rules: Rule[]; recipients: Recipient[] }>("/api/push/config"),
        apiFetch<{ events: Array<Record<string, string>> }>("/api/push/history"),
      ]);
      setRules(configPayload.rules);
      setRecipients(configPayload.recipients);
      setHistory(historyPayload.events);
    }
    load();
  }, []);

  async function save() {
    setSaving(true);
    setMessage("");
    try {
      await apiFetch("/api/push/config", {
        method: "PUT",
        body: JSON.stringify({ rules, recipients }),
      });
      setMessage("推送配置已保存");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "保存失败");
    } finally {
      setSaving(false);
    }
  }

  return (
    <AppShell
      title="推送设置"
      description="由管理员统一定义要推什么、推给谁、通过什么渠道推送。"
    >
      <div className="two-column">
        <Panel title="推送规则" subtitle="启用项、渠道与摘要模块">
          <div className="stack">
            {rules.map((rule) => (
              <article key={rule.rule_id} className="config-card">
                <label className="toggle-row">
                  <input
                    type="checkbox"
                    checked={rule.enabled}
                    onChange={(event) =>
                      setRules((current) =>
                        current.map((item) =>
                          item.rule_id === rule.rule_id ? { ...item, enabled: event.target.checked } : item
                        )
                      )
                    }
                  />
                  <span>{rule.display_name}</span>
                </label>
                <p>渠道：{rule.channels.join(" / ") || "未配置"}</p>
                <p>摘要：{rule.summary_sections.join(" / ") || "未配置"}</p>
              </article>
            ))}
          </div>
        </Panel>

        <Panel title="接收目标" subtitle="邮箱与飞书目标可独立启停">
          <div className="stack">
            {recipients.map((recipient) => (
              <article key={recipient.recipient_id} className="config-card">
                <label className="toggle-row">
                  <input
                    type="checkbox"
                    checked={recipient.enabled}
                    onChange={(event) =>
                      setRecipients((current) =>
                        current.map((item) =>
                          item.recipient_id === recipient.recipient_id
                            ? { ...item, enabled: event.target.checked }
                            : item
                        )
                      )
                    }
                  />
                  <span>
                    {recipient.label}｜{recipient.channel}
                  </span>
                </label>
                <input
                  className="search-input"
                  value={recipient.target}
                  onChange={(event) =>
                    setRecipients((current) =>
                      current.map((item) =>
                        item.recipient_id === recipient.recipient_id
                          ? { ...item, target: event.target.value }
                          : item
                      )
                    )
                  }
                />
              </article>
            ))}
          </div>
        </Panel>
      </div>

      <div className="settings-actions">
        <button className="primary-button" onClick={save} disabled={saving}>
          {saving ? "保存中..." : "保存推送配置"}
        </button>
        {message ? <span>{message}</span> : null}
      </div>

      <Panel title="推送历史" subtitle="最近一次命中的推送记录">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>事件</th>
                <th>状态</th>
                <th>日期</th>
                <th>时间</th>
              </tr>
            </thead>
            <tbody>
              {history.map((row, index) => (
                <tr key={`${row.event_id || row.title}-${index}`}>
                  <td>{row.title || row.event_key}</td>
                  <td>{row.status}</td>
                  <td>{row.report_date}</td>
                  <td>{row.sent_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </AppShell>
  );
}
