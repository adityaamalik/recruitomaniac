import type { Metadata } from "next";
import { DEMO_CODE } from "../../_lib/auth";
import { LoginForm } from "./login-form";

export const metadata: Metadata = {
  title: "Log in | Recruitomaniac",
};

export default function LoginPage() {
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight text-(--ink)">
        Log in or sign up
      </h1>
      <p className="mt-2 text-(--body)">
        Use your work email. No password needed: new accounts are created on the
        first login.
      </p>

      <p className="mt-6 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
        <strong>Demo:</strong> we don&apos;t send login emails yet. Type your
        work email, then enter the code <strong>{DEMO_CODE}</strong> to see the
        dashboard.
      </p>

      <div className="mt-8">
        <LoginForm />
      </div>
    </>
  );
}
