"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "../../../_lib/api";
import { ProcessingProgress, type ProcessingState } from "./processing-progress";
import { FormMessage } from "../../../_components/ui";

type Finding = { requirement: string; supported: boolean; evidence: string[]; reason?: string };
type MatchReport = {
  status: "pending" | "done" | "failed";
  profile_status: "pending" | "done" | "failed";
  profile_error: string | null;
  stale: boolean;
  budget_paused: boolean;
  result: { score: number; summary: string; findings: Finding[] } | null;
};

function Findings({ title, items }: { title: string; items: Finding[] }) {
  return <section className="space-y-3">
    <h2 className="text-xl font-semibold">{title}</h2>
    {items.length === 0 && <p>No requirements in this category.</p>}
    <ul className="space-y-4">{items.map(item => <li key={item.requirement} className="rounded-xl border border-(--line) p-4">
      <h3 className="font-semibold">{item.requirement}</h3>
      <p className="mt-2">{item.reason || (item.supported
        ? "The cited profile evidence supports this requirement."
        : "The profile does not establish all parts of this requirement.")}</p>
      {item.evidence.length > 0 && <p className="mt-2 text-sm">Profile evidence · {item.evidence.join(", ")}</p>}
    </li>)}</ul>
  </section>;
}

export function CandidateMatch({ candidateId, expanded = false }: { candidateId: string; expanded?: boolean }) {
  const [open, setOpen] = useState(expanded);
  const [report, setReport] = useState<MatchReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [progress, setProgress] = useState<ProcessingState | null>(null);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const path = `/recruiter/candidates/${candidateId}`;
        const [response, processingResponse] = await Promise.all([
          apiFetch(path + "/match", { cache: "no-store", signal: controller.signal }),
          apiFetch(path + "/processing", { cache: "no-store", signal: controller.signal }),
        ]);
        if (!response.ok || !processingResponse.ok) throw new Error();
        const [result, processing]: [MatchReport, ProcessingState] = await Promise.all([response.json(), processingResponse.json()]);
        if (controller.signal.aborted) return;
        setReport(result);
        setProgress(processing);
        setError("");
        if (result.status === "pending" && result.profile_status !== "failed") {
          timer = setTimeout(load, 3000);
        }
      } catch {
        if (!controller.signal.aborted) setError("Could not load the match. Please try again.");
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [candidateId, open, refresh]);

  async function retry() {
    setBusy(true);
    setError("");
    try {
      const stage = report?.profile_status === "failed" ? "profile" : "match";
      const response = await apiFetch(`/recruiter/candidates/${candidateId}/${stage}/retry`, { method: "POST" });
      if (!response.ok) throw new Error();
      setRefresh(value => value + 1);
    } catch { setError("Could not queue another attempt. Please try again."); }
    finally { setBusy(false); }
  }

  const content = <div className="space-y-5 wrap-anywhere">
    {error && <FormMessage type="error">{error}</FormMessage>}
    {error && <button className="underline" onClick={() => setRefresh(value => value + 1)}>Refresh match</button>}
    {!report && !error && <p role="status">Loading match…</p>}
    {report?.profile_status === "failed" && <FormMessage type="error">{report.profile_error || "The CV could not be read."}</FormMessage>}
    {progress && <ProcessingProgress progress={progress} />}
    {report?.status === "failed" && <FormMessage type="error">Matching could not finish. Check the AI processing history for the failed attempt, then retry.</FormMessage>}
    {report?.stale && <p>The job or matching configuration has changed since this report. Check again for an updated result.</p>}
    {report?.result && <>
      <p className="text-xl"><strong>{report.result.score}% requirement coverage</strong></p>
      <p>{report.result.summary}</p>
      <Findings title="Matched requirements" items={report.result.findings.filter(item => item.supported)} />
      <Findings title="Requirements needing more evidence" items={report.result.findings.filter(item => !item.supported)} />
      <p className="text-sm">Review the original CV before making a hiring decision. Missing evidence can be clarified with the candidate.</p>
    </>}
    {report && (report.profile_status === "failed" || (report.status !== "pending" && (report.stale || report.status === "failed"))) &&
      <button type="button" className="font-semibold underline" disabled={busy} onClick={() => void retry()}>
        {busy ? "Queuing…" : report.profile_status === "failed" ? "Retry CV reading" : "Check again"}
      </button>}
  </div>;

  if (expanded) return content;
  return <details className="space-y-3" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer font-semibold">Job match</summary>
    {open && content}
  </details>;
}
