import { create } from "zustand";

import type { UserRead } from "@/types/api";

interface AuthState {
  /** In-memory JWT access token (intentionally never persisted to localStorage/sessionStorage). */
  accessToken: string | null;
  user: UserRead | null;
  expiresAt: string | null;
  setSession: (token: string, user: UserRead, expiresAt: string) => void;
  setUser: (user: UserRead) => void;
  clearSession: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  accessToken: null,
  user: null,
  expiresAt: null,
  setSession: (accessToken, user, expiresAt) => set({ accessToken, user, expiresAt }),
  setUser: (user) => set({ user }),
  clearSession: () => set({ accessToken: null, user: null, expiresAt: null }),
}));
