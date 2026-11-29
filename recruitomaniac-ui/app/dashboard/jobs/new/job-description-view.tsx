"use client";

import { useState } from "react";
import { Icon } from "../../../_components/icon";
import { secondaryButton } from "../../../_components/ui";
import {
  capitalize,
  formatSalary,
  listSections,
  toPlainText,
  type EstimatedField,
  type JobDescription,
} from "../../../_lib/job-description";

/** Shows a generated job description, with a button to copy it. */
export function JobDescriptionView({ job }: { job: JobDescription }) {
  const [includeSalary, setIncludeSalary] = useState(true);
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "failed">(
    "idle",
  );

  async function handleCopy() {
    try {
      // The browser's clipboard. It only works on https or localhost.
      await navigator.clipboard.writeText(toPlainText(job, { includeSalary }));
      setCopyStatus("copied");
      // Change the button back after 2 seconds.
      setTimeout(() => setCopyStatus("idle"), 2000);
    } catch {
      setCopyStatus("failed");
    }
  }

  const isEstimated = (field: EstimatedField) =>
    job.estimated_fields.includes(field);

  const details: { label: string; value: string; field: EstimatedField }[] = [
    { label: "Location", value: job.location, field: "location" },
    { label: "Work mode", value: capitalize(job.work_mode), field: "work_mode" },
    {
      label: "Employment type",
      value: capitalize(job.employment_type),
      field: "employment_type",
    },
    { label: "Salary", value: formatSalary(job.salary), field: "salary" },
  ];

  return (
    <article className="rounded-3xl border border-(--line) bg-white p-6 sm:p-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <h2 className="text-2xl font-semibold tracking-tight">{job.title}</h2>

        <div className="flex flex-wrap items-center gap-4">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-(--body)">
            <input
              type="checkbox"
              checked={includeSalary}
              onChange={(event) => setIncludeSalary(event.target.checked)}
              className="size-4 accent-(--accent)"
            />
            Include salary
          </label>
          <button
            type="button"
            onClick={handleCopy}
            className={`${secondaryButton} px-5 py-2.5 text-sm`}
          >
            <Icon name={copyStatus === "copied" ? "check" : "copy"} className="size-4" />
            {copyStatus === "copied" ? "Copied" : "Copy"}
          </button>
        </div>
      </div>

      {copyStatus === "failed" && (
        <p role="alert" className="mt-3 text-sm text-red-700">
          Couldn&apos;t copy. Select the text and copy it yourself.
        </p>
      )}

      {job.estimated_fields.length > 0 && (
        <p className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
          The brief didn&apos;t mention everything, so the AI estimated the
          details marked <EstimateBadge />. Please check them.
        </p>
      )}

      {/* <dl> is a list of labels (<dt>) and values (<dd>). */}
      <dl className="mt-6 grid gap-4 sm:grid-cols-2">
        {details.map((detail) => (
          <div key={detail.label} className="rounded-xl bg-(--surface) px-4 py-3">
            <dt className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-(--subtle)">
              {detail.label}
              {isEstimated(detail.field) && <EstimateBadge />}
            </dt>
            <dd className="mt-1 font-medium text-(--ink)">{detail.value}</dd>
          </div>
        ))}
      </dl>

      <Section heading="About the role">
        <p className="text-(--body)">{job.summary}</p>
      </Section>

      {listSections.map((section) =>
        job[section.key].length > 0 ? (
          <Section key={section.key} heading={section.heading}>
            <ul className="list-disc space-y-1.5 pl-5 text-(--body) marker:text-(--accent)">
              {/* The position is the key, because two items could have the same text. */}
              {job[section.key].map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </Section>
        ) : null,
      )}
    </article>
  );
}

function Section({
  heading,
  children,
}: {
  heading: string;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-8">
      <h3 className="mb-3 text-lg font-semibold">{heading}</h3>
      {children}
    </section>
  );
}

function EstimateBadge() {
  return (
    <span className="whitespace-nowrap rounded-full bg-amber-100 px-2 py-0.5 text-[0.7rem] font-semibold normal-case tracking-normal text-amber-900">
      AI estimate
    </span>
  );
}
