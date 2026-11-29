"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type SubmitEvent } from "react";
import { FormMessage, fieldClass, primaryButton } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import type { JobDescription } from "../../../_lib/job-description";
import { useCurrentUser } from "../../../_lib/use-current-user";
import { JobDescriptionView } from "./job-description-view";

// The API accepts briefs of this length (see JobBrief in the API).
const MIN_LENGTH = 20;
const MAX_LENGTH = 4000;

const EXAMPLE_BRIEF =
  "Senior React developer for our payments team in Berlin. 5+ years of React and TypeScript. Small team, mostly remote.";

export function NewJobForm() {
  // Sends visitors who aren't logged in to /login.
  const { user, error: loginError } = useCurrentUser();

  const [brief, setBrief] = useState("");
  const [job, setJob] = useState<JobDescription | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  // React.ReactNode, so a message can contain a link. null means no error.
  const [error, setError] = useState<React.ReactNode>(null);

  // useRef keeps a reference to the result on the page, so we can scroll to it.
  const resultRef = useRef<HTMLElement>(null);

  // When a new job description arrives, scroll down to it.
  useEffect(() => {
    if (job) {
      resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [job]);

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsLoading(true);
    setError(null);

    try {
      const response = await apiFetch("/recruiter/job-descriptions/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief }),
      });

      if (response.ok) {
        setJob(await response.json());
      } else if (response.status === 401) {
        setError(
          <>
            Your login has expired.{" "}
            <Link href="/login" className="font-semibold underline">
              Log in again
            </Link>
            .
          </>,
        );
      } else if (response.status === 422) {
        setError(
          `Write between ${MIN_LENGTH} and ${MAX_LENGTH.toLocaleString("en")} characters.`,
        );
      } else {
        // Our API explains problems in "detail", e.g. "The AI is unavailable right now."
        // .catch: if the body isn't JSON, use null instead of failing.
        const body = await response.json().catch(() => null);
        setError(
          body?.detail ?? `Something went wrong (error ${response.status}).`,
        );
      }
    } catch {
      // fetch fails like this when the API can't be reached at all.
      setError("Could not reach the API. Is it running?");
    } finally {
      // `finally` runs whether the request worked or not.
      setIsLoading(false);
    }
  }

  if (loginError) {
    return (
      <div className="mt-8">
        <FormMessage type="error">{loginError}</FormMessage>
      </div>
    );
  }

  if (!user) {
    return <p className="mt-8 text-(--body)">Loading...</p>;
  }

  return (
    <>
      <form onSubmit={handleSubmit} className="mt-8 space-y-4">
        <label className="block text-sm font-medium text-(--ink)">
          About the role
          <textarea
            required
            minLength={MIN_LENGTH}
            maxLength={MAX_LENGTH}
            rows={5}
            value={brief}
            onChange={(event) => setBrief(event.target.value)}
            placeholder={`For example: ${EXAMPLE_BRIEF}`}
            className={`${fieldClass} resize-y`}
          />
        </label>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="text-sm text-(--subtle)">
            {brief.length.toLocaleString("en")} /{" "}
            {MAX_LENGTH.toLocaleString("en")} characters
          </p>
          <button
            type="submit"
            disabled={isLoading}
            className={`${primaryButton} px-6 py-3`}
          >
            {isLoading
              ? "Writing job description..."
              : job
                ? "Generate again"
                : "Generate"}
          </button>
        </div>

        {error && <FormMessage type="error">{error}</FormMessage>}
      </form>

      {job && (
        // scroll-mt-6 leaves a little space above the result after scrolling.
        <section ref={resultRef} className="mt-10 scroll-mt-6">
          <JobDescriptionView job={job} />
        </section>
      )}
    </>
  );
}
