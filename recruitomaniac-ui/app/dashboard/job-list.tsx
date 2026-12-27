"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "../_components/icon";
import { FormMessage } from "../_components/ui";
import { apiFetch } from "../_lib/api";
import { formatDate, type JobSummary } from "../_lib/job-description";
import { StatusBadge } from "./jobs/status-badge";

type DashboardJob = JobSummary & { has_opening: boolean };

/** The company's saved jobs, newest first. Each row opens the job's page. */
export function JobList() {
  // null while loading.
  const [jobs, setJobs] = useState<DashboardJob[] | null>(null);
  const [error, setError] = useState("");

  // Load the jobs once, when the list appears.
  useEffect(() => {
    async function loadJobs() {
      try {
        const response = await apiFetch("/recruiter/jobs");
        if (!response.ok) {
          setError(`Couldn't load the jobs (error ${response.status}).`);
          return;
        }
        setJobs(await response.json());
      } catch {
        setError("Could not reach the API. Is it running?");
      }
    }

    loadJobs();
  }, []);

  if (error) {
    return <FormMessage type="error">{error}</FormMessage>;
  }

  if (!jobs) {
    return <p className="text-sm text-(--body)">Loading jobs...</p>;
  }

  if (jobs.length === 0) {
    return (
      <p className="rounded-xl bg-(--surface) px-4 py-6 text-center text-sm text-(--body)">
        No jobs yet. Write your first job description, then save it to see it
        here.
      </p>
    );
  }

  const published = jobs.filter(job => job.has_opening);
  const saved = jobs.filter(job => !job.has_opening);
  return (
    <div className="space-y-5">
      {published.length ? <JobRows jobs={published} /> : (
        <p className="rounded-xl bg-(--surface) p-4 text-sm text-(--body)">No published jobs yet.</p>
      )}
      {saved.length > 0 && (
        <details open={published.length === 0}>
          <summary className="cursor-pointer rounded font-semibold">
            Other saved descriptions ({saved.length})
          </summary>
          <div className="mt-3"><JobRows jobs={saved} /></div>
        </details>
      )}
    </div>
  );
}

function JobRows({ jobs }: { jobs: DashboardJob[] }) {
  return (
    <ul className="space-y-2">
      {jobs.map((job) => (
        <li key={job.id}>
          <Link
            href={`/dashboard/jobs/${job.id}`}
            className="flex items-center gap-3 rounded-xl border border-(--line) px-4 py-3 shadow-sm transition hover:bg-(--surface)"
          >
            <div className="min-w-0 flex-1 wrap-anywhere">
              <p className="font-semibold text-(--ink)">{job.title}</p>
              {/* break-words lets a long email wrap on small screens */}
              <p className="mt-0.5 break-words text-sm text-(--subtle)">
                Saved by {job.created_by} on {formatDate(job.created_at)}
              </p>
            </div>
            {job.has_opening ? (
              <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-800">Published</span>
            ) : <StatusBadge status={job.status} />}
            <Icon name="arrow" className="size-4 shrink-0 text-(--subtle)" />
          </Link>
        </li>
      ))}
    </ul>
  );
}
