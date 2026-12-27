"use client";

import Link from "next/link";
import { Suspense, use } from "react";
import { Icon } from "../../../../_components/icon";
import { BackLink, secondaryButton } from "../../../../_components/ui";
import { CandidateMatch } from "../../../jobs/[id]/candidate-match";

function Match({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <div className="mx-auto max-w-3xl space-y-4 text-sm leading-6">
      <BackLink href={`/dashboard/candidates/${id}`}>Candidate details</BackLink>
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-(--line) bg-white p-5 sm:p-6">
        <h1 className="text-2xl font-semibold tracking-tight">Job match explanation</h1>
        <Link href={`/dashboard/candidates/${id}/cv`} target="_blank" rel="noopener noreferrer" prefetch={false} className={`${secondaryButton} px-4 py-2`}>
          <Icon name="document" className="size-4" /> Open CV (new tab)
        </Link>
      </header>
      <CandidateMatch candidateId={id} expanded />
    </div>
  );
}

export default function MatchPage(props: { params: Promise<{ id: string }> }) {
  return <Suspense fallback={<p>Loading match…</p>}><Match {...props} /></Suspense>;
}
