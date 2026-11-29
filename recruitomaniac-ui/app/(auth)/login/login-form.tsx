"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type SubmitEvent } from "react";
import { FormMessage, fieldClass, primaryButton } from "../../_components/ui";
import { apiFetch } from "../../_lib/api";
import { DEMO_CODE, getToken, saveToken } from "../../_lib/auth";

/**
 * Logging in takes two steps:
 *   1. "email": the user types their work email.
 *   2. "code": they type the code. No email is sent yet, so it's always DEMO_CODE.
 * The first login also creates the account, and the company if it's new.
 */
export function LoginForm() {
  const router = useRouter();

  const [step, setStep] = useState<"email" | "code">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  // True while we wait for the API, so the button can't be clicked twice.
  const [isLoading, setIsLoading] = useState(false);
  // Message shown under the form when something is wrong ("" means no error).
  const [error, setError] = useState("");

  // Already logged in on this browser? Go straight to the dashboard.
  useEffect(() => {
    if (getToken()) {
      router.replace("/dashboard");
    }
  }, [router]);

  /** Sends `body` to the API. Returns the answer, or null after showing an error. */
  async function post(path: string, body: object) {
    setIsLoading(true);
    setError("");

    try {
      const response = await apiFetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });

      if (response.ok) {
        return response;
      }
      if (response.status === 422) {
        setError("Please check your email address.");
        return null;
      }
      // Our API explains problems in "detail", e.g. "Please use your work email."
      const data = await response.json().catch(() => null);
      setError(data?.detail ?? `Something went wrong (error ${response.status}).`);
      return null;
    } catch {
      // fetch fails like this when the API can't be reached at all.
      setError("Could not reach the API. Is it running?");
      return null;
    } finally {
      setIsLoading(false);
    }
  }

  async function handleEmailSubmit(event: SubmitEvent<HTMLFormElement>) {
    // Stop the browser from reloading the page.
    event.preventDefault();

    if (await post("/auth/send-code", { email })) {
      setStep("code");
    }
  }

  async function handleCodeSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();

    const response = await post("/auth/login", { email, code });
    if (response) {
      const { token } = await response.json();
      saveToken(token);
      router.push("/dashboard");
    }
  }

  function changeEmail() {
    setStep("email");
    setCode("");
    setError("");
  }

  if (step === "email") {
    return (
      <form onSubmit={handleEmailSubmit} className="space-y-5">
        <label className="block text-sm font-medium text-(--ink)">
          Work email
          <input
            type="email"
            required
            autoComplete="email"
            placeholder="jane@yourcompany.com"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className={fieldClass}
          />
        </label>

        <div className="rounded-xl bg-(--surface) px-4 py-3 text-sm text-(--body)">
          <p className="font-semibold text-(--ink)">Your company comes from your email</p>
          <p className="mt-1">
            We take your company&apos;s name and domain from the part after the
            @. For example, <strong>jane@acme.de</strong> joins{" "}
            <strong>Acme</strong> (acme.de). Colleagues with the same domain join
            the same company. Personal addresses, such as Gmail, can&apos;t be
            used.
          </p>
        </div>

        {error && <FormMessage type="error">{error}</FormMessage>}

        <button
          type="submit"
          disabled={isLoading}
          className={`${primaryButton} w-full py-3`}
        >
          {isLoading ? "Checking..." : "Continue"}
        </button>
      </form>
    );
  }

  return (
    <form onSubmit={handleCodeSubmit} className="space-y-5">
      <p className="text-sm text-(--body)">
        Logging in as <strong className="text-(--ink)">{email}</strong>.{" "}
        <button
          type="button"
          onClick={changeEmail}
          className="cursor-pointer font-semibold text-(--accent) hover:underline"
        >
          Use another email
        </button>
      </p>

      <label className="block text-sm font-medium text-(--ink)">
        Login code
        <input
          required
          // inputMode shows a number keyboard on phones.
          // one-time-code lets phones fill in a code from an email or SMS.
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={10}
          placeholder={DEMO_CODE}
          value={code}
          onChange={(event) => setCode(event.target.value)}
          className={`${fieldClass} tracking-[0.3em]`}
        />
      </label>

      <p className="text-sm text-(--body)">
        For this demo, no email is sent. Enter <strong>{DEMO_CODE}</strong>.
      </p>

      {error && <FormMessage type="error">{error}</FormMessage>}

      <button
        type="submit"
        disabled={isLoading}
        className={`${primaryButton} w-full py-3`}
      >
        {isLoading ? "Logging in..." : "Log in"}
      </button>
    </form>
  );
}
