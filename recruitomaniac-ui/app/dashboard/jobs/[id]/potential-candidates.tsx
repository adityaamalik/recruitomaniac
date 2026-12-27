"use client";

import { useEffect, useState } from "react";
import { emptyClass, fieldClass, FormMessage, primaryButton, secondaryButton } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";

type Work = { source: string; quote: string; requirement: string };
type Prospect = { name: string; email: string | null; contact_source: string | null; work: Work[] };
type Opening = {
  id: string; title: string; location: string; published_at: string; is_open: boolean;
  status: "not_started" | "running" | "done" | "failed"; error: string | null;
  completed_at: string | null; prospects: Prospect[];
};
type Report = { enabled: boolean; openings: Opening[] };

function ProspectCard({ prospect }: { prospect: Prospect }) {
  return (
    <li className="min-w-0 rounded-xl border border-(--line) bg-white p-4">
      <h3 className="font-semibold text-(--ink)">{prospect.name}</h3>
      <p className="mt-1 wrap-anywhere text-sm text-(--body)">
        {prospect.email && prospect.contact_source ? <>
          {prospect.email} · <a className="text-(--accent) underline" href={prospect.contact_source} target="_blank" rel="noopener noreferrer">Contact source</a>
        </> : "No published professional email found"}
      </p>
      <ul className="mt-3 space-y-3">
        {prospect.work.map(item => (
          <li key={JSON.stringify(item)} className="rounded-lg bg-(--surface) px-3 py-2 text-sm leading-6">
            <p className="font-medium">{item.requirement}</p>
            <blockquote className="my-1 wrap-anywhere text-(--body)">“{item.quote}”</blockquote>
            <a className="font-semibold text-(--accent) underline" href={item.source} target="_blank" rel="noopener noreferrer">
              View work on {new URL(item.source).hostname}
            </a>
          </li>
        ))}
      </ul>
    </li>
  );
}

export function PotentialCandidates({ jobId, openingsRevision }: { jobId: string; openingsRevision: number }) {
  const [report, setReport] = useState<Report | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [revision, setRevision] = useState(0);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const opening = report?.openings.find(item => item.id === selectedId) ?? report?.openings[0];

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const response = await apiFetch(`/recruiter/sourcing?job_id=${encodeURIComponent(jobId)}`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error();
        const data: Report = await response.json();
        if (controller.signal.aborted) return;
        setReport(data);
        setError("");
        if (data.openings.some(item => item.status === "running")) timer = setTimeout(refresh, 3000);
      } catch {
        if (!controller.signal.aborted) setError("Could not load sourcing results.");
      }
    }
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [jobId, openingsRevision, revision]);

  async function search() {
    if (!opening) return;
    setStarting(true);
    setError("");
    try {
      const response = await apiFetch(`/recruiter/openings/${opening.id}/sourcing`, { method: "POST" });
      if (!response.ok) throw new Error();
      setReport(current => current && ({ ...current, openings: current.openings.map(item =>
        item.id === opening.id ? { ...item, status: "running", error: null } : item) }));
      setRevision(value => value + 1);
    } catch { setError("Could not start the search. Refresh to check its status."); }
    finally { setStarting(false); }
  }

  return <div className="space-y-4 text-sm">
    {error && <div className="mt-4"><FormMessage type="error">{error} <button type="button" className="underline" onClick={() => setRevision(value => value + 1)}>Refresh</button></FormMessage></div>}
    {!report && !error && <p role="status" className="mt-4 text-sm">Loading openings…</p>}
    {report && !report.enabled && <p className={emptyClass + " mt-4"}>Live sourcing is disabled on this deployment.</p>}
    {report?.enabled && !opening && <p className={emptyClass + " mt-4"}>Publish an opening from Job openings to start finding prospects for this job.</p>}
    {opening && <div className="mt-4 space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        {report && report.openings.length > 1 ? <label className="min-w-0 flex-1 text-sm font-medium">Job opening
          <select className={fieldClass} value={opening.id} onChange={event => setSelectedId(event.target.value)}>
            {report?.openings.map(item => <option key={item.id} value={item.id}>
              {item.title} · {item.location} · {new Date(item.published_at).toLocaleString()}{item.is_open ? "" : " · Closed"}
            </option>)}
          </select>
        </label> : <p className="min-w-0 flex-1 self-center wrap-anywhere text-(--body)">
          {opening.title} · {opening.location}{opening.is_open ? "" : " · Closed"}
        </p>}
        {opening.is_open && <button type="button" className={(opening.completed_at ? secondaryButton : primaryButton) + " px-4 py-2 text-sm"} onClick={search} disabled={starting || opening.status === "running"}>
          {opening.status === "running" || starting ? "Searching…" : opening.status === "not_started" ? "Find prospects" : "Search again"}
        </button>}
      </div>
      {opening.error && <FormMessage type="error">{opening.error}</FormMessage>}
      {opening.status === "running" && <p role="status" className={emptyClass}>Searching public sources and checking evidence. You can leave this page and return.</p>}
      {opening.completed_at && <p className="text-sm text-(--subtle)">Last completed search · {new Date(opening.completed_at).toLocaleString()} · {opening.prospects.length} prospects</p>}
      {opening.completed_at && !opening.prospects.length && <p className={emptyClass}>No attributable work matching this opening was found in the pages checked.</p>}
      {opening.prospects.length > 0 && <ul aria-label="Prospects with public work" className="grid gap-3">
        {opening.prospects.map(person => <ProspectCard key={person.name + person.work[0]?.source} prospect={person} />)}
      </ul>}
    </div>}
  </div>;
}
