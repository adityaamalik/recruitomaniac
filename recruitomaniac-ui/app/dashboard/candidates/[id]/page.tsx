"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, use, useEffect, useState } from "react";
import { FormMessage } from "../../../_components/ui";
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
  return <section className="mx-auto max-w-3xl space-y-5 rounded-2xl border border-(--line) bg-white p-6 wrap-anywhere">
    {error && <FormMessage type="error">{error}</FormMessage>}
    {row ? <>
      <Link href={`/dashboard/jobs/${row.job_id}`} className="underline">← Back to job</Link>
      <h1 className="text-2xl font-semibold">{row.name}</h1>
      <label>Hiring status <select value={row.status} disabled={saving} onChange={e => void decide(e.target.value)}>
        <option value="new">New</option><option value="shortlisted">Shortlisted</option><option value="rejected">Rejected</option>
      </select></label>
      <p><Link href={`/dashboard/candidates/${id}/cv`} target="_blank" rel="noopener noreferrer" prefetch={false} className="underline">Open CV (new tab)</Link></p>
      <p><Link className="font-semibold underline" href={`/dashboard/candidates/${id}/match`}>View match explanation</Link></p>
      <CandidateProfile candidateId={id} />
      <AiTrace candidateId={id} />
      {row.delete_after && <p>Scheduled for deletion on or after {new Date(row.delete_after).toLocaleDateString()}.</p>}
      <div className="space-y-2 border-t border-(--line) pt-4">
        {confirming ? <>
          <p>Delete this application for {row.name}, including the private PDF, profile and match? This is permanent.</p>
          <div className="flex flex-wrap gap-4">
            <button type="button" className="underline" disabled={saving} onClick={() => setConfirming(false)}>Cancel</button>
            <button type="button" className="font-semibold underline" disabled={saving} onClick={() => void erase()}>Permanently delete application</button>
          </div>
        </> : <button type="button" className="underline" disabled={saving} onClick={() => setConfirming(true)}>Delete candidate</button>}
      </div>
    </> : !error && <p>Loading candidate…</p>}
  </section>;
}

export default function CandidatePage(props: Props) {
  return <Suspense fallback={<p>Loading candidate…</p>}><Review {...props}/></Suspense>;
}
