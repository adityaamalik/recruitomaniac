"use client";

import { useEffect, useState } from "react";
import { Icon } from "../../../_components/icon";
import { FormMessage, LoginExpiredMessage, primaryButton, secondaryButton } from "../../../_components/ui";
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
  const [dragging, setDragging] = useState(false);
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

  const disabled = busy || items === null;
  return (
    <div className="space-y-4 text-sm leading-6">
      <label
        className={`relative flex flex-wrap items-center gap-3 rounded-xl border border-dashed p-4 focus-within:ring-2 focus-within:ring-(--accent) sm:p-5 ${dragging ? "border-(--accent) bg-(--accent-soft)" : "border-(--line) bg-(--surface)"}`}
        onDragOver={event => {
          event.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={event => {
          event.preventDefault();
          setDragging(false);
          void upload(Array.from(event.dataTransfer.files));
        }}
      >
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-(--accent-soft) text-(--accent)">
          <Icon name="document" />
        </span>
        <span className="min-w-0 flex-1 basis-40">
          <span className="block text-base font-semibold">Drop CVs here</span>
          <span id="cv-upload-hint" className="block text-(--body)">Fictional PDFs · up to 5 MB per file</span>
        </span>
        <span aria-hidden="true" className={`${primaryButton} px-4 py-2 ${disabled ? "opacity-60" : ""}`}>
          {busy ? "Uploading…" : "Choose PDFs"}
        </span>
        <input
          className="absolute inset-0 h-full w-full cursor-pointer opacity-0 disabled:cursor-default"
          type="file"
          aria-label="Choose CV PDFs"
          aria-describedby="cv-upload-hint"
          accept=".pdf,application/pdf"
          multiple
          disabled={disabled}
          onChange={event => {
            const files = Array.from(event.currentTarget.files ?? []);
            event.currentTarget.value = "";
            void upload(files);
          }}
        />
      </label>
      {error && <FormMessage type="error">{error}</FormMessage>}
      {items === null && error && (
        <button type="button" className={`${secondaryButton} px-4 py-2`} onClick={() => {
          setError(null);
          setAttempt(value => value + 1);
        }}>Retry loading CVs</button>
      )}
      <p role="status" className={notice ? "rounded-xl bg-emerald-50 px-4 py-2 text-emerald-900" : "text-(--body) empty:hidden"}>
        {busy ? "Uploading…" : notice || (items === null && !error ? "Loading uploaded CVs…" : "")}
      </p>
      {items && (
        <section className="space-y-3">
          <h3 className="font-semibold">Uploaded CVs ({items.length})</h3>
          {items.length === 0 && <p className="rounded-xl border border-dashed border-(--line) p-4 text-(--body)">No recruiter uploads yet.</p>}
          <ul className="space-y-3">
            {items.map(cv => (
              <li key={cv.id} className="overflow-hidden rounded-xl border border-(--line) bg-white shadow-sm">
                <div className="flex items-start gap-3 p-4 sm:px-5">
                  <Icon name="document" className="mt-0.5 size-5 shrink-0 text-(--accent)" />
                  <div className="min-w-0 wrap-anywhere">
                    <CvLink candidateId={cv.id} filename={cv.original_filename} />
                    <p className="mt-1 text-(--body)">Uploaded {formatDate(cv.created_at)}</p>
                  </div>
                </div>
                <div className="border-t border-(--line) bg-(--surface) px-4 py-3 sm:px-5">
                  <CandidateProfile candidateId={cv.id} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
