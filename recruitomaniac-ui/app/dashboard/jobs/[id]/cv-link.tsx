import Link from "next/link";

export function CvLink({
  candidateId,
  filename,
}: {
  candidateId: string;
  filename: string;
}) {
  return (
    <Link
      href={`/dashboard/candidates/${candidateId}/cv`}
      target="_blank"
      rel="noopener noreferrer"
      prefetch={false}
      className="font-semibold underline"
    >
      View CV · {filename}
      <span className="sr-only"> (opens in a new tab)</span>
    </Link>
  );
}
