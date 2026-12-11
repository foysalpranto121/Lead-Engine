import { create } from "zustand";

/** The access token lives only in memory; the refresh token is an httpOnly cookie the browser keeps. */
interface AuthState {
  token: string | null;
  ready: boolean;
  setToken: (token: string) => void;
  clear: () => void;
  setReady: () => void;
}

export const useAuth = create<AuthState>((set) => ({
  token: null,
  ready: false,
  setToken: (token) => set({ token }),
  clear: () => set({ token: null }),
  setReady: () => set({ ready: true }),
}));
