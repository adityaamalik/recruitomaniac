import Link from "next/link";
import { Suspense } from "react";
import { connection } from "next/server";
import { Icon } from "../../_components/icon";
import { emptyClass, FormMessage } from "../../_components/ui";
import { API_URL } from "../../_lib/api";
import type { Opening } from "../../_lib/openings";

export const metadata = { title: "Open jobs | Recruitomaniac" };

async function OpenJobs() {
  await connection();
  const response = await fetch(`${API_URL}/openings`, {
    cache: "no-store",
  }).catch(() => null);
  if (!response?.ok)
    return (
      <FormMessage type="error">Could not load openings. Please refresh to try again.</FormMessage>
    );
  const jobs: Opening[] = await response.json();
  if (!jobs.length) return <p className={emptyClass}>There are no open jobs right now.</p>;
  return (
    <ul className="space-y-3">
      {jobs.map((job) => (
        <li key={job.id}>
          <Link
            className="flex items-center gap-3 rounded-xl border border-(--line) bg-white p-4 shadow-sm hover:border-(--accent) focus-visible:outline-(--accent) sm:px-5"
            href={`/jobs/${job.id}`}
          >
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-(--accent-soft) text-(--accent)"><Icon name="briefcase" /></span>
            <div className="min-w-0 flex-1 wrap-anywhere">
              <h2 className="text-base font-semibold">{job.title}</h2>
              <p className="mt-1 text-sm text-(--body)">{job.company} · {job.location}</p>
            </div>
            <Icon name="arrow" className="size-4 shrink-0 text-(--accent)" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function JobsPage() {
  return (
    <section className="mx-auto max-w-4xl space-y-5 px-4 py-10 sm:px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Open jobs</h1>
      <Suspense fallback={<p role="status">Loading openings…</p>}>
        <OpenJobs />
      </Suspense>
    </section>
  );
}
