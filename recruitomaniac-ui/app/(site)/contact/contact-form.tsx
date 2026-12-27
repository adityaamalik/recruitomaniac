"use client";

import { useState, type SubmitEvent } from "react";
import { fieldClass, panelClass, primaryButton } from "../../_components/ui";

export function ContactForm() {
  const [submitted, setSubmitted] = useState(false);

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitted(true);
  }

  return (
    <form
      onSubmit={handleSubmit}
      className={`${panelClass} grid gap-5 sm:grid-cols-2`}
    >
      <label className="text-sm font-medium text-(--ink)">
        Name
        <input name="name" required autoComplete="name" className={fieldClass} />
      </label>

      <label className="text-sm font-medium text-(--ink)">
        Work email
        <input
          name="email"
          type="email"
          required
          autoComplete="email"
          className={fieldClass}
        />
      </label>

      <label className="text-sm font-medium text-(--ink)">
        Company
        <input name="company" autoComplete="organization" className={fieldClass} />
      </label>

      <label className="text-sm font-medium text-(--ink)">
        Topic
        <select name="topic" className={fieldClass} defaultValue="demo">
          <option value="demo">Book a demo</option>
          <option value="pricing">Pricing</option>
          <option value="support">Support</option>
          <option value="other">Something else</option>
        </select>
      </label>

      <label className="text-sm font-medium text-(--ink) sm:col-span-2">
        Message
        <textarea
          name="message"
          required
          rows={5}
          placeholder="Tell us about the roles you're hiring for"
          className={`${fieldClass} resize-y`}
        />
      </label>

      {submitted && <p role="status" className="rounded-xl bg-(--accent-soft) px-4 py-3 text-sm text-(--accent) sm:col-span-2">
        This demo keeps your message in this form. Email delivery is planned.
      </p>}
      <button type="submit" className={`${primaryButton} px-6 py-3 sm:col-span-2`}>
        Send message
      </button>
    </form>
  );
}
