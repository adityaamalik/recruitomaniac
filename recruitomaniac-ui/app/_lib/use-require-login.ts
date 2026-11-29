import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { getSupabase } from "./supabase";

/**
 * Sends visitors who aren't logged in to /login.
 * Returns true while it's still checking, so the page can show "Loading...".
 *
 * This only decides what the browser shows. The real protection is the API,
 * which checks the login on every request.
 */
export function useRequireLogin() {
  const router = useRouter();
  const [isChecking, setIsChecking] = useState(true);

  useEffect(() => {
    getSupabase()
      .auth.getSession()
      .then(({ data }) => {
        if (data.session) {
          setIsChecking(false);
        } else {
          router.replace("/login");
        }
      });
  }, [router]);

  return isChecking;
}
