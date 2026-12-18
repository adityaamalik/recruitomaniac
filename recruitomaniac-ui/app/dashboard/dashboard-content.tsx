"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormMessage, primaryButton, secondaryButton } from "../_components/ui";
import { logOut } from "../_lib/auth";
import { useCurrentUser } from "../_lib/use-current-user";
import { JobList } from "./job-list";

export function DashboardContent() {
  const router = useRouter();
  const { user, error } = useCurrentUser();

  function handleLogOut() {
    logOut();
    router.replace("/login");
  }

  if (error) {
    return <FormMessage type="error">{error}</FormMessage>;
  }

  if (!user) {
    return <p className="text-(--body)">Loading your account...</p>;
  }

  return (
    <div className="space-y-6">
      <section className="rounded-3xl border border-(--line) bg-white p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-3xl font-semibold tracking-tight">Welcome</h1>
            <p className="mt-2 text-(--body)">
              You&apos;re logged in as{" "}
              <span className="font-semibold text-(--ink)">{user.email}</span>.
            </p>
          </div>
          <Link className="font-semibold underline" href="/dashboard/ai-usage">AI usage</Link>
          <button
            type="button"
            onClick={handleLogOut}
            className={`${secondaryButton} px-6 py-2.5`}
          >
            Log out
          </button>
        </div>

        <div className="mt-6 rounded-xl bg-(--surface) px-4 py-3">
          <p className="text-xs font-semibold uppercase tracking-wider text-(--subtle)">
            Your company
          </p>
          <p className="mt-1 text-lg font-semibold text-(--ink)">
            {user.company.name}{" "}
            <span className="font-normal text-(--body)">({user.company.domain})</span>
          </p>
          <p className="mt-1 text-sm text-(--body)">
            Everyone who logs in with an @{user.company.domain} email joins{" "}
            {user.company.name} and sees the same jobs.
          </p>
        </div>
      </section>

      <section className="rounded-3xl border border-(--line) bg-white p-6 sm:p-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h2 className="text-2xl font-semibold tracking-tight">Job descriptions</h2>
          <Link href="/dashboard/jobs/new" className={`${primaryButton} px-6 py-2.5`}>
            Write a job description
          </Link>
        </div>

        <div className="mt-6">
          <JobList />
        </div>
      </section>
    </div>
  );
}
