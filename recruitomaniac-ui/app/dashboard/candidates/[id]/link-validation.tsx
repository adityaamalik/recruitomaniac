"use client";

import { useEffect, useState } from "react";
import { FormMessage, secondaryButton } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";

import { ClaimValidation, type Research } from "./claim-validation";

const badges = {
  working: "bg-emerald-50 text-emerald-900",
  broken: "bg-rose-50 text-rose-900",
  unverified: "bg-amber-50 text-amber-900",
  skipped: "bg-slate-100 text-slate-700",
  pending: "bg-sky-50 text-sky-900",
};

type Report = {
  status: "waiting_for_match" | "blocked" | "pending" | "done" | "failed" | "not_run";
  research?: Research | null;
  checked_at: string | null;
  links: { url: string; pages: number[]; status: keyof typeof badges; detail?: string }[];
};

export function LinkValidation({ candidateId }: { candidateId: string }) {
  const path = "/recruiter/candidates/" + encodeURIComponent(candidateId) + "/link-validation";
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const response = await apiFetch(path, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error();
        const data: Report = await response.json();
        if (controller.signal.aborted) return;
        setReport(data);
        setError("");
        if (["pending", "waiting_for_match", "blocked"].includes(data.status) || data.research?.status === "running" || data.research?.status === "pending") {
          timer = setTimeout(refresh, data.status === "blocked" ? 10000 : 3000);
        }
      } catch {
        if (!controller.signal.aborted) setError("Could not load the link checks.");
      }
    }
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [path, revision]);

  async function checkAgain(claims = false) {
    setBusy(true);
    try {
      const response = await apiFetch(claims ? path.replace("/link-validation", "/claim-validation/retry") : path + "/retry", { method: "POST" });
      if (!response.ok) throw new Error();
      setReport(previous => previous && (claims
        ? { ...previous, research: { status: "pending" } }
        : { ...previous, status: "pending", links: [], checked_at: null }));
      setRevision(value => value + 1);
    } catch { setError("Could not queue validation. Please try again."); }
    finally { setBusy(false); }
  }

  return <>
  {report && !["waiting_for_match", "blocked"].includes(report.status) &&
    <ClaimValidation research={report.research} busy={busy} onRetry={() => void checkAgain(true)} />}
  <section className="space-y-3 rounded-2xl border border-(--line) bg-white p-5 sm:p-6">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">CV link validation</h2>
      {report && ["done", "failed", "not_run"].includes(report.status) &&
        <button type="button" className={secondaryButton + " px-4 py-2"} disabled={busy} onClick={() => void checkAgain()}>
          {busy ? "Queuing…" : report.status === "not_run" ? "Check links" : "Check again"}
        </button>}
    </div>
    {error && <FormMessage type="error">{error} <button type="button" className="underline" onClick={() => setRevision(v => v + 1)}>Refresh</button></FormMessage>}
    {report && <p role="status" className="text-(--subtle)">{{
      waiting_for_match: "Link checks will start after the job match.",
      blocked: "Waiting for CV reading and matching to succeed.",
      pending: "Checking public links from the CV…",
      failed: "Link validation could not finish. Select Check again to retry.",
      not_run: "This application has no link report yet.",
      done: report.links.length ? "Checked " + new Date(report.checked_at!).toLocaleString() : "No web links found in the CV.",
    }[report.status]}</p>}
    {!!report?.links.length && <ul className="grid gap-2">
      {report.links.map(link => <li key={link.url} className="rounded-xl border border-(--line) p-3">
        <div className="flex items-start justify-between gap-3">
          <span className="break-all font-medium">{link.url}</span>
          <span className={"rounded-full px-2.5 text-xs leading-6 font-semibold capitalize " + badges[link.status]}>{link.status}</span>
        </div>
        <p className="text-(--subtle)">CV {link.pages.length === 1 ? "page" : "pages"} {link.pages.join(", ")}{link.detail && " · " + link.detail}</p>
      </li>)}
    </ul>}
  </section>
  </>;
}
