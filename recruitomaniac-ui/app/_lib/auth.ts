// The login token from our API is kept in the browser's localStorage, so the
// user stays logged in on this browser, even after closing it.
// The token lasts 30 days. After that, the API refuses it and the user logs in again.
// Only call these functions in Client Components ("use client"): localStorage is
// browser-only.

// The demo login code. It must match DEMO_LOGIN_CODE in the API (0000 by default).
export const DEMO_CODE = "0000";

const TOKEN_KEY = "recruitomaniac-login";

export function saveToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function logOut() {
  localStorage.removeItem(TOKEN_KEY);
}
