"use client";

import { useRef, useState, type FormEvent } from "react";
import {
  fieldClass,
  FormMessage,
  primaryButton,
  panelClass,
} from "../../../_components/ui";
import { API_URL } from "../../../_lib/api";
import { questionLabels, type OpeningDetails } from "../../../_lib/openings";

const contactFields = [
  { key: "name", label: "Full name", type: "text", complete: "name" },
  { key: "email", label: "Email", type: "email", complete: "email" },
  { key: "phone", label: "Phone number", type: "tel", complete: "tel" },
  {
    key: "city",
    label: "Current city",
    type: "text",
    complete: "address-level2",
  },
  {
    key: "country",
    label: "Current country",
    type: "text",
    complete: "country-name",
  },
];

export function ApplicationForm({ opening }: { opening: OpeningDetails }) {
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submissionId = useRef("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const cv = fields.get("cv");
    if (!(cv instanceof File) || cv.size > 5 * 1024 * 1024) {
      setError("Choose a PDF of 5 MB or less.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      // Reuse the receipt key if the browser loses the API response.
      submissionId.current ||= crypto.randomUUID();
      const details = Object.fromEntries(
        contactFields.map(({ key }) => [key, fields.get(key)]),
      );
      const answers = Object.fromEntries(
        opening.questions.map((key) => [key, fields.get(key)]),
      );
      const body = new FormData();
      body.set("cv", cv);
      body.set("submission_id", submissionId.current);
      body.set("details", JSON.stringify({ ...details, answers }));
      const response = await fetch(
        `${API_URL}/openings/${opening.id}/applications`,
        {
          method: "POST",
          credentials: "omit",
          body,
        },
      );
      if (response.ok) {
        setSent(true);
      } else {
        const problem = await response.json().catch(() => null);
        setError(
          typeof problem?.detail === "string"
            ? problem.detail
            : "Check your details and PDF, then try again.",
        );
      }
    } catch {
      setError("Could not confirm submission. You can retry from this form.");
    } finally {
      setBusy(false);
    }
  }

  if (sent)
    return (
      <FormMessage type="success">
        Your application for {opening.title} at {opening.company} was received.
      </FormMessage>
    );

  return (
    <form
      id="application"
      onSubmit={submit}
      className={`${panelClass} scroll-mt-32 space-y-4 text-sm`}
    >
      <h2 className="text-lg font-semibold">Apply for this job</h2>
      <p className="text-sm text-(--body)">
        This is a demo. Use fictional contact details and a sample CV.
        Submitting creates a candidate record with your email.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        {contactFields.map(({ key, label, type, complete }) => (
          <label key={key} className="font-medium">
            {label}
            <input
              required
              name={key}
              type={type}
              autoComplete={complete}
              maxLength={key === "phone" ? 40 : 200}
              className={fieldClass}
            />
          </label>
        ))}
      </div>
      {opening.questions.map((key) => (
        <label key={key} className="block">
          {questionLabels[key]}
          {key === "willing_to_relocate" ? (
            <select className={fieldClass} required defaultValue="" name={key}>
              <option value="" disabled>
                Select an answer
              </option>
              <option>Yes</option>
              <option>No</option>
            </select>
          ) : (
            <input
              required
              className={fieldClass}
              maxLength={200}
              name={key}
              type={key === "portfolio" ? "url" : "text"}
            />
          )}
        </label>
      ))}
      <label className="block">
        CV (PDF, up to 5 MB)
        <input
          required
          className={`${fieldClass} min-w-0 file:mr-3 file:cursor-pointer file:rounded-full file:bg-(--accent-soft) file:px-3 file:py-1 file:font-semibold file:text-(--accent)`}
          type="file"
          name="cv"
          accept=".pdf,application/pdf"
        />
      </label>
      {error && <FormMessage type="error">{error}</FormMessage>}
      <button disabled={busy} className={`${primaryButton} px-6 py-3`}>
        {busy ? "Submitting…" : "Submit application"}
      </button>
    </form>
  );
}
