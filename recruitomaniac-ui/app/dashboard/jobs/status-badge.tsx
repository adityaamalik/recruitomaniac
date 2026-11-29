import { capitalize } from "../../_lib/job-description";

/** A small label for a job's status, such as "Draft". */
export function StatusBadge({ status }: { status: string }) {
  return (
    <span className="shrink-0 rounded-full bg-(--surface) px-2.5 py-0.5 text-xs font-semibold text-(--body) ring-1 ring-(--line)">
      {capitalize(status)}
    </span>
  );
}
