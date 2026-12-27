"use client";

import Link from "next/link";
import { Icon } from "../../../_components/icon";
import { CandidateProfile } from "./candidate-profile";
import { CvLink } from "./cv-link";
import { useState } from "react";
import { FormMessage, secondaryButton } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import {
  questionLabels,
  type ReceivedApplication,
  type Question,
} from "../../../_lib/openings";

export function ReceivedApplications({ openingId }: { openingId: string }) {
  const [items, setItems] = useState<ReceivedApplication[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function load() {
    setError("");
    setBusy(true);
    try {
      const response = await apiFetch(
        `/recruiter/openings/${openingId}/applications`,
      );
      if (!response.ok) throw new Error();
      setItems(await response.json());
    } catch {
      setError("Could not load applications.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details
      className="group/applications"
      onToggle={event => {
        if (event.target === event.currentTarget && event.currentTarget.open && items === null && !busy) {
          void load();
        }
      }}
    >
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded font-semibold text-(--accent) focus-visible:outline-2 [&::-webkit-details-marker]:hidden">
        <Icon name="users" className="size-4" />
        <span className="flex-1">View applications{items !== null && ` (${items.length})`}</span>
        <Icon name="chevron" className="size-4 group-open/applications:rotate-180" />
      </summary>
      <div className="mt-3 space-y-3">
        {error && <FormMessage type="error">{error}</FormMessage>}
        {busy && <p role="status">Loading applications…</p>}
        {items?.length === 0 && <p>No applications yet.</p>}
        {items?.map(app => (
          <article key={app.candidate_id} className="space-y-2 wrap-anywhere rounded-xl border border-(--line) bg-white p-4">
            <h4 className="font-semibold">
              <Link href={`/dashboard/candidates/${app.candidate_id}`} className="text-(--accent) hover:underline">{app.name}</Link>
            </h4>
            <p className="text-(--body)">{app.city}, {app.country}</p>
            <p>{app.email} · {app.phone}</p>
            <CvLink candidateId={app.candidate_id} filename={app.original_filename} />
            <CandidateProfile candidateId={app.candidate_id} />
            {Object.entries(app.answers).map(([key, answer]) => (
              <p key={key}><strong>{questionLabels[key as Question]}</strong> · {answer}</p>
            ))}
          </article>
        ))}
        {(items !== null || error) && (
          <button type="button" disabled={busy} onClick={load} className={`${secondaryButton} px-4 py-1.5`}>
            Refresh applications
          </button>
        )}
      </div>
    </details>
  );
}
