"use client";

import { useEffect, useState } from "react";
import { FormMessage, LoginExpiredMessage } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import { formatDate } from "../../../_lib/job-description";
import { CandidateProfile } from "./candidate-profile";
import { CvLink } from "./cv-link";

type UploadedCv = { id: string; original_filename: string; created_at: string };

export function RecruiterUploads({ jobId }: { jobId: string }) {
  const path = `/recruiter/jobs/${jobId}/candidates`;
  const [items, setItems] = useState<UploadedCv[] | null>(null);
  const [error, setError] = useState<React.ReactNode>(null);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch(path, { signal: controller.signal });
        if (response.status === 401) {
          setError(<LoginExpiredMessage />);
          return;
        }
        if (!response.ok) throw new Error();
        const uploads: UploadedCv[] = await response.json();
        if (!controller.signal.aborted) setItems(uploads);
      } catch {
        if (!controller.signal.aborted)
          setError("Could not load uploaded CVs.");
      }
    }
    load();
    return () => controller.abort();
  }, [path, attempt]);

  async function upload(files: File[]) {
    if (busy || items === null || files.length === 0) return;
    setError(null);
    setNotice("");
    if (files.some((file) => file.size > 5 * 1024 * 1024)) {
      setError("Each PDF must be 5 MB or smaller.");
      return;
    }

    setBusy(true);
    try {
      const body = new FormData();
      for (const file of files) body.append("files", file);
      const response = await apiFetch(path, { method: "POST", body });
      if (response.status === 401) {
        setError(<LoginExpiredMessage />);
        return;
      }
      if (!response.ok) {
        const detail = (await response.json()).detail;
        setError(
          typeof detail === "string" ? detail : "Could not upload the CVs.",
        );
        return;
      }
      const saved: UploadedCv[] = await response.json();
      setItems((previous) => [...saved, ...(previous ?? [])]);
      setNotice(
        `Uploaded ${saved.length} ${saved.length === 1 ? "CV" : "CVs"}.`,
      );
    } catch {
      setError(
        "Could not confirm the upload. Refresh the page to check your CVs.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-6 space-y-4 rounded-2xl border border-(--line) bg-white p-6">
      <h2 className="text-xl font-semibold">Recruiter CV uploads</h2>
      <label
        className="block rounded-xl border border-dashed border-(--line) p-4 focus-within:border-(--accent)"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          void upload(Array.from(event.dataTransfer.files));
        }}
      >
        <span className="block font-semibold">
          Choose or drop sample PDFs to upload
        </span>
        <span className="block text-sm text-(--subtle)">
          Use fictional CVs, up to 5 MB per file.
        </span>
        <input
          className="mt-3 block w-full text-sm file:mr-3 file:cursor-pointer file:rounded-full file:bg-(--surface) file:px-4 file:py-2 file:font-semibold"
          type="file"
          accept=".pdf,application/pdf"
          multiple
          disabled={busy || items === null}
          onChange={(event) => {
            const files = Array.from(event.currentTarget.files ?? []);
            event.currentTarget.value = "";
            void upload(files);
          }}
        />
      </label>
      {error && <FormMessage type="error">{error}</FormMessage>}
      {items === null && error && (
        <button
          type="button"
          className="font-semibold underline"
          onClick={() => {
            setError(null);
            setAttempt(attempt + 1);
          }}
        >
          Retry loading CVs
        </button>
      )}
      <p role="status" className="text-sm text-(--subtle)">
        {busy
          ? "Uploading…"
          : notice || (items === null && !error ? "Loading uploaded CVs…" : "")}
      </p>
      {items?.length === 0 && <p>No recruiter uploads yet.</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-(--line)">
          {items.map((cv) => (
            <li
              key={cv.id}
              className="flex flex-wrap items-baseline justify-between gap-2 break-all py-2"
            >
              <CvLink candidateId={cv.id} filename={cv.original_filename} />
              <span className="text-sm text-(--subtle)">
                {formatDate(cv.created_at)}
              </span>
              <CandidateProfile candidateId={cv.id} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
