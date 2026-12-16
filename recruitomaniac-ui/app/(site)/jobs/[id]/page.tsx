import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { API_URL } from "../../../_lib/api";
import {
  capitalize,
  formatSalary,
  listSections,
} from "../../../_lib/job-description";
import type { OpeningDetails } from "../../../_lib/openings";
import { ApplicationForm } from "./application-form";

export const metadata = { title: "Job opening | Recruitomaniac" };

async function Job({ params }: PageProps<"/jobs/[id]">) {
  const { id } = await params;
  const response = await fetch(
    `${API_URL}/openings/${encodeURIComponent(id)}`,
    { cache: "no-store" },
  ).catch(() => null);
  if (response?.status === 404 || response?.status === 422) notFound();
  if (!response?.ok)
    return (
      <p role="alert">
        Could not load this opening. Please refresh to try again.
      </p>
    );
  const opening: OpeningDetails = await response.json();
  const jd = opening.description;
  const detail = (
    field: "location" | "work_mode" | "employment_type" | "salary",
    value: string,
  ) => (jd.estimated_fields.includes(field) ? `${value} (estimated)` : value);
  return (
    <>
      <header className="space-y-3">
        <p className="font-semibold text-(--accent)">{opening.company}</p>
        <h1 className="text-4xl font-semibold tracking-tight">{jd.title}</h1>
        <p>
          {[
            detail("location", jd.location),
            detail("work_mode", capitalize(jd.work_mode)),
            detail("employment_type", capitalize(jd.employment_type)),
          ].join(" · ")}
        </p>
        <p>{detail("salary", formatSalary(jd.salary))}</p>
      </header>
      <p className="text-lg text-(--body)">{jd.summary}</p>
      {listSections.map(
        ({ key, heading }) =>
          jd[key].length > 0 && (
            <section key={key}>
              <h2 className="mb-2 text-xl font-semibold">{heading}</h2>
              <ul className="list-disc space-y-1 pl-5">
                {jd[key].map((text, i) => (
                  <li key={i}>{text}</li>
                ))}
              </ul>
            </section>
          ),
      )}
      <ApplicationForm opening={opening} />
    </>
  );
}

export default function OpeningPage(props: PageProps<"/jobs/[id]">) {
  return (
    <div className="mx-auto max-w-3xl space-y-7 px-5 py-12">
      <Link href="/jobs" className="font-semibold underline">
        ← All jobs
      </Link>
      <Suspense fallback={<p>Loading opening…</p>}>
        <Job {...props} />
      </Suspense>
    </div>
  );
}
