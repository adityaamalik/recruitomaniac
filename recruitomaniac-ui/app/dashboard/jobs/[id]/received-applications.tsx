"use client";

import { CandidateProfile } from "./candidate-profile";
import { CvLink } from "./cv-link";
import { useState } from "react";
import { FormMessage } from "../../../_components/ui";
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
    <div className="space-y-2">
      <button
        disabled={busy}
        onClick={load}
        type="button"
        className="text-sm font-semibold underline"
      >
        {busy
          ? "Loading…"
          : items
            ? "Refresh applications"
            : "View applications"}
      </button>
      {error && <FormMessage type="error">{error}</FormMessage>}
      {items?.length === 0 && <p>No applications yet.</p>}
      {items?.map((app) => (
        <article
          key={app.candidate_id}
          className="space-y-1 break-words rounded-xl bg-(--surface) p-4"
        >
          <h3 className="font-semibold">{app.name}</h3>
          <p>
            {app.city}, {app.country}
          </p>
          <p>
            {app.email} · {app.phone}
          </p>
          <CvLink
            candidateId={app.candidate_id}
            filename={app.original_filename}
          />
          <CandidateProfile candidateId={app.candidate_id} />
          {Object.entries(app.answers).map(([key, answer]) => (
            <p key={key}>
              {questionLabels[key as Question]} · {answer}
            </p>
          ))}
        </article>
      ))}
    </div>
  );
}
