import { useEffect, useState } from "react";
import { authAPI, getAuthToken, getStoredUser, setStoredUser } from "@/lib/api";

/**
 * Whether the logged-in user is an admin: `null` while unknown, then true or
 * false. Starts from the role saved at login, then confirms it with the
 * server, so a promotion or demotion shows without logging out and back in.
 *
 * This only decides what the page offers. The backend enforces admin-only
 * actions itself and refuses them for everyone else.
 */
export function useIsAdmin(): boolean | null {
  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);

  useEffect(() => {
    const stored = getStoredUser();
    if (stored?.role) setIsAdmin(stored.role === "admin");
    if (!getAuthToken()) return;

    let cancelled = false;
    authAPI
      .me()
      .then((me) => {
        if (cancelled) return;
        setIsAdmin(me.role === "admin");
        if (stored && stored.role !== me.role) setStoredUser({ ...stored, role: me.role });
      })
      .catch(() => {
        // Keep the saved role; a 401 is already handled by the API client.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return isAdmin;
}

export const ADMIN_ONLY_NOTE = "Admins only: ask an administrator for access.";
