import { useAuth } from "./auth";

export class ApiError extends Error {
  status: number;
  code: string;
  data: Record<string, unknown>;

  constructor(status: number, code: string, data: Record<string, unknown> = {}) {
    super(code);
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

let refreshing: Promise<boolean> | null = null;

/** One refresh at a time, however many requests hit 401 together. */
export function refreshToken(): Promise<boolean> {
  if (!refreshing) {
    refreshing = fetch("/api/v1/auth/refresh", { method: "POST", credentials: "include" })
      .then(async (r) => {
        if (!r.ok) {
          useAuth.getState().clear();
          return false;
        }
        const data = (await r.json()) as { access_token: string };
        useAuth.getState().setToken(data.access_token);
        return true;
      })
      .catch(() => false)
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

interface Options {
  method?: string;
  body?: unknown;
  form?: FormData;
  auth?: boolean;
}

async function request<T>(path: string, opts: Options = {}, retried = false): Promise<T> {
  const { method = "GET", body, form, auth = true } = opts;
  const headers: Record<string, string> = {};
  const token = useAuth.getState().token;
  if (auth && token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, {
      method,
      headers,
      credentials: "include",
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    });
  } catch {
    throw new ApiError(0, "network");
  }

  if (res.status === 401 && auth && !retried && token) {
    if (await refreshToken()) return request<T>(path, opts, true);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (data as { detail?: unknown }).detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail) && "code" in detail) {
      const d = detail as Record<string, unknown>;
      throw new ApiError(res.status, String(d.code), d);
    }
    throw new ApiError(res.status, res.status === 422 ? "validation" : res.status >= 500 ? "server" : "unknown");
  }
  return data as T;
}

/** Saves a file the API sends (Excel/CSV exports) under the name the server gives it. */
async function download(path: string, fallbackName: string, retried = false): Promise<void> {
  const token = useAuth.getState().token;
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "network");
  }
  if (res.status === 401 && token && !retried && (await refreshToken())) return download(path, fallbackName, true);
  if (!res.ok) {
    const data = (await res.json().catch(() => ({}))) as { detail?: { code?: string } };
    throw new ApiError(res.status, data.detail?.code ?? (res.status >= 500 ? "server" : "unknown"));
  }
  const blob = await res.blob();
  const match = /filename="?([^";]+)"?/i.exec(res.headers.get("Content-Disposition") ?? "");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = match?.[1] ?? fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const api = {
  download,
  get: <T>(path: string, auth = true) => request<T>(path, { auth }),
  post: <T>(path: string, body?: unknown, auth = true) => request<T>(path, { method: "POST", body, auth }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  upload: <T>(path: string, file: File, fields?: Record<string, string>) => {
    const form = new FormData();
    form.append("file", file);
    for (const [k, v] of Object.entries(fields ?? {})) form.append(k, v);
    return request<T>(path, { method: "POST", form });
  },
};
