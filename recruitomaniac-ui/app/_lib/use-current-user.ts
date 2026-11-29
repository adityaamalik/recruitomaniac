import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { apiFetch } from "./api";

// The user, as returned by our API's GET /auth/me.
export type User = {
  id: string;
  email: string;
  company: {
    name: string; // e.g. "Acme"
    domain: string; // e.g. "acme.de"
  };
};

/**
 * Loads the logged-in user from the API, and sends visitors who aren't
 * logged in to /login. `user` is null while it's still loading.
 *
 * This only decides what the browser shows. The real protection is the API,
 * which checks the login on every request.
 */
export function useCurrentUser() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState("");

  // useEffect runs after the page appears in the browser.
  // [router] lists what the effect uses. router stays the same, so this runs once.
  useEffect(() => {
    async function loadUser() {
      try {
        const response = await apiFetch("/auth/me");

        // 401 means there is no valid login, so send the user to log in.
        if (response.status === 401) {
          router.replace("/login");
          return;
        }

        if (!response.ok) {
          setError(`The API returned an error (${response.status}).`);
          return;
        }

        setUser(await response.json());
      } catch {
        // fetch fails like this when the API can't be reached at all.
        setError("Could not reach the API. Is it running?");
      }
    }

    loadUser();
  }, [router]);

  return { user, error };
}
