"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon, type IconName } from "../../_components/icon";
import { FormMessage, secondaryButton } from "../../_components/ui";
import { apiFetch } from "../../_lib/api";

type Breakdown = { id: string; label: string; calls: number; cost_usd: number };
type Feature = {
  feature: string; calls: number; completed: number; cost_usd: number;
  failure_rate: number | null; average_duration_ms: number | null;
};
type Usage = {
  month_start: string; budget_usd: number; committed_usd: number;
  features: Feature[]; jobs: Breakdown[]; candidates: Breakdown[];
};

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 6 });

const panel = "min-w-0 space-y-4 rounded-2xl border border-(--line) bg-white p-4 sm:p-6";
const emptyState = "rounded-xl border border-dashed border-(--line) p-4 text-(--body)";

function Costs({ title, icon, base, rows }: { title: string; icon: IconName; base: string; rows: Breakdown[] }) {
  return (
    <section className={panel}>
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Icon name={icon} className="size-5 text-(--accent)" />{title}
      </h2>
      {rows.length === 0 ? <p className={emptyState}>No attributed calls this month.</p> : (
        <ul className="space-y-2">
          {rows.map(item => (
            <li key={item.id}>
              <Link href={base + item.id} className="flex items-center gap-3 rounded-xl border border-(--line) p-3 hover:bg-(--surface) focus-visible:outline-(--accent)">
                <span className="min-w-0 flex-1">
                  <span className="block wrap-anywhere font-semibold text-(--accent)">{item.label}</span>
                  <span className="text-(--body)">{item.calls} {item.calls === 1 ? "call" : "calls"}</span>
                </span>
                <span className="font-medium tabular-nums">{dollars.format(item.cost_usd)}</span>
                <Icon name="arrow" className="size-4 shrink-0 text-(--subtle)" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function UsagePage() {
  const [data, setData] = useState<Usage | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch("/recruiter/ai-usage", { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error();
        const report = await response.json();
        if (!controller.signal.aborted) { setData(report); setError(""); }
      } catch {
        if (!controller.signal.aborted) setError("Could not load AI usage.");
      }
    }
    void load();
    return () => controller.abort();
  }, [attempt]);

  return (
    <div className="mx-auto max-w-4xl space-y-4 text-sm leading-6">
      <Link href="/dashboard" className="inline-flex items-center gap-2 font-medium text-(--body) hover:underline">
        <Icon name="arrow" className="size-4 rotate-180" /> Dashboard
      </Link>
      <header className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="flex items-center gap-3 text-2xl font-semibold tracking-tight">
            <span className="grid size-10 place-items-center rounded-xl bg-(--accent-soft) text-(--accent)"><Icon name="chart" /></span>
            AI usage
          </h1>
          {data && <p className="inline-flex items-center gap-2 text-(--body)">
            <Icon name="calendar" className="size-4" /> Since {data.month_start.slice(0, 10)} UTC
          </p>}
        </div>
        {data && (
          <dl className="grid gap-2 sm:grid-cols-3">
            <div className="rounded-xl bg-(--accent-soft) p-4">
              <dt className="text-(--accent)">Used or reserved</dt>
              <dd className="mt-1 text-xl font-semibold tabular-nums">{dollars.format(data.committed_usd)}</dd>
            </div>
            <div className="rounded-xl bg-(--surface) p-4">
              <dt className="text-(--body)">Monthly budget</dt>
              <dd className="mt-1 text-xl font-semibold tabular-nums">{dollars.format(data.budget_usd)}</dd>
            </div>
            <div className="rounded-xl bg-(--surface) p-4">
              <dt className="text-(--body)">Model calls</dt>
              <dd className="mt-1 text-xl font-semibold tabular-nums">{data.features.reduce((sum, item) => sum + item.calls, 0)}</dd>
            </div>
          </dl>
        )}
      </header>
      {error && <div className="space-y-2">
        <FormMessage type="error">{error}</FormMessage>
        <button type="button" className={`${secondaryButton} px-4 py-2`} onClick={() => setAttempt(value => value + 1)}>Retry</button>
      </div>}
      {!data && !error && <p role="status">Loading usage…</p>}
      {data && <>
        <section className={panel}>
          <h2 className="text-lg font-semibold">Usage by feature</h2>
          {data.features.length === 0 ? <p className={emptyState}>No calls this month.</p> : (
            <ul className="space-y-2">{data.features.map(item => (
              <li key={item.feature} className="rounded-xl border border-(--line) p-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="wrap-anywhere text-base font-semibold first-letter:uppercase">{item.feature.replaceAll("_", " ")}</h3>
                  <span className="rounded-full bg-(--accent-soft) px-2.5 py-0.5 font-medium text-(--accent)">{dollars.format(item.cost_usd)} estimated</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-(--body)">
                  <span>{item.calls} {item.calls === 1 ? "call" : "calls"}</span>
                  {item.failure_rate !== null && <span>{(item.failure_rate * 100).toFixed(1)}% failed</span>}
                  {item.average_duration_ms !== null && <span>{item.average_duration_ms.toLocaleString("en-US")} ms average</span>}
                </div>
              </li>
            ))}</ul>
          )}
        </section>
        <div className="grid items-start gap-4 md:grid-cols-2">
          <Costs title="Cost per job" icon="briefcase" base="/dashboard/jobs/" rows={data.jobs} />
          <Costs title="Cost per candidate" icon="users" base="/dashboard/candidates/" rows={data.candidates} />
        </div>
      </>}
    </div>
  );
}
