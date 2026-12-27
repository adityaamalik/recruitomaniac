"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, use, useEffect, useState } from "react";
import { Icon } from "../../../_components/icon";
import { FormMessage, primaryButton, secondaryButton } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import type { CandidateRow } from "../../jobs/[id]/candidate-list";
import { AiTrace } from "./ai-trace";
import { CandidateProfile } from "../../jobs/[id]/candidate-profile";

type Props = { params: Promise<{ id: string }> };

function Review({ params }: Props) {
  const { id } = use(params);
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [row, setRow] = useState<CandidateRow | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const path = "/recruiter/candidates/" + encodeURIComponent(id);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch(path, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (!controller.signal.aborted) setRow(data);
      } catch {
        if (!controller.signal.aborted) setError("Could not load this candidate.");
      }
    }
    void load();
    return () => controller.abort();
  }, [path]);
  async function decide(status: string) {
    setSaving(true);
    setError("");
    try {
      const response = await apiFetch(path + "/status", { method: "PATCH",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status }) });
      if (!response.ok) throw new Error();
      setRow(await response.json());
    } catch { setError("Could not save this decision."); }
    finally { setSaving(false); }
  }
  async function erase() {
    if (!row || !confirming || saving) return;
    setSaving(true);
    setError("");
    try {
      const response = await apiFetch(path, { method: "DELETE" });
      if (!response.ok) throw new Error();
      router.replace(`/dashboard/jobs/${row.job_id}`);
    } catch {
      setError("Could not remove the candidate. Refresh and try again.");
      setSaving(false);
    }
  }
  const statusColors = {
    new: "border-sky-200 bg-sky-50 text-sky-900",
    shortlisted: "border-emerald-200 bg-emerald-50 text-emerald-900",
    rejected: "border-rose-200 bg-rose-50 text-rose-900",
  };

  return (
    <div className="mx-auto max-w-3xl space-y-4 wrap-anywhere text-sm leading-6">
      {error && <FormMessage type="error">{error}</FormMessage>}
      {!row && !error && <p role="status">Loading candidate…</p>}
      {row && <>
        <Link href={`/dashboard/jobs/${row.job_id}`} className="inline-flex items-center gap-2 font-medium text-(--body) hover:underline">
          <Icon name="arrow" className="size-4 rotate-180" /> Back to job
        </Link>
        <header className="overflow-hidden rounded-2xl border border-(--line) bg-white">
          <div className="flex flex-wrap items-center justify-between gap-5 p-5 sm:p-6">
            <div className="flex min-w-0 items-center gap-3">
              <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-(--accent-soft) text-(--accent)">
                <Icon name="user" />
              </span>
              <h1 className="min-w-0 text-2xl leading-tight font-semibold tracking-tight">{row.name}</h1>
            </div>
            <label className="flex flex-wrap items-center gap-2 font-medium">
              Hiring status
              <select value={row.status} disabled={saving} onChange={event => void decide(event.target.value)}
                className={`rounded-lg border px-3 py-2 font-semibold ${statusColors[row.status]}`}>
                <option value="new">New</option>
                <option value="shortlisted">Shortlisted</option>
                <option value="rejected">Rejected</option>
              </select>
            </label>
          </div>
          <div className="flex flex-wrap gap-2 border-t border-(--line) bg-(--surface) px-5 py-3 sm:px-6">
            <Link href={`/dashboard/candidates/${id}/match`} className={`${primaryButton} px-4 py-2`}>
              <Icon name="focus" className="size-4" /> View match explanation
            </Link>
            <Link href={`/dashboard/candidates/${id}/cv`} target="_blank" rel="noopener noreferrer" prefetch={false} className={`${secondaryButton} px-4 py-2`}>
              <Icon name="document" className="size-4" /> Open CV (new tab)
            </Link>
          </div>
        </header>
        <CandidateProfile candidateId={id} expanded />
        <AiTrace candidateId={id} />
        <section className="space-y-3 rounded-2xl border border-(--line) bg-white p-5 sm:p-6">
          <h2 className="text-lg font-semibold">Application removal</h2>
          {row.delete_after && <p>Scheduled for deletion on or after {new Date(row.delete_after).toLocaleDateString()}.</p>}
          {confirming && <p role="alert">Delete this application for {row.name}, including the private PDF, profile and match? This is permanent.</p>}
          <div className="flex flex-wrap gap-2">
            {confirming && <button type="button" className={`${secondaryButton} px-4 py-2`} disabled={saving} onClick={() => setConfirming(false)}>Cancel</button>}
            <button type="button" disabled={saving}
              className="rounded-full border border-rose-200 bg-rose-50 px-4 py-2 font-semibold text-rose-800 hover:bg-rose-100 disabled:opacity-60"
              onClick={confirming ? () => void erase() : () => setConfirming(true)}>
              {confirming ? "Permanently delete application" : "Delete candidate"}
            </button>
          </div>
        </section>
      </>}
    </div>
  );
}

export default function CandidatePage(props: Props) {
  return <Suspense fallback={<p>Loading candidate…</p>}><Review {...props}/></Suspense>;
}
