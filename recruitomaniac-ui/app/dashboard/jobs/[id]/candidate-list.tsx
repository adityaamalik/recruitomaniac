"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "../../../_lib/api";
import { Icon } from "../../../_components/icon";
import { capitalize } from "../../../_lib/job-description";
import { FormMessage } from "../../../_components/ui";

export type CandidateRow = {
  id: string;
  job_id: string;
  name: string;
  status: "new" | "shortlisted" | "rejected";
  profile_status: string;
  match_status: string;
  score: number | null;
  supported_count: number | null;
  requirement_count: number | null;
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
          setRows(body);
          setError("");
          timer = setTimeout(load, 5000);
        }
      } catch {
        if (!controller.signal.aborted) setError("Could not load candidates.");
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [jobId, filter, refresh]);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <label className="flex items-center gap-2 font-medium">
          Review status
          <select
            value={filter}
            className="rounded-lg border border-(--line) bg-white px-2 py-2"
            onChange={event => {
              setRows(null);
              setFilter(event.target.value);
            }}
          >
            <option value="">All statuses</option>
            <option value="new">New</option>
            <option value="shortlisted">Shortlisted</option>
            <option value="rejected">Rejected</option>
          </select>
        </label>
        <button className="font-semibold text-(--accent) underline" onClick={() => setRefresh(n => n + 1)}>
          Refresh list
        </button>
      </div>
      {error ? <FormMessage type="error">{error}</FormMessage> : !rows ? (
        <p role="status">Loading candidates…</p>
      ) : rows.length === 0 ? (
        <p className="rounded-xl bg-(--surface) p-5 text-sm text-(--body)">
          {filter ? "No candidates with this status." : "No candidates for this job yet."}
        </p>
      ) : (
        <ul className="space-y-3" aria-label="Candidates">
          {rows.map(row => <CandidateCard key={row.id} row={row} />)}
        </ul>
      )}
    </div>
  );
}

const statusColor = {
  new: "bg-sky-50 text-sky-800",
  shortlisted: "bg-emerald-50 text-emerald-800",
  rejected: "bg-rose-50 text-rose-800",
};

function matchState(row: CandidateRow) {
  if (row.profile_status === "failed") return "CV read failed";
  if (row.profile_status !== "done") return "CV pending";
  if (row.match_status === "failed") return "Match failed";
  if (row.match_status === "stale") return "Match needs refresh";
  return "Match pending";
}

function CandidateCard({ row }: { row: CandidateRow }) {
  const profile = `/dashboard/candidates/${row.id}`;
  return (
    <li className="rounded-xl border border-(--line) bg-white p-4 shadow-sm sm:px-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Icon name="user" className="size-5 shrink-0 text-(--accent)" />
        <Link href={profile} className="min-w-0 flex-1 wrap-anywhere font-semibold hover:underline">
          {row.name}
        </Link>
        <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${statusColor[row.status]}`}>
          {capitalize(row.status)}
        </span>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        {row.score !== null ? (
          <>
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-(--accent-soft) px-2.5 py-1 font-semibold tabular-nums text-(--accent)">
              <Icon name="focus" className="size-4" /> {row.score}% coverage
            </span>
            {row.requirement_count != null && row.supported_count != null && (
              <>
                <span className="inline-flex items-center gap-1.5">
                  <Icon name="check" className="size-4 text-emerald-700" />
                  {row.supported_count} supported
                </span>
                <span className="inline-flex items-center gap-1.5 text-(--body)">
                  <Icon name="minus" className="size-4" />
                  {row.requirement_count - row.supported_count} unconfirmed
                </span>
              </>
            )}
          </>
        ) : (
          <span className="inline-flex items-center gap-2 rounded-lg bg-(--surface) px-2.5 py-1 font-medium">
            <Icon name="clock" className="size-4" />{matchState(row)}
          </span>
        )}
      </div>
      <div className="mt-4 border-t border-(--line) pt-3">
        <Link href={`${profile}/match`} aria-label={`View match for ${row.name}`}
          className="inline-flex items-center gap-1.5 text-sm font-semibold text-(--accent) hover:underline">
          View match <Icon name="arrow" className="size-4" />
        </Link>
      </div>
    </li>
  );
}
