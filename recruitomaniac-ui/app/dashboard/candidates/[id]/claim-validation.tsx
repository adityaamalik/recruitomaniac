import { secondaryButton } from "../../../_components/ui";

const outcomes = {
  supported: ["Supported", "bg-emerald-50 text-emerald-900"],
  partially_supported: ["Partially supported", "bg-sky-50 text-sky-900"],
  insufficient_evidence: ["Insufficient evidence", "bg-slate-100 text-slate-800"],
  conflicting_evidence: ["Conflicting evidence", "bg-amber-50 text-amber-900"],
  inaccessible: ["Inaccessible", "bg-slate-100 text-slate-800"],
};

const tools = { search: "Web search", read: "Page reader", browse: "Browser", check: "Link check" };
const stages = {
  ...tools, reading: "Reading the original CV", planning: "Choosing the next source",
  reporting: "Reviewing claims and checking citations",
};

type Finding = {
  claim: string;
  status: keyof typeof outcomes;
  reason: string;
  question: string;
  citations: { url: string; quote: string; identity_quote: string }[];
};

export type Research = {
  status: "pending" | "running" | "done" | "failed";
  stage?: keyof typeof stages;
  actions?: (keyof typeof tools)[];
  report?: { summary: string; findings: Finding[] };
  error?: string;
};

function Claim({ finding }: { finding: Finding }) {
  const [label, color] = outcomes[finding.status];
  return <article className="space-y-3 rounded-xl border border-(--line) p-4">
    <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-semibold ${color}`}>{label}</span>
    <h3 className="font-semibold">{finding.claim}</h3>
    <p>{finding.reason}</p>
    {finding.citations.map((source, i) => <div key={i} className="space-y-1 border-l-2 border-(--accent) pl-3">
      <blockquote>“{source.quote}”</blockquote>
      {!source.quote.includes(source.identity_quote) && <p className="text-(--subtle)">Attribution · “{source.identity_quote}”</p>}
      <a href={source.url} target="_blank" rel="noopener noreferrer" className="font-medium text-(--accent) underline underline-offset-4">
        {source.url} ↗
      </a>
    </div>)}
    {finding.question && <div className="rounded-lg bg-(--surface) px-3 py-2">
      <p className="font-semibold">Ask in the interview</p>
      <p>{finding.question}</p>
    </div>}
  </article>;
}

export function ClaimValidation({ research, busy, onRetry }: {
  research?: Research | null; busy: boolean; onRetry: () => void;
}) {
  const active = research?.status === "pending" || research?.status === "running";
  const actions = research?.actions ?? [];
  return <section aria-label="Professional evidence" className="space-y-4 rounded-2xl border border-(--line) bg-white p-5 sm:p-6">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">Professional evidence</h2>
      {!active && <button type="button" className={secondaryButton + " px-4 py-2"} disabled={busy} onClick={onRetry}>
        {!research ? "Validate claims" : research.status === "failed" ? "Retry validation" : "Validate again"}
      </button>}
    </div>
    {!research && <p className="text-(--subtle)">Investigate professional claims using public pages and web search.</p>}
    {active && <div role="status" className="rounded-xl bg-(--accent-soft) p-4">
      <p className="font-semibold">{research.stage ? stages[research.stage] : "Queued for research after link checks"}</p>
      <p className="text-(--subtle)">{actions.length} of 10 tool calls used · Research can finish early</p>
    </div>}
    {actions.length > 0 && <ol aria-label="Tool activity" className="flex flex-wrap gap-2">
      {actions.map((action, i) => <li key={i} className="rounded-lg border border-(--line) px-2.5 py-1 text-xs font-medium">
        {i + 1} · {tools[action]}
      </li>)}
    </ol>}
    {research?.error && <p role="alert" className="rounded-xl bg-amber-50 p-3 text-amber-900">{research.error}</p>}
    {research?.report && <>
      <p className="rounded-xl bg-(--accent-soft) p-4">{research.report.summary}</p>
      {research.report.findings.map((item, i) => <Claim key={i} finding={item} />)}
      <p className="text-(--subtle)">Confirm identity and context at the source. Missing public evidence is inconclusive. This report does not affect the match score.</p>
    </>}
  </section>;
}
