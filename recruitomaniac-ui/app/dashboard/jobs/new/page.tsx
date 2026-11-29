import type { Metadata } from "next";
import Link from "next/link";
import { NewJobForm } from "./new-job-form";

export const metadata: Metadata = {
  title: "New job | Recruitomaniac",
};

export default function NewJobPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <Link
        href="/dashboard"
        className="text-sm font-medium text-(--body) hover:text-(--ink)"
      >
        ← Dashboard
      </Link>
      <h1 className="mt-4 text-3xl font-semibold tracking-tight">New job</h1>
      <p className="mt-2 text-(--body)">
        Describe the role in a few sentences. The AI writes a full job
        description that you can check, save and copy.
      </p>

      <NewJobForm />
    </div>
  );
}
