"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  FormMessage,
  LoginExpiredMessage,
  primaryButton,
  secondaryButton,
} from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import { formatDate, type Job, type JobStatus } from "../../../_lib/job-description";
import { JobDescriptionView } from "../job-description-view";
import { StatusBadge } from "../status-badge";
import { PotentialCandidates } from "./potential-candidates";
import { CandidateList } from "./candidate-list";
import { RecruiterUploads } from "./recruiter-uploads";
import { OpeningManager } from "./opening-manager";
import { JobSection } from "./job-section";
import { JobEditForm } from "./job-edit-form";

/** Loads one saved job and shows it. The recruiter can edit it and mark it ready. */
export function JobDetails({ id }: { id: string }) {
  const router = useRouter();
  // null while loading.
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");
  const [openingsRevision, setOpeningsRevision] = useState(0);
  const [isEditing, setIsEditing] = useState(false);
  const [isChangingStatus, setIsChangingStatus] = useState(false);
  const [statusError, setStatusError] = useState<React.ReactNode>(null);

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

  async function changeStatus(status: JobStatus) {
    setIsChangingStatus(true);
    setStatusError(null);

    try {
      const response = await apiFetch(`/recruiter/jobs/${id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });

      if (response.ok) {
        setJob(await response.json());
      } else if (response.status === 401) {
        setStatusError(<LoginExpiredMessage />);
      } else {
        setStatusError(`Couldn't change the status (error ${response.status}).`);
      }
    } catch {
      setStatusError("Could not reach the API. Is it running?");
    }
    setIsChangingStatus(false);
  }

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
      <header className="my-6">
        <h1 className="break-words text-3xl font-semibold tracking-tight">{job.title}</h1>
        <p className="mt-1 text-(--body)">{job.description.location} · {job.description.work_mode}</p>
      </header>

      <div className="space-y-3">
        <JobSection title="Candidates" icon="users" mountWhileOpen>
          <CandidateList jobId={id} />
        </JobSection>
        <JobSection title="Potential candidates" icon="focus" mountWhileOpen>
          <PotentialCandidates key={id} jobId={id} openingsRevision={openingsRevision} />
        </JobSection>
        <JobSection title="Job description" icon="document">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-3">
              <StatusBadge status={job.status} />
              <p className="text-sm text-(--subtle)">
                Saved by {job.created_by} on {formatDate(job.created_at)}
              </p>
            </div>

            {!isEditing && (
              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={() => setIsEditing(true)}
                  className={`${secondaryButton} px-5 py-2.5 text-sm`}
                >
                  Edit
                </button>
                {job.status === "draft" ? (
                  <button
                    type="button"
                    onClick={() => changeStatus("ready")}
                    disabled={isChangingStatus}
                    className={`${primaryButton} px-5 py-2.5 text-sm`}
                  >
                    Mark as ready
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => changeStatus("draft")}
                    disabled={isChangingStatus}
                    className={`${secondaryButton} px-5 py-2.5 text-sm`}
                  >
                    Back to draft
                  </button>
                )}
              </div>
            )}
          </div>

          {statusError && (
            <div className="mt-4">
              <FormMessage type="error">{statusError}</FormMessage>
            </div>
          )}

          <div className="mt-6">
            {isEditing ? (
              <JobEditForm
                job={job}
                onSaved={(savedJob) => {
                  setJob(savedJob);
                  setIsEditing(false);
                }}
                onCancel={() => setIsEditing(false)}
              />
            ) : (
              <JobDescriptionView job={job.description} />
            )}
          </div>

        </JobSection>
        <JobSection title="Job openings" icon="briefcase">
          <OpeningManager
            jobId={id}
            ready={job.status === "ready"}
            onOpeningsChanged={() => setOpeningsRevision(value => value + 1)}
          />
        </JobSection>
        <JobSection title="Recruiter CV uploads" icon="copy">
          <RecruiterUploads key={id} jobId={id} />
        </JobSection>
        <JobSection title="Original brief" icon="document">
          <p className="whitespace-pre-line text-(--body)">{job.brief}</p>
        </JobSection>
      </div>
    </>
  );
}
