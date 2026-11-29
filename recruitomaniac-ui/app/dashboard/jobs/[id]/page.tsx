import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { JobDetails } from "./job-details";

export const metadata: Metadata = {
  title: "Job | Recruitomaniac",
};

type Props = PageProps<"/dashboard/jobs/[id]">;

// [id] in the folder name means this page answers any address like
// /dashboard/jobs/1234, and receives "1234" as `params.id`.
export default function JobPage({ params }: Props) {
  return (
    <div className="mx-auto max-w-3xl">
      <Link
        href="/dashboard"
        className="text-sm font-medium text-(--body) hover:text-(--ink)"
      >
        ← Dashboard
      </Link>

      {/* The ID is only known when someone opens the page. <Suspense> shows the
          fallback until then, so Next.js can prepare the rest of the page early. */}
      <Suspense fallback={<p className="mt-8 text-(--body)">Loading the job...</p>}>
        <JobFromAddress params={params} />
      </Suspense>
    </div>
  );
}

async function JobFromAddress({ params }: { params: Props["params"] }) {
  const { id } = await params;
  return <JobDetails id={id} />;
}
