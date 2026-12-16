import Link from "next/link";
import { Suspense } from "react";
import { connection } from "next/server";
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
      <p role="alert">Could not load openings. Please refresh to try again.</p>
    );
  const jobs: Opening[] = await response.json();
  if (!jobs.length) return <p>There are no open jobs right now.</p>;
  return (
    <ul className="divide-y divide-(--line) border-y border-(--line)">
      {jobs.map((job) => (
        <li key={job.id}>
          <Link
            className="block rounded-lg px-3 py-6 hover:bg-(--surface)"
            href={`/jobs/${job.id}`}
          >
            <h2 className="text-xl font-semibold">{job.title}</h2>
            <p className="mt-1 text-(--body)">
              {job.company} · {job.location}
            </p>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function JobsPage() {
  return (
    <section className="mx-auto max-w-4xl space-y-8 px-5 py-14">
      <h1 className="text-4xl font-semibold tracking-tight">Open jobs</h1>
      <Suspense fallback={<p>Loading openings…</p>}>
        <OpenJobs />
      </Suspense>
    </section>
  );
}
