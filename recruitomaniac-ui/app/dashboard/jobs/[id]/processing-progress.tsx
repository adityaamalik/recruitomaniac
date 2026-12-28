import { useEffect, useState } from "react";

const stages = {
  starting: "Waiting for the model to respond",
  thinking: "Thinking through the job requirements",
  processing: "Comparing the profile with the job",
  writing: "Writing findings and checking citations",
  checking: "Checking the complete report",
};

const outcomes = {
  matched: ["Matched", "bg-emerald-50 text-emerald-800"],
  partial: ["Partial", "bg-amber-50 text-amber-900"],
  insufficient_evidence: ["Limited evidence", "bg-slate-100 text-slate-700"],
};

type LiveMatch = {
  model: string;
  started_at: string;
  attempt: number;
  repair: boolean;
  stage: keyof typeof stages;
  total?: number;
  items?: { requirement: string; status: keyof typeof outcomes; reason: string }[];
};

function LiveComparison({ match }: { match: LiveMatch }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const tick = () => setSeconds(Math.max(0, Math.floor((Date.now() - Date.parse(match.started_at)) / 1000)));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [match.started_at]);

  const items = match.items ?? [];
  return <section aria-label="Live comparison" className="space-y-3 rounded-xl border border-(--line) bg-(--accent-soft) p-4 text-sm wrap-anywhere">
    <div className="flex flex-wrap items-center justify-between gap-2 text-(--subtle)">
      <span>{match.model} · {match.repair ? "Correction" : "Match"} · Attempt {match.attempt}</span>
      <span role="timer" className="font-medium tabular-nums">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")} elapsed</span>
    </div>
    <div role="status" className="space-y-2">
      <p className="font-semibold">{stages[match.stage]}</p>
      {!!match.total && <>
        <p>{items.length} of {match.total} criteria checked</p>
        <progress aria-label="Criteria checked" value={items.length} max={match.total} className="block h-2 w-full accent-(--accent)" />
      </>}
    </div>
    {items.length > 0 && <>
      <p className="text-(--subtle)">Preliminary findings may change during final checks.</p>
      <ol className="space-y-2">
        {items.map(({ requirement, status, reason }, index) => {
          const [label, color] = outcomes[status];
          return <li key={index} className="rounded-lg border border-(--line) bg-white p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${color}`}>{label}</span>
              <strong>{requirement}</strong>
            </div>
            <p className="mt-1 text-(--subtle)">{reason}</p>
          </li>;
        })}
      </ol>
    </>}
  </section>;
}

export type ProcessingState = {
  live_match?: LiveMatch | null;
  phase: string;
  completed_steps: number;
  message: string;
  delayed: boolean;
  last_update: string | null;
  recovery_at: string | null;
  finished: boolean;
};

const steps = ["Application received", "Read PDF text", "Validate profile", "Match to job"];

export function ProcessingProgress({ progress }: { progress: ProcessingState }) {
  const live = !progress.delayed && progress.live_match;
  const milestones = <div className="space-y-3">
    <ol className="grid gap-3 sm:grid-cols-4">
      {steps.map((label, index) => {
        const done = index < progress.completed_steps;
        const current = index === progress.completed_steps;
        return <li key={label} aria-current={current ? "step" : undefined} className="flex items-center gap-2 text-sm sm:items-start">
          <span aria-hidden="true" className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${done ? "border-emerald-700 bg-emerald-700 text-white" : current ? "border-(--accent) text-(--accent)" : "border-(--line) text-(--subtle)"}`}>
            {done ? "✓" : index + 1}
          </span>
          <span>{label}<span className="sr-only">{done ? ", complete" : current ? ", current step" : ", waiting"}</span></span>
        </li>;
      })}
    </ol>
    {live ? <LiveComparison match={live} /> : <p role="status">{progress.message}</p>}
    {!live && progress.last_update && <p className="text-sm text-(--subtle)">Last recorded update · {new Date(progress.last_update).toLocaleString()}</p>}
    {(progress.delayed || progress.phase === "recovering") && progress.recovery_at && <p className="text-sm">
      Eligible for automatic recovery at {new Date(progress.recovery_at).toLocaleTimeString()}. A running worker is needed to resume processing.
    </p>}
  </div>;

  if (progress.phase === "complete") return (
    <details className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-900">
      <summary className="cursor-pointer font-semibold">Profile and match complete</summary>
      <div className="mt-3">{milestones}</div>
    </details>
  );
  return <section aria-label="CV processing progress" className="rounded-xl border border-(--line) bg-white p-4">{milestones}</section>;
}
