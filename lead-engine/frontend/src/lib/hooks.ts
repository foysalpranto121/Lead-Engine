import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { api, ApiError } from "./api";
import { useAuth } from "./auth";
import type { AppMeta, Me } from "./types";

export function useMe() {
  const token = useAuth((s) => s.token);
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<Me>("/me"),
    enabled: !!token,
    staleTime: 60_000,
  });
}

export function useMeta() {
  return useQuery({ queryKey: ["meta"], queryFn: () => api.get<AppMeta>("/meta", false), staleTime: 300_000 });
}

export function usePerm() {
  const { data } = useMe();
  const perms = new Set(data?.permissions ?? []);
  return (perm: string) => perms.has(perm);
}

/** Turns an API error code into a sentence in the current language. */
export function useErrorText() {
  const { t } = useTranslation();
  return (e: unknown) => {
    if (e instanceof ApiError) {
      const minutes = typeof e.data.retry_after === "number" ? Math.ceil(e.data.retry_after / 60) : undefined;
      return t(`errors.${e.code}`, { defaultValue: t("errors.unknown"), minutes });
    }
    return t("errors.unknown");
  };
}

export function useToastError() {
  const text = useErrorText();
  return (e: unknown) => toast.error(text(e));
}

export function useRefreshMe() {
  const qc = useQueryClient();
  return (me?: Me) => (me ? qc.setQueryData(["me"], me) : qc.invalidateQueries({ queryKey: ["me"] }));
}
