"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "../../../_lib/api";
import { FormMessage } from "../../../_components/ui";

type Attempt = {
  id: string; step: string; attempt: number; model: string; prompt_version: string;
  input_tokens: number | null; output_tokens: number | null; cost_usd: number | null;
  duration_ms: number; outcome: string; validation: string | null;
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
  return <details onToggle={e => setOpen(e.currentTarget.open)}>
    <summary className="cursor-pointer font-semibold">AI processing history</summary>
    {error && <FormMessage type="error">{error}</FormMessage>}
    {!error && calls === null && <p>Loading attempts…</p>}
    {calls?.length === 0 && <p>No AI attempts recorded yet.</p>}
    <ol className="divide-y divide-(--line)">{calls?.map(call => <li key={call.id} className="space-y-1 py-3">
      <strong>{call.step} · attempt {call.attempt} · {call.outcome === "succeeded" ? "Model answered" : call.outcome}</strong>
      {call.validation && <p>Validation · {call.validation}</p>}
      <p className="wrap-anywhere">{call.model} · {call.prompt_version}</p>
      <p>{call.input_tokens ?? "Unknown"} input tokens · {call.output_tokens ?? "Unknown"} output tokens · {call.duration_ms} ms</p>
      <p>{call.cost_usd === null ? "Cost unknown" : "Estimated cost $" + Number(call.cost_usd).toFixed(6)}</p>
    </li>)}</ol>
  </details>;
}
