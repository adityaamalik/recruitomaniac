"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type SubmitEvent } from "react";
import {
  FormMessage,
  LoginExpiredMessage,
  fieldClass,
  primaryButton,
  panelClass,
} from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import type { JobDescription } from "../../../_lib/job-description";
import { useAiModels } from "../../../_lib/use-ai-models";
import { useCurrentUser } from "../../../_lib/use-current-user";
import { JobDescriptionView } from "../job-description-view";
import { AiModelPicker } from "./ai-model-picker";

// The API accepts briefs of this length (see JobBrief in the API).
const MIN_LENGTH = 20;
const MAX_LENGTH = 4000;

const EXAMPLE_BRIEF =
  "Senior React developer for our payments team in Berlin. 5+ years of React and TypeScript. Small team, mostly remote.";

// What POST /recruiter/job-descriptions/generate sends back.
type GeneratedJob = {
  ai_call_id: string;
  description: JobDescription;
};

export function NewJobForm() {
  const router = useRouter();
  // Sends visitors who aren't logged in to /login.
  const { user, error: loginError } = useCurrentUser();
  // The AI models the recruiter can pick from, and the one they picked.
  const aiModels = useAiModels();

  const [brief, setBrief] = useState("");
  const [job, setJob] = useState<JobDescription | null>(null);
  // The brief the job was generated from. It's saved with the job, even if the
  // recruiter changes the text box afterwards.
  const [jobBrief, setJobBrief] = useState("");
  // The API's record of the AI call that wrote the job. Saved with the job, so
  // we know which AI model and prompt version wrote it.
  const [aiCallId, setAiCallId] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState<React.ReactNode>(null);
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
        body: JSON.stringify({ brief, model: aiModels.selectedId }),
      });

      if (response.ok) {
        const generated: GeneratedJob = await response.json();
        setJob(generated.description);
        setAiCallId(generated.ai_call_id);
        setJobBrief(brief);
        setSaveError(null);
      } else if (response.status === 401) {
        setError(<LoginExpiredMessage />);
      } else if (response.status === 422) {
        // 422: the brief's length, or a model that isn't available any more.
        // Our API's own messages are text; FastAPI's checks send a list.
        const body = await response.json().catch(() => null);
        setError(
          typeof body?.detail === "string"
            ? body.detail
            : `Write between ${MIN_LENGTH} and ${MAX_LENGTH.toLocaleString("en")} characters.`,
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

  async function handleSave() {
    setIsSaving(true);
    setSaveError(null);

    try {
      const response = await apiFetch("/recruiter/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          brief: jobBrief,
          description: job,
          ai_call_id: aiCallId,
        }),
      });

      if (response.ok) {
        // Open the saved job. isSaving stays true, so it can't be saved twice.
        const saved = await response.json();
        router.push(`/dashboard/jobs/${saved.id}`);
        return;
      }

      setSaveError(
        response.status === 401
          ? <LoginExpiredMessage />
          : `Couldn't save the job (error ${response.status}). Please try again.`,
      );
    } catch {
      setSaveError("Could not reach the API. Is it running?");
    }
    setIsSaving(false);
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
      <form onSubmit={handleSubmit} className={`${panelClass} mt-4 space-y-4 text-sm`}>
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

        <p className="text-sm text-(--subtle)">
          {brief.length.toLocaleString("en")} /{" "}
          {MAX_LENGTH.toLocaleString("en")} characters
        </p>

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0 flex-1 basis-72">
            <AiModelPicker
              models={aiModels.models}
              selectedId={aiModels.selectedId}
              onSelect={aiModels.selectModel}
              error={aiModels.error}
            />
          </div>
          <button
            type="submit"
            // No model selected: there's nothing to generate with (yet).
            disabled={isLoading || !aiModels.selectedId}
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
        <section ref={resultRef} className="mt-10 scroll-mt-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-(--line) bg-white px-5 py-4">
            <p className="text-sm text-(--body)">
              Not saved yet. Save it to find it on your dashboard later.
            </p>
            <button
              type="button"
              onClick={handleSave}
              disabled={isSaving}
              className={`${primaryButton} px-6 py-2.5`}
            >
              {isSaving ? "Saving..." : "Save job"}
            </button>
          </div>
          {saveError && <FormMessage type="error">{saveError}</FormMessage>}

          <JobDescriptionView job={job} />
        </section>
      )}
    </>
  );
}
