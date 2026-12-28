"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "../../../_lib/api";
import { MatchFeedback, type Feedback, type ReviewContext } from "./match-feedback";
import { ProcessingProgress, type ProcessingState } from "./processing-progress";
import { FormMessage, secondaryButton } from "../../../_components/ui";

type Finding = {
  requirement: string;
  supported: boolean;
  status?: "matched" | "partial" | "insufficient_evidence";
  evidence: string[];
  sources?: string[];
  reason?: string;
};
type MatchReport = {
  call_id?: string;
  feedback?: Feedback[];
  status: "pending" | "done" | "failed";
  profile_status: "pending" | "done" | "failed";
  profile_error: string | null;
  stale: boolean;
  budget_paused: boolean;
  result: { score: number; summary: string; findings?: Finding[]; nice_to_have?: Finding[] } | null;
};

function sourceLabel(path: string) {
  return path.replace(/\[(\d+)\]/g, (_, index) => " " + (Number(index) + 1))
    .replaceAll("_", " ").replace(".", " · ");
}

function Findings({ title, items, color, review, section = "findings" }: {
  title: string;
  items: (Finding & { position: number })[];
  color: string;
  review?: ReviewContext;
  section?: "findings" | "nice_to_have";
}) {
  if (!items.length) return null;
  return (
    <section className="overflow-hidden rounded-xl border border-(--line) bg-white">
      <h2 className={`flex items-center gap-2 px-4 py-3 text-base font-semibold ${color}`}>
        {title} ({items.length})
      </h2>
      <ul className="divide-y divide-(--line)">
        {items.map((item) => (
          <li key={item.position} className="space-y-2 p-4">
            <h3 className="font-semibold">{item.requirement}</h3>
            {section === "nice_to_have" && <p className="text-sm font-medium text-(--accent)">
              {item.supported ? "Matched" : item.status === "partial" ? "Partial match" : "Needs evidence"}
            </p>}
            <p>{item.reason || (item.supported
              ? "The cited profile evidence supports this requirement."
              : "The profile does not establish all parts of this requirement.")}</p>
            {item.evidence.map((quote, i) => (
              <blockquote key={i} className="rounded-lg bg-(--surface) px-3 py-2">
                <p>“{quote}”</p>
                <footer className="mt-1 text-xs capitalize text-(--subtle)">
                  {item.sources?.[i] ? sourceLabel(item.sources[i]) : "Profile evidence"}
                </footer>
              </blockquote>
            ))}
            {review && item.status && <MatchFeedback key={review.path} review={review}
              target={{ section, position: item.position, original: item.status }} />}
          </li>
        ))}
      </ul>
    </section>
  );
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
          timer = setTimeout(load, processing.live_match ? 1500 : 3000);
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

  const review = report?.call_id && !report.stale ? {
    path: `/recruiter/candidates/${candidateId}/match/${report.call_id}/feedback`,
    saved: report.feedback ?? [],
    readOnly: report.status !== "done",
    onSave(label: Feedback) {
      // Separate cards can finish saving in either order. Keep both updates.
      setReport(current => {
        if (!current || current.call_id !== report.call_id) return current;
        const others = (current.feedback ?? []).filter(item =>
          item.section !== label.section || item.position !== label.position,
        );
        return { ...current, feedback: [...others, label] };
      });
    },
  } : undefined;
  // Feedback addresses the original JD position, before grouping by status.
  const indexed = (item: Finding, position: number) => ({ ...item, position });
  const required = report?.result?.findings?.map(indexed);

  const content = <div className="space-y-4 wrap-anywhere text-sm leading-6">
    {error && <FormMessage type="error">{error}</FormMessage>}
    {error && <button className={`${secondaryButton} px-4 py-2`} onClick={() => setRefresh(value => value + 1)}>Refresh match</button>}
    {!report && !error && <p role="status">Loading match…</p>}
    {report?.profile_status === "failed" && <FormMessage type="error">{report.profile_error || "The CV could not be read."}</FormMessage>}
    {progress && <ProcessingProgress progress={progress} />}
    {report?.status === "failed" && <FormMessage type="error">Matching could not finish. Check the AI processing history for the failed attempt, then retry.</FormMessage>}
    {report?.stale && <p className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-amber-900">The job or matching configuration has changed since this report. Check again for an updated result.</p>}
    {report?.result && <>
      <div className="space-y-2 rounded-xl border border-(--line) bg-(--accent-soft) p-4">
        <p className="font-semibold text-(--accent)"><span className="text-2xl tabular-nums">{report.result.score}%</span> {report.result.nice_to_have ? "AI match" : "requirement coverage"}</p>
        <p>{report.result.summary}</p>
        {review && <MatchFeedback key={review.path} review={review}
          target={{ section: "overall", score: report.result.score }} />}
      </div>
      {required ? <>
        <Findings title="Matched requirements" color="bg-emerald-50 text-emerald-900"
          review={review} items={required.filter(item => item.supported)} />
        <Findings title="Partial matches" color="bg-amber-50 text-amber-900"
          review={review} items={required.filter(item => item.status === "partial")} />
        <Findings title="Requirements needing more evidence" color="bg-(--surface) text-(--ink)"
          review={review} items={required.filter(item => !item.supported && item.status !== "partial")} />
        <Findings title="Nice to have" color="bg-(--accent-soft) text-(--accent)"
          review={review} section="nice_to_have" items={report.result.nice_to_have?.map(indexed) ?? []} />
      </> : <p>Requirement details are unavailable for this saved report.</p>}
      <p className="text-sm">Review the original CV before making a hiring decision. Missing evidence can be clarified with the candidate.</p>
    </>}
    {report && (report.profile_status === "failed" || (report.status !== "pending" && (report.stale || report.status === "failed"))) &&
      <button type="button" className={`${secondaryButton} px-4 py-2`} disabled={busy} onClick={() => void retry()}>
        {busy ? "Queuing…" : report.profile_status === "failed" ? "Retry CV reading" : "Check again"}
      </button>}
  </div>;

  if (expanded) return content;
  return <details className="space-y-3" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer font-semibold">Job match</summary>
    {open && content}
  </details>;
}
