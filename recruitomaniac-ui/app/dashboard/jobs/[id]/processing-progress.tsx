export type ProcessingState = {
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
  const waiting = progress.delayed || ["paused", "recovering", "queued", "waiting_for_match"].includes(progress.phase);
  const milestones = <div className="space-y-3">
    <ol className="grid gap-3 sm:grid-cols-4">
      {steps.map((label, index) => {
        const done = index < progress.completed_steps;
        const current = index === progress.completed_steps;
        return <li key={label} aria-current={current ? "step" : undefined} className="flex items-center gap-2 text-sm sm:items-start">
          <span aria-hidden="true" className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${done ? "border-emerald-700 bg-emerald-700 text-white" : current ? "border-(--accent) text-(--accent)" : "border-(--line) text-(--subtle)"}`}>
            {done ? "✓" : current && !waiting && !progress.finished ? <span className="h-2 w-2 animate-pulse rounded-full bg-current motion-reduce:animate-none" /> : "·"}
          </span>
          <span>{label}<span className="sr-only">{done ? ", complete" : current ? ", current step" : ", waiting"}</span></span>
        </li>;
      })}
    </ol>
    <p role="status">{progress.message}</p>
    {progress.last_update && <p className="text-sm text-(--subtle)">Last recorded update · {new Date(progress.last_update).toLocaleString()}</p>}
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
