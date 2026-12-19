"use client";

import { CandidateMatch } from "./candidate-match";
import { useEffect, useState } from "react";
import { ProcessingProgress, type ProcessingState } from "./processing-progress";
import { FormMessage } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";

type Employment = {
  company: string | null;
  title: string | null;
  start: string | null;
  end: string | null;
  summary: string | null;
  date_warning?: string;
};

type Profile = {
  name: string | null;
  contact_email: string | null;
  location: string | null;
  current_title: string | null;
  years_of_experience: number | null;
  skills: string[];
  work_history: Employment[];
  education: string[];
  languages: string[];
};

type ReadResult = {
  budget_paused_at_step?: string;
  profile_status: "pending" | "done" | "failed";
  profile_error: string | null;
  profile: Profile | null;
};

function ProfileFields({ profile }: { profile: Profile }) {
  const fields = [
    ["Name", profile.name],
    ["Contact email", profile.contact_email],
    ["Location", profile.location],
    ["Current title", profile.current_title],
    ["Years of experience", profile.years_of_experience],
    ["Skills", profile.skills.join(", ")],
    ["Education", profile.education.join(" · ")],
    ["Languages", profile.languages.join(", ")],
  ] as const;
  return (
    <dl className="space-y-2 break-words">
      {fields.map(([label, value]) => (
        <div key={label}>
          <dt className="font-semibold">{label}</dt>
          <dd>{value === null || value === "" ? "Not stated" : value}</dd>
        </div>
      ))}
      <dt className="font-semibold">Work history</dt>
      <dd>
        {profile.work_history.length === 0 ? (
          "Not stated"
        ) : (
          <ul className="space-y-2">
            {profile.work_history.map((job, index) => (
              <li key={index}>
                <p>{[job.title, job.company].filter(Boolean).join(" · ")}</p>
                <p>{[job.start, job.end].filter(Boolean).join(" – ")}</p>
                {job.date_warning && <p role="note" className="text-amber-800">{job.date_warning}</p>}
                {job.summary && <p>{job.summary}</p>}
              </li>
            ))}
          </ul>
        )}
      </dd>
    </dl>
  );
}

export function CandidateProfile({ candidateId }: { candidateId: string }) {
  const [result, setResult] = useState<ReadResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [progress, setProgress] = useState<ProcessingState | null>(null);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const path = `/recruiter/candidates/${candidateId}`;
        const [profileResponse, processingResponse] = await Promise.all([
          apiFetch(path + "/profile", { cache: "no-store", signal: controller.signal }),
          apiFetch(path + "/processing", { cache: "no-store", signal: controller.signal }),
        ]);
        if (!profileResponse.ok || !processingResponse.ok) throw new Error();
        const [profile, processing] = await Promise.all([profileResponse.json(), processingResponse.json()]);
        if (controller.signal.aborted) return;
        setResult(profile);
        setProgress(processing);
        setError("");
        if (!processing.finished) timer = setTimeout(load, 3000);
      } catch {
        if (!controller.signal.aborted) setError("Could not load the candidate profile. Please try again.");
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [candidateId, open, refresh]);

  async function retry() {
    setBusy(true);
    try {
      const response = await apiFetch(`/recruiter/candidates/${candidateId}/profile/retry`, { method: "POST" });
      if (!response.ok) throw new Error();
      setRefresh(value => value + 1);
    } catch { setError("Could not retry the CV read. Please try again."); }
    finally { setBusy(false); }
  }

  return (
    <details
      className="w-full space-y-3 text-sm"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer font-semibold">
        Candidate profile
      </summary>
      {busy && <p role="status">Loading profile…</p>}
      {error && <FormMessage type="error">{error}</FormMessage>}
      {progress && <ProcessingProgress progress={progress} />}
      {!result && !error && open && <p role="status">Loading profile…</p>}
      {result?.profile_status === "failed" && (
        <FormMessage type="error">
          {result.profile_error || "Could not read the CV."}
        </FormMessage>
      )}
      {result?.profile && <>
        <ProfileFields profile={result.profile} />
        <CandidateMatch candidateId={candidateId} />
      </>}
      {(error || result?.profile_status === "pending") && (
        <button
          type="button"
          className="font-semibold underline"
          disabled={busy}
          onClick={() => setRefresh(value => value + 1)}
        >
          Refresh profile
        </button>
      )}
      {result?.profile_status === "failed" && (
        <button
          type="button"
          className="font-semibold underline"
          disabled={busy}
          onClick={() => void retry()}
        >
          Retry CV reading
        </button>
      )}
    </details>
  );
}
