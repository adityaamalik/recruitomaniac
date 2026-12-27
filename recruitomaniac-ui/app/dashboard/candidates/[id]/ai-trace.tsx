"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "../../../_lib/api";
import { Icon } from "../../../_components/icon";
import { FormMessage } from "../../../_components/ui";

const outcomeBadge = {
  pending: { label: "Awaiting model", color: "bg-sky-50 text-sky-800" },
  succeeded: { label: "Model answered", color: "bg-(--accent-soft) text-(--accent)" },
  failed: { label: "Failed", color: "bg-rose-50 text-rose-800" },
};

type Attempt = {
  id: string; step: string; attempt: number; model: string; prompt_version: string;
  input_tokens: number | null; output_tokens: number | null; cost_usd: number | null;
  duration_ms: number; outcome: keyof typeof outcomeBadge; validation: string | null;
};

export function AiTrace({ candidateId }: { candidateId: string }) {
  const [calls, setCalls] = useState<Attempt[] | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const response = await apiFetch(`/recruiter/candidates/${candidateId}/ai-trace`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error();
        const result = await response.json();
        if (!controller.signal.aborted) {
          setCalls(result);
          setError("");
          timer = setTimeout(load, 5000);
        }
      } catch {
        if (!controller.signal.aborted) setError("Could not load the AI trace.");
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [candidateId, open]);
  return (
    <details onToggle={event => setOpen(event.currentTarget.open)} className="group rounded-2xl border border-(--line) bg-white">
      <summary
        className="flex cursor-pointer list-none items-center gap-2 rounded-2xl p-5 text-lg font-semibold hover:bg-(--surface) sm:px-6 [&::-webkit-details-marker]:hidden"
      >
        <Icon name="clock" className="size-5 text-(--accent)" />
        <span className="flex-1">AI processing history</span>
        <Icon name="chevron" className="size-4 group-open:rotate-180" />
      </summary>
      <div className="space-y-3 border-t border-(--line) p-5 sm:px-6">
        {error && <FormMessage type="error">{error}</FormMessage>}
        {!error && calls === null && <p role="status">Loading attempts…</p>}
        {calls?.length === 0 && <p>No AI attempts recorded yet.</p>}
        <ol className="space-y-3">{calls?.map(call => (
          <li key={call.id} className="space-y-2 rounded-xl border border-(--line) p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="capitalize">{call.step} · attempt {call.attempt}</strong>
              <span className={`rounded-lg px-2 py-0.5 font-medium ${outcomeBadge[call.outcome].color}`}>
                {outcomeBadge[call.outcome].label}
              </span>
            </div>
            {call.validation && <p className={call.validation === "needs correction" ? "text-amber-900" : "text-(--body)"}>Validation · {call.validation}</p>}
            <p className="wrap-anywhere rounded-lg bg-(--surface) px-3 py-2">{call.model} · {call.prompt_version}</p>
            <p className="text-(--body)">{call.input_tokens ?? "Unknown"} input tokens · {call.output_tokens ?? "Unknown"} output tokens · {call.duration_ms} ms</p>
            <p className="text-(--body)">{call.cost_usd === null ? "Cost unknown" : "Estimated cost $" + Number(call.cost_usd).toFixed(6)}</p>
          </li>
        ))}</ol>
      </div>
    </details>
  );
}
