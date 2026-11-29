"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { FormMessage } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import { formatDate, type Job } from "../../../_lib/job-description";
import { JobDescriptionView } from "../job-description-view";
import { StatusBadge } from "../status-badge";

/** Loads one saved job from the API and shows it, with the Copy button. */
export function JobDetails({ id }: { id: string }) {
  const router = useRouter();
  // null while loading.
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    async function loadJob() {
      try {
        const response = await apiFetch(`/recruiter/jobs/${id}`);

        if (response.status === 401) {
          router.replace("/login");
          return;
        }
        // 404: the job doesn't exist, or belongs to another company.
        // 422: the address doesn't contain a valid job ID.
        if (response.status === 404 || response.status === 422) {
          setError("This job doesn't exist, or belongs to another company.");
          return;
        }
        if (!response.ok) {
          setError(`Couldn't load the job (error ${response.status}).`);
          return;
        }

        setJob(await response.json());
      } catch {
        setError("Could not reach the API. Is it running?");
      }
    }

    loadJob();
  }, [id, router]);

  if (error) {
    return (
      <div className="mt-8">
        <FormMessage type="error">{error}</FormMessage>
      </div>
    );
  }

  if (!job) {
    return <p className="mt-8 text-(--body)">Loading the job...</p>;
  }

  return (
    <>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <StatusBadge status={job.status} />
        <p className="text-sm text-(--subtle)">
          Saved by {job.created_by} on {formatDate(job.created_at)}
        </p>
      </div>

      <div className="mt-6">
        <JobDescriptionView job={job.description} />
      </div>

      {/* <details> can be opened and closed without any JavaScript. */}
      <details className="mt-6 rounded-2xl border border-(--line) bg-white px-6 py-4">
        <summary className="cursor-pointer font-semibold">Original brief</summary>
        {/* whitespace-pre-line keeps the line breaks the recruiter typed. */}
        <p className="mt-3 whitespace-pre-line text-(--body)">{job.brief}</p>
      </details>
    </>
  );
}
