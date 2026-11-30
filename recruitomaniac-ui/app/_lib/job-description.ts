// A job description, as returned by the API's POST /recruiter/job-descriptions/generate.
// It mirrors the `JobDescription` class in recruitomaniac-api/app/ai/job_description.py,
// so if you change one, change the other.

export type Salary = {
  minimum: number;
  maximum: number;
  currency: string; // three-letter code, such as "EUR"
  period: "year" | "month" | "hour";
};

// The facts the AI may have estimated because the brief didn't give them.
export type EstimatedField =
  | "location"
  | "work_mode"
  | "employment_type"
  | "salary";

export type JobDescription = {
  title: string;
  summary: string;
  responsibilities: string[];
  requirements: string[];
  nice_to_have: string[];
  benefits: string[];
  location: string;
  work_mode: "on-site" | "hybrid" | "remote";
  employment_type: "full-time" | "part-time" | "contract" | "internship";
  salary: Salary;
  estimated_fields: EstimatedField[];
};

// A saved job, as returned by GET /recruiter/jobs (the list).
// It mirrors `JobSummary` in recruitomaniac-api/app/routes/recruiter.py.
// A job starts as a "draft". The recruiter marks it "ready" after checking it.
export type JobStatus = "draft" | "ready";

export type JobSummary = {
  id: string;
  title: string;
  status: JobStatus;
  created_by: string; // email of the person who saved it
  created_at: string; // date and time, e.g. "2026-11-29T15:20:24.428286Z"
};

// One saved job, as returned by GET /recruiter/jobs/{id} (`JobOut` in the API).
export type Job = JobSummary & {
  brief: string;
  description: JobDescription;
  updated_at: string; // sent back when saving an edit (see PATCH /recruiter/jobs/{id})
};

/** "2026-11-29T15:20:24Z" → "29 Nov 2026" */
export function formatDate(dateTime: string) {
  return new Date(dateTime).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** "full-time" → "Full-time" */
export function capitalize(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** { minimum: 70000, maximum: 85000, currency: "EUR", period: "year" } → "€70,000–€85,000 per year" */
export function formatSalary(salary: Salary) {
  let minimum: string;
  let maximum: string;
  try {
    // Intl.NumberFormat writes money the way people expect, with the right symbol.
    const money = new Intl.NumberFormat("en", {
      style: "currency",
      currency: salary.currency,
      maximumFractionDigits: 0,
    });
    minimum = money.format(salary.minimum);
    maximum = money.format(salary.maximum);
  } catch {
    // An unknown currency code makes Intl.NumberFormat throw, so write it plainly.
    minimum = `${salary.minimum} ${salary.currency}`;
    maximum = `${salary.maximum} ${salary.currency}`;
  }
  return `${minimum}–${maximum} per ${salary.period}`;
}

// The sections with bullet points, in the order they appear.
export const listSections = [
  { key: "responsibilities", heading: "Responsibilities" },
  { key: "requirements", heading: "Requirements" },
  { key: "nice_to_have", heading: "Nice to have" },
  { key: "benefits", heading: "What we offer" },
] as const;

/**
 * The job description as plain text, ready to paste into a job portal.
 * Salary is optional, because many companies don't publish it.
 */
export function toPlainText(job: JobDescription, { includeSalary = true } = {}) {
  const details = [
    job.location,
    capitalize(job.work_mode),
    capitalize(job.employment_type),
  ].join(" · ");

  const parts = [job.title, details];
  if (includeSalary) {
    parts.push(`Salary: ${formatSalary(job.salary)}`);
  }
  parts.push(`About the role\n${job.summary}`);

  for (const section of listSections) {
    const items = job[section.key];
    if (items.length > 0) {
      parts.push(`${section.heading}\n${items.map((item) => `• ${item}`).join("\n")}`);
    }
  }

  // A blank line between the parts.
  return parts.join("\n\n");
}

/** Makes text safe to put inside HTML: "<b>" is shown as text, not made bold. */
function escapeHtml(text: string) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

/**
 * The job description as HTML, with real headings and bullet points.
 * Pasted into a job portal's editor (such as LinkedIn's), the formatting survives.
 */
export function toHtml(job: JobDescription, { includeSalary = true } = {}) {
  const details = [
    job.location,
    capitalize(job.work_mode),
    capitalize(job.employment_type),
  ].join(" · ");

  const parts = [`<h2>${escapeHtml(job.title)}</h2>`, `<p>${escapeHtml(details)}</p>`];
  if (includeSalary) {
    parts.push(`<p><strong>Salary:</strong> ${escapeHtml(formatSalary(job.salary))}</p>`);
  }
  parts.push(`<h3>About the role</h3>`, `<p>${escapeHtml(job.summary)}</p>`);

  for (const section of listSections) {
    const items = job[section.key];
    if (items.length > 0) {
      const listItems = items.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
      parts.push(`<h3>${section.heading}</h3>`, `<ul>${listItems}</ul>`);
    }
  }

  return parts.join("\n");
}
