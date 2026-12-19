"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "../../../_lib/api";
import { FormMessage } from "../../../_components/ui";

export type CandidateRow = {
  id: string;
  job_id: string;
  name: string;
  status: "new" | "shortlisted" | "rejected";
  profile_status: string;
  match_status: string;
  score: number | null;
  rejected_at: string | null;
  delete_after: string | null;
};

export function CandidateList({ jobId }: { jobId: string }) {
  const [filter, setFilter] = useState("");
  const [rows, setRows] = useState<CandidateRow[] | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const path = `/recruiter/jobs/${jobId}/candidates?view=review`;
        const response = await apiFetch(filter ? path + "&status=" + filter : path, {
          cache: "no-store", signal: controller.signal,
        });
        if (!response.ok) throw new Error();
        const body = await response.json();
        if (!controller.signal.aborted) {
          setRows(body); setError("");
          timer = setTimeout(load, 5000);
        }
      } catch {
        if (!controller.signal.aborted) setError("Could not load candidates.");
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [jobId, filter, refresh]);
  return <section className="mt-6 space-y-4 rounded-2xl border border-(--line) bg-white p-6">
    <h2 className="text-xl font-semibold">Review candidates</h2>
    <div className="flex flex-wrap items-center gap-3">
      <label>Status <select value={filter} onChange={(e) => { setRows(null); setFilter(e.target.value); }}>
        <option value="">All statuses</option>
        <option value="new">New</option><option value="shortlisted">Shortlisted</option><option value="rejected">Rejected</option>
      </select></label>
      <button type="button" className="underline" onClick={() => setRefresh(refresh + 1)}>Refresh list</button>
    </div>
    {error ? <FormMessage type="error">{error}</FormMessage> : !rows ? <p>Loading candidates…</p> :
      rows.length === 0 ? <p>No candidates with this status.</p> :
      <ul className="divide-y divide-(--line)">{rows.map(row =>
        <li key={row.id} className="flex flex-wrap items-baseline justify-between gap-2 py-3">
          <Link className="min-w-0 break-all font-semibold underline" href={`/dashboard/candidates/${row.id}`}>{row.name}</Link>
          <div className="text-sm">{row.status} · {row.score !== null ? row.score + "% coverage" :
            row.profile_status !== "done" ? "CV " + row.profile_status : "Match " + row.match_status}</div>
          <Link className="text-sm underline" href={`/dashboard/candidates/${row.id}/match`}>View match explanation</Link>
        </li>)}</ul>}
  </section>;
}
