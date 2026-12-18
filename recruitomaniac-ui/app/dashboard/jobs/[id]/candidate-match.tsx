"use client";

import { useState } from "react";
import { apiFetch } from "../../../_lib/api";
import { FormMessage } from "../../../_components/ui";

type MatchReport = {
  status: "pending" | "done" | "failed";
  stale: boolean;
  budget_paused: boolean;
  result: {
    score: number;
    summary: string;
    findings: { requirement: string; supported: boolean; evidence: string[] }[];
  } | null;
};

export function CandidateMatch({ candidateId }: { candidateId: string }) {
  const [report, setReport] = useState<MatchReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function load(retry = false) {
    setBusy(true);
    setError("");
    try {
      const url = `/recruiter/candidates/${candidateId}/match`;
      const response = await apiFetch(retry ? url + "/retry" : url, {
        method: retry ? "POST" : "GET",
        cache: "no-store",
      });
      if (!response.ok) throw new Error();
      setReport(await response.json());
    } catch {
      setError("Could not load the match. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="space-y-2" onToggle={(event) => {
      if (event.currentTarget.open) void load();
    }}>
      <summary className="cursor-pointer font-semibold">Job match</summary>
      {busy && <p role="status">Loading match…</p>}
      {error && <FormMessage type="error">{error}</FormMessage>}
      {report?.stale && <p>The last match is out of date.</p>}
      {report?.status === "pending" && <p>{report.budget_paused ? "Waiting for company AI budget. The worker will retry automatically." : "Waiting for the matching worker."}</p>}
      {report?.status === "failed" && <p>The matching worker could not finish.</p>}
      {report?.result && <>
        <p><strong>{report.result.score}% requirement coverage.</strong> {report.result.summary}</p>
        <ul className="space-y-1">
          {report.result.findings.map(item => (
            <li key={item.requirement}>
              <strong>{item.requirement}</strong> · {item.supported ? "Supported" : "Insufficient evidence"}
              {item.evidence.length > 0 && <span> · {item.evidence.join(", ")}</span>}
            </li>
          ))}
        </ul>
        <p>Review the original CV before making a hiring decision.</p>
      </>}
      {(error || report?.status === "pending") && (
        <button type="button" className="underline" disabled={busy} onClick={() => load()}>Refresh match</button>
      )}
      {report?.status !== "pending" && (report?.stale || report?.status === "failed") && (
        <button type="button" className="underline" disabled={busy} onClick={() => load(true)}>Check again</button>
      )}
    </details>
  );
}
