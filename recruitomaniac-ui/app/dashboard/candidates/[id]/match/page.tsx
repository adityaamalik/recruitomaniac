"use client";

import Link from "next/link";
import { Suspense, use } from "react";
import { CandidateMatch } from "../../../jobs/[id]/candidate-match";

function Match({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <main className="mx-auto max-w-3xl space-y-6 rounded-2xl border border-(--line) bg-white p-6">
    <Link href={`/dashboard/candidates/${id}`} className="underline">← Candidate details</Link>
    <h1 className="text-3xl font-semibold">Job match explanation</h1>
    <Link href={`/dashboard/candidates/${id}/cv`} target="_blank" rel="noopener noreferrer" prefetch={false} className="inline-block underline">Open CV (new tab)</Link>
    <CandidateMatch candidateId={id} expanded />
  </main>;
}

export default function MatchPage(props: { params: Promise<{ id: string }> }) {
  return <Suspense fallback={<p>Loading match…</p>}><Match {...props} /></Suspense>;
}
