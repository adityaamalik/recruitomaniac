"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "../_components/icon";
import { FormMessage } from "../_components/ui";
import { apiFetch } from "../_lib/api";
import { formatDate, type JobSummary } from "../_lib/job-description";
import { StatusBadge } from "./jobs/status-badge";

/** The company's saved jobs, newest first. Each row opens the job's page. */
export function JobList() {
  // null while loading.
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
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

  return (
    // divide-y draws a line between the rows.
    <ul className="divide-y divide-(--line) rounded-xl border border-(--line)">
      {jobs.map((job) => (
        <li key={job.id}>
          <Link
            href={`/dashboard/jobs/${job.id}`}
            className="flex items-center gap-4 px-4 py-3 transition hover:bg-(--surface)"
          >
            <div className="min-w-0 flex-1">
              <p className="font-semibold text-(--ink)">{job.title}</p>
              {/* break-words lets a long email wrap on small screens */}
              <p className="mt-0.5 break-words text-sm text-(--subtle)">
                Saved by {job.created_by} on {formatDate(job.created_at)}
              </p>
            </div>
            <StatusBadge status={job.status} />
            <Icon name="arrow" className="size-4 shrink-0 text-(--subtle)" />
          </Link>
        </li>
      ))}
    </ul>
  );
}
