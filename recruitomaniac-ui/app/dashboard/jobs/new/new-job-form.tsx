"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type SubmitEvent } from "react";
import {
  FormMessage,
  LoginExpiredMessage,
  fieldClass,
  primaryButton,
  secondaryButton,
  panelClass,
} from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";
import type { JobDescription } from "../../../_lib/job-description";
import { useCurrentUser } from "../../../_lib/use-current-user";
import { JobDescriptionView } from "../job-description-view";

// The API accepts briefs of this length (see JobBrief in the API).
const MIN_LENGTH = 20;
const MAX_LENGTH = 4000;

const EXAMPLE_BRIEF =
  "Senior React developer for our payments team in Berlin. 5+ years of React and TypeScript. Small team, mostly remote.";

type Draft = {
  status: "draft";
  ai_call_id: string;
  description: JobDescription;
};

type Review = Draft | { status: "needs_clarification"; questions: string[] };
type Answer = { question: string; answer: string };

export function NewJobForm() {
  const router = useRouter();
  const { user, error: loginError } = useCurrentUser();
  const [brief, setBrief] = useState("");
  const [questions, setQuestions] = useState<string[]>([]);
  const [draft, setDraft] = useState<(Draft & { brief: string }) | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState<React.ReactNode>(null);
  const [error, setError] = useState<React.ReactNode>(null);
  const questionHeading = useRef<HTMLHeadingElement>(null);
  const resultRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (questions.length) questionHeading.current?.focus();
  }, [questions]);

  useEffect(() => {
    if (draft) resultRef.current?.focus();
  }, [draft]);

  async function requestDraft(answers?: Answer[]) {
    setIsLoading(true);
    setError(null);
    const originalBrief = brief.trim();

    try {
      // JSON omits undefined on first review. An explicit [] skips the questions.
      const response = await apiFetch("/recruiter/requirements/draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief: originalBrief, answers }),
      });

      if (response.ok) {
        const result: Review = await response.json();
        if (result.status === "needs_clarification") {
          setDraft(null);
          setQuestions(result.questions);
        } else {
          setDraft({ ...result, brief: originalBrief });
          setQuestions([]);
        }
        setSaveError(null);
      } else if (response.status === 401) {
        setError(<LoginExpiredMessage />);
      } else {
        const body = await response.json().catch(() => null);
        setError(typeof body?.detail === "string"
          ? body.detail
          : `Couldn't prepare the draft (error ${response.status}). Please try again.`);
      }
    } catch {
      setError("Could not reach the API. Is it running?");
    } finally {
      setIsLoading(false);
    }
  }

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!questions.length) {
      void requestDraft();
      return;
    }
    const form = new FormData(event.currentTarget);
    const answers = questions.map((question, index) => ({
      question,
      answer: String(form.get(`answer-${index}`) ?? "").trim(),
    }));
    void requestDraft(answers.filter(({ answer }) => answer.length > 0));
  }

  async function handleSave() {
    if (!draft) return;
    setIsSaving(true);
    setSaveError(null);

    try {
      const response = await apiFetch("/recruiter/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          brief: draft.brief,
          description: draft.description,
          ai_call_id: draft.ai_call_id,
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
            disabled={isLoading || isSaving}
            onChange={(event) => {
              setBrief(event.target.value);
              if (questions.length) setQuestions([]);
              setError(null);
            }}
            placeholder={`For example: ${EXAMPLE_BRIEF}`}
            className={`${fieldClass} resize-y`}
          />
        </label>

        <p className="text-sm text-(--subtle)">
          {brief.length.toLocaleString("en")} /{" "}
          {MAX_LENGTH.toLocaleString("en")} characters
        </p>

        {questions.length > 0 && (
          <section aria-labelledby="questions-title" className="space-y-4 rounded-xl border border-(--line) bg-(--surface) p-4">
            <div>
              <h2 id="questions-title" ref={questionHeading} tabIndex={-1} className="font-semibold text-(--ink)">
                Clarify the role
              </h2>
              <p className="mt-1 text-(--body)">Answer any questions that help describe the role, or skip this round.</p>
            </div>
            {questions.map((question, index) => (
              <label key={index} className="block font-medium text-(--ink)">
                {question}
                <textarea
                  name={`answer-${index}`}
                  maxLength={1000}
                  rows={2}
                  readOnly={isLoading}
                  className={`${fieldClass} resize-y font-normal`}
                />
              </label>
            ))}
          </section>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <button type="submit"
            disabled={isLoading || isSaving || brief.trim().length < MIN_LENGTH}
            className={`${primaryButton} px-6 py-3`}
          >
            {questions.length ? "Draft with answers" : draft ? "Generate again" : "Generate draft"}
          </button>
          {questions.length > 0 && (
            <button type="button" disabled={isLoading} onClick={() => void requestDraft([])}
              className={`${secondaryButton} px-6 py-3`}>
              Skip and draft
            </button>
          )}
          <span role="status" className="text-(--body)">
            {isLoading && (questions.length ? "Writing draft…" : "Reviewing brief…")}
          </span>
        </div>

        {error && <FormMessage type="error">{error}</FormMessage>}
      </form>

      {draft && (
        // scroll-mt-6 leaves a little space above the result after scrolling.
        <section ref={resultRef} tabIndex={-1} aria-label="Job description draft" className="mt-10 scroll-mt-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-(--line) bg-white px-5 py-4">
            <p className="text-sm text-(--body)">
              Not saved yet. Save it to find it on your dashboard later.
            </p>
            <button
              type="button"
              onClick={handleSave}
              disabled={isSaving || isLoading}
              className={`${primaryButton} px-6 py-2.5`}
            >
              {isSaving ? "Saving..." : "Save job"}
            </button>
          </div>
          {saveError && <FormMessage type="error">{saveError}</FormMessage>}

          <JobDescriptionView job={draft.description} />
        </section>
      )}
    </>
  );
}
