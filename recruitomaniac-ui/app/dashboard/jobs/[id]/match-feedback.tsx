import { useState } from "react";
import { Icon } from "../../../_components/icon";
import { fieldClass, FormMessage, primaryButton, secondaryButton } from "../../../_components/ui";
import { apiFetch } from "../../../_lib/api";

const ratings = { accurate: "Accurate", too_high: "Too high", too_low: "Too low" };
const findings = { matched: "Matched", partial: "Partially matched", insufficient_evidence: "Insufficient evidence" };
const labels = { ...ratings, ...findings };
type Assessment = keyof typeof labels;

export type Feedback = {
  section: "overall" | "findings" | "nice_to_have";
  position: number;
  assessment: Assessment;
  expected_score?: number | null;
  comment?: string | null;
};

export type ReviewContext = {
  path: string;
  saved: Feedback[];
  readOnly: boolean;
  onSave: (label: Feedback) => void;
};
type Target =
  | { section: "overall"; score: number }
  | { section: "findings" | "nice_to_have"; position: number; original: keyof typeof findings };

const button = secondaryButton + " px-3 py-1 text-sm";

export function MatchFeedback({ review, target }: { review: ReviewContext; target: Target }) {
  const { section } = target;
  const position = target.section === "overall" ? 0 : target.position;
  const saved = review.saved.find(item => item.section === section && item.position === position);
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState<Assessment | "">("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(assessment: Assessment, details?: FormData) {
    const expected = details?.get("expected");
    const body: Feedback = {
      section, position, assessment,
      comment: details?.get("comment")?.toString().trim() || null,
      ...(expected && { expected_score: Number(expected) }),
    };
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(review.path, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (response.status === 409) {
        setError("This match has changed. Refresh the page before reviewing it.");
        return;
      }
      if (!response.ok) throw new Error();
      review.onSave(body);
      setEditing(false);
    } catch {
      setError("Could not save your feedback. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  function edit() {
    setChoice(saved?.assessment ?? "");
    setError("");
    setEditing(true);
  }

  if (review.readOnly && !saved) return null;
  const overall = target.section === "overall";
  const options = overall ? ratings : findings;
  const impossible = (value: string) => overall && (
    (target.score === 0 && value === "too_high") || (target.score === 100 && value === "too_low")
  );
  const prompt = overall ? "How accurate is this score?" : "Is this assessment correct?";
  return <div className="mt-3 space-y-2 border-t border-(--line) pt-3 text-sm">
    {editing ? <form className="space-y-3 rounded-xl bg-(--surface) p-3" onSubmit={event => {
      event.preventDefault();
      if (choice) void save(choice, new FormData(event.currentTarget));
    }}>
      <fieldset disabled={busy} className="min-w-0 space-y-3">
        <legend className="mb-2 font-semibold">{overall ? prompt : "What should the assessment be?"}</legend>
        <div className="flex flex-wrap gap-2">
          {Object.entries(options).map(([value, label]) => {
            const original = !overall && target.original === value;
            if (impossible(value) || (original && !saved)) return null;
            return <label key={value} className="flex cursor-pointer items-center gap-2 rounded-xl border border-(--line) bg-white px-3 py-2 has-checked:border-(--accent) has-checked:text-(--accent)">
              <input type="radio" name="assessment" required value={value} checked={choice === value}
                className="accent-(--accent)" onChange={() => setChoice(value as Assessment)} />
              {label}{original && " (AI assessment)"}
            </label>;
          })}
        </div>
        {overall && choice !== "accurate" && <label className="block font-medium">
          Expected score (optional)
          <input key={choice} type="number" name="expected" placeholder="0–100"
            min={choice === "too_low" ? target.score + 1 : 0}
            max={choice === "too_high" ? target.score - 1 : 100}
            defaultValue={choice === saved?.assessment ? saved?.expected_score ?? "" : ""}
            className={fieldClass + " block max-w-36"} />
        </label>}
        <label className="block font-medium">
          {overall ? "Comment" : "Reason"} (optional)
          <textarea name="comment" rows={2} maxLength={1000} defaultValue={saved?.comment ?? ""}
            className={fieldClass + " block font-normal"} placeholder="What did the model miss or get right?" />
        </label>
        <div className="flex flex-wrap gap-2">
          <button type="submit" className={primaryButton + " px-4 py-2"}>Save feedback</button>
          <button type="button" className={button} onClick={() => { setEditing(false); setError(""); }}>Cancel</button>
        </div>
      </fieldset>
    </form> : saved ? <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p role="status" className="flex items-center gap-2 font-medium text-(--accent)">
          <Icon name="check" className="size-4 shrink-0" />
          Your feedback · {labels[saved.assessment]}{saved.expected_score != null && ` · ${saved.expected_score}%`}
        </p>
        {!review.readOnly && <button type="button" className={button} onClick={edit}>
          {overall && !saved.comment && saved.expected_score == null ? "Edit or add details" : "Edit feedback"}
        </button>}
      </div>
      {saved.comment && <p className="whitespace-pre-wrap text-(--body)">{saved.comment}</p>}
    </> : <div role="group" aria-label={prompt} className="flex flex-wrap items-center justify-between gap-2">
      <p className="font-medium text-(--body)">{prompt}</p>
      <div className="flex flex-wrap gap-2">
        {overall ? (Object.keys(ratings) as (keyof typeof ratings)[]).map(rating =>
          <button key={rating} type="button" className={button} disabled={busy || impossible(rating)} onClick={() => save(rating)}>
            {ratings[rating]}
          </button>,
        ) : <>
          <button type="button" className={button} disabled={busy} onClick={() => save(target.original)}>
            <Icon name="check" className="size-4 text-emerald-700" /> Correct
          </button>
          <button type="button" className={button} disabled={busy} onClick={edit}>
            <Icon name="close" className="size-4 text-rose-700" /> Incorrect
          </button>
        </>}
      </div>
    </div>}
    {busy && <p role="status" className="text-(--subtle)">Saving feedback…</p>}
    {error && <FormMessage type="error">{error}</FormMessage>}
  </div>;
}
