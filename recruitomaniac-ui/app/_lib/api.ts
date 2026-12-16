import { getToken, logOut } from "./auth";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

/**
 * Calls our API, adding the logged-in user's token so the API knows who is asking.
 *
 * Use it like `fetch`:  const response = await apiFetch("/auth/me");
 */
export async function apiFetch(path: string, options: RequestInit = {}) {
  const token = getToken();

  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_URL}${path}`, { ...options, headers });

  // 401 means the API refused the token, for example after 30 days.
  // Forget it, so the user is asked to log in again.
  if (response.status === 401 && token) {
    logOut();
  }

  return response;
}
