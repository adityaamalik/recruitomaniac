import type { JobDescription } from "./job-description";

export const questionLabels = {
  expected_salary: "Expected salary (amount, currency and pay period)",
  willing_to_relocate: "Willing to relocate?",
  notice_period: "Notice period",
  portfolio: "Portfolio URL (optional)",
} as const;

export type Question = keyof typeof questionLabels;

export type Opening = {
  id: string;
  title: string;
  company: string;
  location: string;
  is_open: boolean;
};

export type OpeningDetails = Opening & {
  questions: Question[];
  description: JobDescription;
};

export type ApplicationDetails = {
  name: string;
  email: string;
  phone: string;
  city: string;
  country: string;
  answers: Partial<Record<Question, string>>;
};

export type ReceivedApplication = ApplicationDetails & {
  candidate_id: string;
  original_filename: string;
};
