"use client";

import { useEffect, useState, type SubmitEvent } from "react";
import {
  FormMessage,
  LoginExpiredMessage,
  fieldClass,
  primaryButton,
  secondaryButton,
} from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import {
  capitalize,
  listSections,
  type EstimatedField,
  type Job,
  type JobDescription,
} from "../../../_lib/job-description";
import { EstimateBadge } from "../job-description-view";

const WORK_MODES = ["on-site", "hybrid", "remote"] as const;
const EMPLOYMENT_TYPES = ["full-time", "part-time", "contract", "internship"] as const;
const PERIODS = ["year", "month", "hour"] as const;

const LEAVE_MESSAGE = "You have unsaved changes. Leave without saving?";

// What's in the form while the recruiter types. Lists are one text box each
// (one item per line), and numbers are text, so a box can be empty while typing.
type FormValues = {
  title: string;
  summary: string;
  location: string;
  work_mode: JobDescription["work_mode"];
  employment_type: JobDescription["employment_type"];
  salary_minimum: string;
  salary_maximum: string;
  currency: string;
  period: JobDescription["salary"]["period"];
  responsibilities: string;
  requirements: string;
  nice_to_have: string;
  benefits: string;
  estimated_fields: EstimatedField[];
};

// Which AI estimate each form field belongs to. Changing the field removes the mark.
const estimateOf: Partial<Record<keyof FormValues, EstimatedField>> = {
  location: "location",
  work_mode: "work_mode",
  employment_type: "employment_type",
  salary_minimum: "salary",
  salary_maximum: "salary",
  currency: "salary",
  period: "salary",
};

function toFormValues(job: JobDescription): FormValues {
  return {
    title: job.title,
    summary: job.summary,
    location: job.location,
    work_mode: job.work_mode,
    employment_type: job.employment_type,
    salary_minimum: String(job.salary.minimum),
    salary_maximum: String(job.salary.maximum),
    currency: job.salary.currency,
    period: job.salary.period,
    responsibilities: job.responsibilities.join("\n"),
    requirements: job.requirements.join("\n"),
    nice_to_have: job.nice_to_have.join("\n"),
    benefits: job.benefits.join("\n"),
    estimated_fields: job.estimated_fields,
  };
}

/** "• Build features\n\n- Review code" → ["Build features", "Review code"] */
function toList(text: string) {
  return text
    .split("\n")
    .map((line) => line.replace(/^[•*-]\s*/, "").trim()) // drop pasted bullets
    .filter((line) => line !== "");
}

function toDescription(values: FormValues): JobDescription {
  return {
    title: values.title.trim(),
    summary: values.summary.trim(),
    location: values.location.trim(),
    work_mode: values.work_mode,
    employment_type: values.employment_type,
    salary: {
      minimum: Number(values.salary_minimum),
      maximum: Number(values.salary_maximum),
      currency: values.currency.trim().toUpperCase(),
      period: values.period,
    },
    responsibilities: toList(values.responsibilities),
    requirements: toList(values.requirements),
    nice_to_have: toList(values.nice_to_have),
    benefits: toList(values.benefits),
    estimated_fields: values.estimated_fields,
  };
}

/** A form with a field for each part of the job description. */
export function JobEditForm({
  job,
  onSaved,
  onCancel,
}: {
  job: Job;
  onSaved: (job: Job) => void;
  onCancel: () => void;
}) {
  // The values the form started with, to tell if anything changed.
  const [initialValues] = useState(() => toFormValues(job.description));
  const [values, setValues] = useState(initialValues);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<React.ReactNode>(null);

  const hasChanges = JSON.stringify(values) !== JSON.stringify(initialValues);

  /** Change one field. If it was an AI estimate, the recruiter has now set it. */
  function setField<Key extends keyof FormValues>(key: Key, value: FormValues[Key]) {
    const estimate = estimateOf[key];
    setValues((current) => ({
      ...current,
      [key]: value,
      estimated_fields: current.estimated_fields.filter((field) => field !== estimate),
    }));
  }

  /** The recruiter says an AI estimate is right, without changing it. */
  function confirmEstimate(field: EstimatedField) {
    setValues((current) => ({
      ...current,
      estimated_fields: current.estimated_fields.filter((f) => f !== field),
    }));
  }

  // Warn before leaving with unsaved changes.
  useEffect(() => {
    if (!hasChanges) {
      return;
    }

    // Closing the tab, reloading, or typing another address.
    function warnBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault(); // makes the browser ask "Leave site?"
    }

    // Links inside the app don't reload the page, so they need their own check.
    // `true` runs this before the link's own click handler.
    function confirmLinkClick(event: MouseEvent) {
      const link = (event.target as Element).closest("a");
      if (link && !window.confirm(LEAVE_MESSAGE)) {
        event.preventDefault();
        event.stopPropagation();
      }
    }

    window.addEventListener("beforeunload", warnBeforeUnload);
    document.addEventListener("click", confirmLinkClick, true);

    // React runs this when the changes are saved or the form closes.
    return () => {
      window.removeEventListener("beforeunload", warnBeforeUnload);
      document.removeEventListener("click", confirmLinkClick, true);
    };
  }, [hasChanges]);

  function handleCancel() {
    if (hasChanges && !window.confirm("Discard your changes?")) {
      return;
    }
    onCancel();
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    const description = toDescription(values);
    if (description.salary.maximum < description.salary.minimum) {
      setError("The maximum salary can't be lower than the minimum.");
      return;
    }

    setIsSaving(true);
    try {
      const response = await apiFetch(`/recruiter/jobs/${job.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        // updated_at tells the API which version these edits are based on.
        body: JSON.stringify({ description, updated_at: job.updated_at }),
      });

      if (response.ok) {
        onSaved(await response.json());
        return;
      }

      if (response.status === 409) {
        setError(
          <>
            Someone else changed this job while you were editing it.{" "}
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="cursor-pointer font-semibold underline"
            >
              Reload
            </button>{" "}
            to see their version. Copy anything you want to keep first.
          </>,
        );
      } else if (response.status === 401) {
        setError(<LoginExpiredMessage />);
      } else if (response.status === 422) {
        setError("Some fields aren't valid. Please check them.");
      } else {
        setError(`Couldn't save the changes (error ${response.status}).`);
      }
    } catch {
      setError("Could not reach the API. Is it running?");
    }
    setIsSaving(false);
  }

  /** The "AI estimate" badge and its "It's correct" button, if the field has one. */
  function estimateMark(field: EstimatedField) {
    if (!values.estimated_fields.includes(field)) {
      return null;
    }
    return (
      <>
        <EstimateBadge />
        <button
          type="button"
          onClick={() => confirmEstimate(field)}
          className="cursor-pointer text-xs font-semibold text-(--accent) hover:underline"
        >
          It&apos;s correct
        </button>
      </>
    );
  }

  // text-base: the same text size in every box, even inside a small label.
  const inputClass = `${fieldClass} text-base font-normal text-(--ink)`;
  const labelClass = "block text-sm font-medium text-(--ink)";
  const labelRow = "flex flex-wrap items-center gap-2";

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-6 rounded-3xl border border-(--line) bg-white p-6 sm:p-8"
    >
      <label className={labelClass}>
        Job title
        <input
          required
          value={values.title}
          onChange={(event) => setField("title", event.target.value)}
          className={inputClass}
        />
      </label>

      <div className="grid gap-6 sm:grid-cols-2">
        {/* These labels sit next to the "It's correct" button, not around it,
            so htmlFor links each label to its box by the box's id. */}
        <div>
          <div className={labelRow}>
            <label htmlFor="job-location" className={labelClass}>
              Location
            </label>
            {estimateMark("location")}
          </div>
          <input
            id="job-location"
            required
            value={values.location}
            onChange={(event) => setField("location", event.target.value)}
            className={inputClass}
          />
        </div>

        <div>
          <div className={labelRow}>
            <label htmlFor="job-work-mode" className={labelClass}>
              Work mode
            </label>
            {estimateMark("work_mode")}
          </div>
          <select
            id="job-work-mode"
            value={values.work_mode}
            onChange={(event) =>
              setField("work_mode", event.target.value as FormValues["work_mode"])
            }
            className={inputClass}
          >
            {WORK_MODES.map((mode) => (
              <option key={mode} value={mode}>
                {capitalize(mode)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <div className={labelRow}>
            <label htmlFor="job-employment-type" className={labelClass}>
              Employment type
            </label>
            {estimateMark("employment_type")}
          </div>
          <select
            id="job-employment-type"
            value={values.employment_type}
            onChange={(event) =>
              setField(
                "employment_type",
                event.target.value as FormValues["employment_type"],
              )
            }
            className={inputClass}
          >
            {EMPLOYMENT_TYPES.map((type) => (
              <option key={type} value={type}>
                {capitalize(type)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* <fieldset> groups the salary's four boxes under one heading (<legend>). */}
      <fieldset>
        <legend className={`${labelRow} text-sm font-medium text-(--ink)`}>
          Salary {estimateMark("salary")}
        </legend>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <label className="text-xs text-(--subtle)">
            From
            <input
              type="number"
              required
              min={0}
              value={values.salary_minimum}
              onChange={(event) => setField("salary_minimum", event.target.value)}
              className={inputClass}
            />
          </label>
          <label className="text-xs text-(--subtle)">
            To
            <input
              type="number"
              required
              min={0}
              value={values.salary_maximum}
              onChange={(event) => setField("salary_maximum", event.target.value)}
              className={inputClass}
            />
          </label>
          <label className="text-xs text-(--subtle)">
            Currency
            <input
              required
              minLength={3}
              maxLength={3}
              pattern="[A-Za-z]{3}"
              title="A three-letter code, such as EUR"
              value={values.currency}
              onChange={(event) => setField("currency", event.target.value)}
              className={`${inputClass} uppercase`}
            />
          </label>
          <label className="text-xs text-(--subtle)">
            Per
            <select
              value={values.period}
              onChange={(event) =>
                setField("period", event.target.value as FormValues["period"])
              }
              className={inputClass}
            >
              {PERIODS.map((period) => (
                <option key={period} value={period}>
                  {period}
                </option>
              ))}
            </select>
          </label>
        </div>
      </fieldset>

      <label className={labelClass}>
        About the role
        <textarea
          required
          rows={4}
          value={values.summary}
          onChange={(event) => setField("summary", event.target.value)}
          className={`${inputClass} resize-y`}
        />
      </label>

      {listSections.map((section) => (
        <label key={section.key} className={labelClass}>
          {section.heading}{" "}
          <span className="font-normal text-(--subtle)">(one per line)</span>
          <textarea
            // One more row than there are lines, and at least 3.
            rows={Math.max(3, values[section.key].split("\n").length + 1)}
            value={values[section.key]}
            onChange={(event) => setField(section.key, event.target.value)}
            className={`${inputClass} resize-y`}
          />
        </label>
      ))}

      {error && <FormMessage type="error">{error}</FormMessage>}

      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={isSaving} className={`${primaryButton} px-6 py-3`}>
          {isSaving ? "Saving..." : "Save changes"}
        </button>
        <button
          type="button"
          onClick={handleCancel}
          disabled={isSaving}
          className={`${secondaryButton} px-6 py-3`}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
