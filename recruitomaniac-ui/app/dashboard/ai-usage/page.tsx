"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { FormMessage } from "../../_components/ui";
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

function Costs({ title, base, rows }: { title: string; base: string; rows: Breakdown[] }) {
  return <section className="space-y-2">
    <h2 className="text-xl font-semibold">{title}</h2>
    {rows.length === 0 && <p>No attributed calls this month.</p>}
    <ul className="divide-y divide-(--line)">{rows.map(item =>
      <li key={item.id} className="flex flex-wrap justify-between gap-2 py-2">
        <Link className="min-w-0 wrap-anywhere underline" href={base + item.id}>{item.label}</Link>
        <span>{item.calls} calls · {dollars.format(item.cost_usd)}</span>
      </li>)}</ul>
  </section>;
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

  return <div className="mx-auto max-w-3xl space-y-6 rounded-2xl border border-(--line) bg-white p-6">
    <Link href="/dashboard" className="underline">← Dashboard</Link>
    <h1 className="text-3xl font-semibold">AI usage</h1>
    {error && <FormMessage type="error">{error}</FormMessage>}
    {error && <button className="underline" onClick={() => setAttempt(attempt + 1)}>Retry</button>}
    {!data && !error && <p>Loading usage…</p>}
    {data && <>
      <p>Since {data.month_start.slice(0, 10)} UTC · {dollars.format(data.committed_usd)} used or reserved of {dollars.format(data.budget_usd)}.</p>
      <section>
        <h2 className="text-xl font-semibold">Usage by feature</h2>
        {data.features.length === 0 && <p>No calls this month.</p>}
        <ul className="divide-y divide-(--line)">{data.features.map(item =>
          <li key={item.feature} className="py-2">
            <strong>{item.feature.replaceAll("_", " ")}</strong>
            <p>{item.calls} calls · {dollars.format(item.cost_usd)} estimated cost</p>
            {item.completed > 0 && <p>{((item.failure_rate ?? 0) * 100).toFixed(1)}% failed · {item.average_duration_ms} ms average</p>}
          </li>)}</ul>
      </section>
      <Costs title="Cost per job" base="/dashboard/jobs/" rows={data.jobs} />
      <Costs title="Cost per candidate" base="/dashboard/candidates/" rows={data.candidates} />
    </>}
  </div>;
}
