"use client";

import { CandidateMatch } from "./candidate-match";
import { useState } from "react";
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
  async function load(retry = false) {
    setBusy(true);
    setError("");
    try {
      const url = `/recruiter/candidates/${candidateId}/profile`;
      const response = await apiFetch(retry ? url + "/retry" : url, {
        method: retry ? "POST" : "GET",
        cache: "no-store",
      });
      if (!response.ok) throw new Error();
      setResult(await response.json());
    } catch {
      setError("Could not load the candidate profile. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details
      className="w-full space-y-3 text-sm"
      onToggle={(event) => {
        if (event.currentTarget.open && !busy) void load();
      }}
    >
      <summary className="cursor-pointer font-semibold">
        Candidate profile
      </summary>
      {busy && <p role="status">Loading profile…</p>}
      {error && <FormMessage type="error">{error}</FormMessage>}
      {result?.profile_status === "pending" && (
        <p role="status">{result.budget_paused_at_step === "profile" ? "Waiting for company AI budget. The worker will retry automatically." : "Waiting for the CV to be read."}</p>
      )}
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
          onClick={() => load()}
        >
          Refresh profile
        </button>
      )}
      {result?.profile_status === "failed" && (
        <button
          type="button"
          className="font-semibold underline"
          disabled={busy}
          onClick={() => load(true)}
        >
          Retry CV reading
        </button>
      )}
    </details>
  );
}
