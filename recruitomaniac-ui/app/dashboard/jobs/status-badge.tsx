import { capitalize, type JobStatus } from "../../_lib/job-description";

/** A small label for a job's status: grey "Draft" or green "Ready". */
export function StatusBadge({ status }: { status: JobStatus }) {
  const colors =
    status === "ready"
      ? "bg-green-50 text-green-800 ring-green-200"
      : "bg-(--surface) text-(--body) ring-(--line)";

  return (
    <span
      className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${colors}`}
    >
      {capitalize(status)}
    </span>
  );
}
