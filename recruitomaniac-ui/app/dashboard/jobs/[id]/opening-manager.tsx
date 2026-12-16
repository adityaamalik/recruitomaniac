"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import {
  FormMessage,
  primaryButton,
  secondaryButton,
} from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import { questionLabels, type Opening } from "../../../_lib/openings";
import { ReceivedApplications } from "./received-applications";

export function OpeningManager({
  jobId,
  ready,
}: {
  jobId: string;
  ready: boolean;
}) {
  const [openings, setOpenings] = useState<Opening[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const path = `/recruiter/jobs/${jobId}/openings`;

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch(path, { signal: controller.signal });
        if (!response.ok) throw new Error();
        setOpenings(await response.json());
      } catch {
        if (!controller.signal.aborted)
          setError("Could not load openings for this description.");
      }
    }
    load();
    return () => controller.abort();
  }, [path]);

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
      setOpenings((current) => [opening, ...current]);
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
        current.map((item) =>
          item.id === id ? { ...item, is_open: false } : item,
        ),
      );
    } catch {
      setError("Could not close the opening.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-6 space-y-4 rounded-3xl border border-(--line) bg-white p-6">
      <h2 className="text-xl font-semibold">Job openings</h2>
      {ready ? (
        <details>
          <summary className="cursor-pointer font-semibold">
            Create a job with this description
          </summary>
          <form onSubmit={publish} className="mt-4 space-y-4">
            <p>
              This publishes the current description on the job board. Every
              application includes contact details and a PDF CV.
            </p>
            <fieldset className="space-y-2">
              <legend className="mb-2 font-semibold">
                Additional questions to require
              </legend>
              {Object.entries(questionLabels).map(([key, label]) => (
                <label key={key} className="flex items-center gap-2">
                  <input type="checkbox" name="question" value={key} />
                  {label}
                </label>
              ))}
            </fieldset>
            <button disabled={busy} className={`${primaryButton} px-5 py-2`}>
              Publish job
            </button>
          </form>
        </details>
      ) : (
        <p>Mark this description ready to create a public opening.</p>
      )}
      {error && <FormMessage type="error">{error}</FormMessage>}
      <ul className="divide-y divide-(--line)">
        {openings.map((item) => (
          <li key={item.id} className="space-y-3 py-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              {item.is_open ? (
                <Link
                  className="font-semibold underline"
                  href={`/jobs/${item.id}`}
                >
                  {item.title}
                </Link>
              ) : (
                <span>{item.title} · Closed</span>
              )}
              {item.is_open && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => close(item.id)}
                  className={`${secondaryButton} px-4 py-2`}
                >
                  Close opening
                </button>
              )}
            </div>
            <ReceivedApplications openingId={item.id} />
          </li>
        ))}
      </ul>
    </section>
  );
}
