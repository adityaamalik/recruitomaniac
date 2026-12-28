"use client";

import { CandidateMatch } from "./candidate-match";
import { useEffect, useState } from "react";
import { ProcessingProgress, type ProcessingState } from "./processing-progress";
import { FormMessage, secondaryButton } from "../../../_components/ui";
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
  skill_pages?: Record<string, number[]>;
  work_history: Employment[];
  education: string[];
  languages: string[];
  projects?: string[];
  certifications?: string[];
  accomplishments?: string[];
};

type ReadResult = {
  budget_paused_at_step?: string;
  profile_status: "pending" | "done" | "failed";
  profile_error: string | null;
  profile: Profile | null;
};

function ProfileFields({ profile }: { profile: Profile }) {
  const sections = [
    ["Projects", profile.projects],
    ["Certifications", profile.certifications],
    ["Accomplishments", profile.accomplishments],
  ] as const;
  const fields = [
    ["Name", profile.name],
    ["Contact email", profile.contact_email],
    ["Location", profile.location],
    ["Current title", profile.current_title],
    ["Years of experience", profile.years_of_experience],
    ["Education", profile.education.join(" · ")],
    ["Languages", profile.languages.join(", ")],
  ] as const;
  return (
    <div className="space-y-5">
      <dl className="grid gap-px overflow-hidden rounded-xl border border-(--line) bg-(--line) sm:grid-cols-2">
        {fields.map(([label, value]) => (
          <div key={label} className="bg-white px-4 py-3">
            <dt className="text-(--subtle)">{label}</dt>
            <dd className="font-medium">{value === null || value === "" ? "Not stated" : value}</dd>
          </div>
        ))}
      </dl>
      <section>
        <h3 className="mb-2 font-semibold">Skills</h3>
        {profile.skills.length ? (
          <ul className="flex flex-wrap gap-2">
            {profile.skills.map((skill, i) => {
              const pages = profile.skill_pages?.[skill];
              return (
                <li key={i} className="rounded-lg bg-(--accent-soft) px-2.5 py-1 text-(--accent)">
                  {skill}
                  {Array.isArray(pages) && pages.length > 0 && (
                    <span className="ml-2 text-xs" title="Source in the original CV">
                      {pages.length === 1 ? "p." : "pp."} {pages.join(", ")}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        ) : <p className="text-(--subtle)">Not stated</p>}
      </section>
      <section>
        <h3 className="mb-2 font-semibold">Work history</h3>
        {profile.work_history.length ? (
          <ul className="space-y-2">
            {profile.work_history.map((job, index) => (
              <li key={index} className="space-y-1 rounded-xl border border-(--line) px-4 py-3">
                <p className="font-semibold">{[job.title, job.company].filter(Boolean).join(" · ") || "Role not stated"}</p>
                <p className="text-(--subtle)">{[job.start, job.end].filter(Boolean).join(" – ")}</p>
                {job.date_warning && <p role="note" className="rounded-lg bg-amber-50 px-3 py-2 text-amber-900">{job.date_warning}</p>}
                {job.summary && <p>{job.summary}</p>}
              </li>
            ))}
          </ul>
        ) : <p className="text-(--subtle)">Not stated</p>}
      </section>
      {sections.map(([title, entries]) => entries?.length ? (
        <section key={title}>
          <h3 className="mb-2 font-semibold">{title}</h3>
          <ul className="space-y-2">
            {entries.map((entry, index) => (
              <li key={index} className="rounded-xl border border-(--line) px-4 py-3">{entry}</li>
            ))}
          </ul>
        </section>
      ) : null)}
    </div>
  );
}

export function CandidateProfile({ candidateId, expanded = false }: { candidateId: string; expanded?: boolean }) {
  const [result, setResult] = useState<ReadResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(expanded);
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
        if (!processing.finished) timer = setTimeout(load, processing.live_match ? 1500 : 3000);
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

  const content = (
    <div className="space-y-4 wrap-anywhere text-sm leading-6">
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
        {!expanded && <CandidateMatch candidateId={candidateId} />}
      </>}
      {(error || result?.profile_status === "pending") && (
        <button
          type="button"
          className={`${secondaryButton} px-4 py-2`}
          disabled={busy}
          onClick={() => setRefresh(value => value + 1)}
        >
          Refresh profile
        </button>
      )}
      {result?.profile_status === "failed" && (
        <button
          type="button"
          className={`${secondaryButton} px-4 py-2`}
          disabled={busy}
          onClick={() => void retry()}
        >
          Retry CV reading
        </button>
      )}
    </div>
  );

  if (expanded) return (
    <section className="space-y-4 rounded-2xl border border-(--line) bg-white p-5 sm:p-6">
      <h2 className="text-lg font-semibold">Candidate profile</h2>
      {content}
    </section>
  );
  return (
    <details className="w-full space-y-3 text-sm" onToggle={event => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">Candidate profile</summary>
      {open && content}
    </details>
  );
}
