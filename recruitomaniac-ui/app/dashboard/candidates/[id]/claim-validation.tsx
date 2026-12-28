import { secondaryButton } from "../../../_components/ui";

const outcomes = {
  supported: ["Supported", "bg-emerald-50 text-emerald-900"],
  self_published: ["Self-published evidence", "bg-violet-50 text-violet-900"],
  not_publicly_verifiable: ["Not publicly verifiable", "bg-slate-100 text-slate-800"],
  partially_supported: ["Partially supported", "bg-sky-50 text-sky-900"],
  insufficient_evidence: ["Insufficient evidence", "bg-slate-100 text-slate-800"],
  conflicting_evidence: ["Conflicting evidence", "bg-amber-50 text-amber-900"],
  inaccessible: ["Inaccessible", "bg-slate-100 text-slate-800"],
};

const tools = { search: "Web search", read: "Page reader", browse: "Browser", check: "Link check" };
const stages = {
  ...tools, prioritizing: "Planning the investigation", reading: "Reading the original CV", planning: "Choosing the next source",
  reporting: "Reviewing claims and checking citations",
};

type Finding = {
  claim: string;
  status: keyof typeof outcomes;
  reason: string;
  question: string;
  citations: { url: string; quote: string; identity_quote: string; identity_url?: string; linked?: boolean }[];
};

export type Research = {
  status: "pending" | "running" | "done" | "failed";
  stage?: keyof typeof stages;
  actions?: (keyof typeof tools)[];
  plan?: string[];
  action_limit?: number;
  search_limit?: number;
  searches?: number;
  events?: { tool: keyof typeof tools; number: number; domain?: string; target?: number; outcome: string }[];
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
      {source.linked && source.identity_url && <div className="text-(--subtle)">
        <a href={source.identity_url} target="_blank" rel="noopener noreferrer" className="font-medium text-(--accent) underline underline-offset-4">Linked profile ↗</a>
        <p>Account association alone does not establish individual authorship.</p>
      </div>}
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
      <p className="text-(--subtle)">{actions.length} of {research.action_limit ?? 10} tool calls used · Research can finish early</p>
    </div>}
    {research?.search_limit && <div className="space-y-2 rounded-xl border border-(--line) p-4">
      <div className="flex flex-wrap justify-between gap-2 font-medium">
        <span>Web searches for this CV</span>
        <span className="tabular-nums">{research.searches} / {research.search_limit}</span>
      </div>
      <progress aria-label="Web searches used" className="block h-2 w-full accent-(--accent)" value={research.searches} max={research.search_limit} />
      {research.searches === research.search_limit && <p>Search limit reached. The agent can still read known pages.</p>}
    </div>}
    {!!research?.plan?.length && <details className="rounded-xl border border-(--line) px-4 py-3">
      <summary className="cursor-pointer font-semibold">Investigation plan · {research.plan.length} priorities</summary>
      <ol className="mt-2 list-decimal space-y-1 pl-5">{research.plan.map(item => <li key={item}>{item}</li>)}</ol>
    </details>}
    {!!research?.events?.length && <details className="rounded-xl border border-(--line) px-4 py-3" open={active}>
      <summary className="cursor-pointer font-semibold">Source activity · {research.events.length} attempts</summary>
      <ol aria-label="Source history" className="mt-2 divide-y divide-(--line)">
        {research.events.map(event => <li key={event.number} className="py-2">
          <div className="flex flex-wrap justify-between gap-1">
            <span className="font-medium">{event.number + 1} · {tools[event.tool]}</span>
            <span>{event.domain}</span>
          </div>
          <p className="text-(--subtle)">{event.outcome}</p>
        </li>)}
      </ol>
    </details>}
    {!research?.events && actions.length > 0 && <ol aria-label="Tool activity" className="flex flex-wrap gap-2">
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
