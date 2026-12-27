"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import {
  FormMessage,
  primaryButton,
  secondaryButton,
} from "../../../_components/ui";
import { Icon } from "../../../_components/icon";
import { apiFetch } from "../../../_lib/api";
import { questionLabels, type Opening } from "../../../_lib/openings";
import { ReceivedApplications } from "./received-applications";

export function OpeningManager({
  jobId,
  ready,
  onOpeningsChanged,
}: {
  jobId: string;
  ready: boolean;
  onOpeningsChanged: () => void;
}) {
  const [openings, setOpenings] = useState<Opening[] | null>(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const path = `/recruiter/jobs/${jobId}/openings`;

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch(path, { signal: controller.signal });
        if (!response.ok) throw new Error();
        const rows: Opening[] = await response.json();
        if (!controller.signal.aborted) setOpenings(rows);
      } catch {
        if (!controller.signal.aborted)
          setError("Could not load openings for this description.");
      }
    }
    load();
    return () => controller.abort();
  }, [path, reload]);

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const questions = new FormData(event.currentTarget).getAll("question");
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ questions }),
      });
      if (!response.ok) throw new Error();
      const opening: Opening = await response.json();
      setOpenings((current) => [opening, ...(current ?? [])]);
      onOpeningsChanged();
    } catch {
      setError(
        "Could not confirm publication. Refresh to check the opening list.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function close(id: string) {
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(`/recruiter/openings/${id}/close`, {
        method: "POST",
      });
      if (!response.ok) throw new Error();
      setOpenings((current) =>
        current?.map((item) =>
          item.id === id ? { ...item, is_open: false } : item,
        ) ?? null,
      );
      onOpeningsChanged();
    } catch {
      setError("Could not close the opening.");
    } finally {
      setBusy(false);
    }
  }

  const openCount = openings?.filter(item => item.is_open).length ?? 0;
  return (
    <div className="space-y-4 text-sm leading-6">
      {ready ? (
        <details className="group/create rounded-xl border border-(--line) bg-(--surface)">
          <summary className="flex cursor-pointer list-none items-center gap-2 rounded-xl px-4 py-3 font-semibold text-(--accent) focus-visible:outline-2 [&::-webkit-details-marker]:hidden">
            <Icon name="briefcase" className="size-4" />
            <span className="flex-1">Create a job with this description</span>
            <Icon name="chevron" className="size-4 group-open/create:rotate-180" />
          </summary>
          <form onSubmit={publish} className="space-y-4 border-t border-(--line) p-4">
            <p className="text-(--body)">Applicants submit their contact details and a PDF CV. Choose which additional questions to show.</p>
            <fieldset className="grid gap-2 sm:grid-cols-2">
              <legend className="mb-2 font-semibold">Application questions</legend>
              {Object.entries(questionLabels).map(([key, label]) => (
                <label key={key} className="flex cursor-pointer items-start gap-2 rounded-lg border border-(--line) bg-white px-3 py-2">
                  <input type="checkbox" name="question" value={key} className="mt-1 accent-(--accent)" />
                  {label}
                </label>
              ))}
            </fieldset>
            <button disabled={busy || openings === null} className={`${primaryButton} px-5 py-2`}>
              Publish job
            </button>
          </form>
        </details>
      ) : (
        <p className="rounded-xl bg-(--surface) px-4 py-3 text-(--body)">Mark this description ready to create a public opening.</p>
      )}
      {error && <FormMessage type="error">{error}</FormMessage>}
      {openings === null && error && (
        <button type="button" className={`${secondaryButton} px-4 py-2`} onClick={() => {
          setError("");
          setReload(value => value + 1);
        }}>Retry loading openings</button>
      )}
      {!openings && !error && <p role="status">Loading openings…</p>}
      {openings?.length === 0 && <p className="rounded-xl border border-dashed border-(--line) p-4 text-(--body)">No openings published for this description yet.</p>}
      {openings && openings.length > 0 && <>
        <p className="font-medium text-(--body)">{openCount} open · {openings.length - openCount} closed</p>
        <ul aria-label="Job openings" className="space-y-3">
          {openings.map(item => (
            <li key={item.id} className="overflow-hidden rounded-xl border border-(--line) bg-white shadow-sm">
              <div className="flex items-start gap-3 p-4 sm:px-5">
                <div className="min-w-0 flex-1">
                  <h3 className="wrap-anywhere text-base font-semibold leading-snug">
                    {item.is_open ? (
                      <Link href={`/jobs/${item.id}`} className="inline-flex max-w-full items-center gap-1 rounded text-(--accent) hover:underline">
                        <span className="min-w-0">{item.title}</span>
                        <Icon name="arrow" className="size-4 shrink-0" />
                        <span className="sr-only"> (public job listing)</span>
                      </Link>
                    ) : item.title}
                  </h3>
                  <p className="mt-1 wrap-anywhere text-(--body)">{item.location}</p>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-2">
                  <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${item.is_open ? "bg-emerald-50 text-emerald-800" : "bg-(--surface) text-(--body)"}`}>
                    {item.is_open ? "Open" : "Closed"}
                  </span>
                  {item.is_open && (
                    <button type="button" disabled={busy} onClick={() => close(item.id)} className={`${secondaryButton} px-3 py-1`}>
                      Close opening
                    </button>
                  )}
                </div>
              </div>
              <div className="border-t border-(--line) bg-(--surface) px-4 py-3 sm:px-5">
                <ReceivedApplications openingId={item.id} />
              </div>
            </li>
          ))}
        </ul>
      </>}
    </div>
  );
}
