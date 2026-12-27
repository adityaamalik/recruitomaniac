"use client";

import { Suspense, use, useEffect, useState } from "react";
import { BackLink, FormMessage, LoginExpiredMessage, panelClass } from "../../../../_components/ui";
import { apiFetch } from "../../../../_lib/api";

type Props = PageProps<"/dashboard/candidates/[id]/cv">;

function OpenCv({ params }: Props) {
  const { id } = use(params);
  const [error, setError] = useState<React.ReactNode>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function open() {
      try {
        const response = await apiFetch(
          `/recruiter/candidates/${encodeURIComponent(id)}/cv`,
          {
            cache: "no-store",
            signal: controller.signal,
          },
        );
        if (response.status === 401) {
          setError(<LoginExpiredMessage />);
        } else if (response.status === 404) {
          setError("This CV is unavailable.");
        } else if (response.ok) {
          const { url } = await response.json();
          if (!controller.signal.aborted) window.location.replace(url);
        } else {
          throw new Error();
        }
      } catch {
        if (!controller.signal.aborted)
          setError("Could not open the CV. Refresh to try again.");
      }
    }
    open();
    return () => controller.abort();
  }, [id]);

  return error ? (
    <>
      <FormMessage type="error">{error}</FormMessage>
      <BackLink href={`/dashboard/candidates/${id}`}>Candidate details</BackLink>
    </>
  ) : (
    <p role="status">Opening CV…</p>
  );
}

export default function CvPage(props: Props) {
  return (
    <section className={`${panelClass} mx-auto max-w-3xl space-y-4 text-sm`}>
      <h1 className="text-2xl font-semibold tracking-tight">Candidate CV</h1>
      <Suspense fallback={<p role="status">Opening CV…</p>}>
        <OpenCv {...props} />
      </Suspense>
    </section>
  );
}
