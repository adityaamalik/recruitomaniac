import { BackLink, FormMessage, panelClass, primaryButton } from "../../../_components/ui";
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
      <FormMessage type="error">
        Could not load this opening. Please refresh to try again.
      </FormMessage>
    );
  const opening: OpeningDetails = await response.json();
  const jd = opening.description;
  const detail = (
    field: "location" | "work_mode" | "employment_type" | "salary",
    value: string,
  ) => (jd.estimated_fields.includes(field) ? `${value} (estimated)` : value);
  return (
    <>
      <header className={`${panelClass} space-y-3`}>
        <p className="font-semibold text-(--accent)">{opening.company}</p>
        <h1 className="text-3xl font-semibold tracking-tight">{jd.title}</h1>
        <ul className="flex flex-wrap gap-2 text-sm text-(--body)">
          {[
            detail("location", jd.location),
            detail("work_mode", capitalize(jd.work_mode)),
            detail("employment_type", capitalize(jd.employment_type)),
          ].map((value, i) => <li key={i} className="rounded-lg bg-(--surface) px-3 py-1">{value}</li>)}
        </ul>
        <p className="font-medium">{detail("salary", formatSalary(jd.salary))}</p>
        <p className="text-(--body)">{jd.summary}</p>
        <a href="#application" className={`${primaryButton} px-4 py-2 text-sm`}>Apply for this job</a>
      </header>
      <div className="grid gap-4 sm:grid-cols-2">
        {listSections.map(({ key, heading }) => jd[key].length > 0 && (
          <section key={key} className={panelClass}>
            <h2 className="mb-2 text-lg font-semibold">{heading}</h2>
            <ul className="list-disc space-y-1 pl-5 text-sm leading-6 text-(--body) marker:text-(--accent)">
              {jd[key].map((text, i) => <li key={i}>{text}</li>)}
            </ul>
          </section>
        ))}
      </div>
      <ApplicationForm key={opening.id} opening={opening} />
    </>
  );
}

export default function OpeningPage(props: PageProps<"/jobs/[id]">) {
  return (
    <div className="mx-auto max-w-3xl space-y-4 wrap-anywhere px-4 py-10 sm:px-6">
      <BackLink href="/jobs">All jobs</BackLink>
      <Suspense fallback={<p>Loading opening…</p>}>
        <Job {...props} />
      </Suspense>
    </div>
  );
}
