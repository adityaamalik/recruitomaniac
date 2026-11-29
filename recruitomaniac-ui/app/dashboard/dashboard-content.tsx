"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormMessage, primaryButton, secondaryButton } from "../_components/ui";
import { logOut } from "../_lib/auth";
import { useCurrentUser } from "../_lib/use-current-user";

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
    <section className="rounded-3xl border border-(--line) bg-white p-8">
      <h1 className="text-3xl font-semibold tracking-tight">Welcome</h1>
      <p className="mt-2 text-(--body)">
        You&apos;re logged in as{" "}
        <span className="font-semibold text-(--ink)">{user.email}</span>.
      </p>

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
          {user.company.name}.
        </p>
      </div>

      <p className="mt-6 text-sm text-(--subtle)">
        Your dashboard is on its way: jobs, candidates and interviews will appear
        here.
      </p>

      <div className="mt-8 flex flex-wrap gap-3">
        <Link href="/dashboard/jobs/new" className={`${primaryButton} px-6 py-2.5`}>
          Write a job description
        </Link>
        <button
          type="button"
          onClick={handleLogOut}
          className={`${secondaryButton} px-6 py-2.5`}
        >
          Log out
        </button>
      </div>
    </section>
  );
}
