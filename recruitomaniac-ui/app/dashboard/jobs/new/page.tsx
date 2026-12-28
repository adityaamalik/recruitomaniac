import type { Metadata } from "next";
import { BackLink, panelClass } from "../../../_components/ui";
import { NewJobForm } from "./new-job-form";

export const metadata: Metadata = {
  title: "New job | Recruitomaniac",
};

export default function NewJobPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <BackLink href="/dashboard">Dashboard</BackLink>
      <header className={`${panelClass} mt-4`}>
        <h1 className="text-2xl font-semibold tracking-tight">New job</h1>
        <p className="mt-2 text-sm leading-6 text-(--body)">
          Describe the work and the skills it takes. If the role needs clarification,
          you can answer a few questions or skip straight to a draft.
        </p>
      </header>

      <NewJobForm />
    </div>
  );
}
