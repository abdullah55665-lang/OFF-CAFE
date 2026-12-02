// Thin fetch wrapper: adds the device token and session token, returns JSON,
// and turns server errors into ApiError with Arabic + English text.

const DEVICE_KEY = "salma.device";
const SESSION_KEY = "salma.session";

export type Bilingual = { code?: string; ar?: string; en?: string; [k: string]: any };

export class ApiError extends Error {
  status: number;
  detail: Bilingual;
  constructor(status: number, detail: Bilingual) {
    super(detail?.en || detail?.ar || `HTTP ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

function safeGet(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function safeSet(key: string, value: string | null) {
  try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch { /* private mode */ }
}

export const tokens = {
  get device() { return safeGet(DEVICE_KEY); },
  set device(v: string | null) { safeSet(DEVICE_KEY, v); },
  get session() { return safeGet(SESSION_KEY); },
  set session(v: string | null) { safeSet(SESSION_KEY, v); },
};

type Listener = (status: number, detail: Bilingual) => void;
const authListeners = new Set<Listener>();
export function onAuthError(fn: Listener) { authListeners.add(fn); return () => { authListeners.delete(fn); }; }

export async function api<T = any>(path: string, opts: { method?: string; body?: any; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (tokens.device) headers["X-Device-Token"] = tokens.device;
  if (tokens.session) headers["Authorization"] = `Bearer ${tokens.session}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(path, { method: opts.method || (body ? "POST" : "GET"), headers, body });
  } catch {
    throw new ApiError(0, { code: "offline", ar: "لا يوجد اتصال بالخادم. تأكد من الإنترنت.", en: "No connection to the server. Check the internet." });
  }
  const type = res.headers.get("content-type") || "";
  const data = type.includes("application/json") ? await res.json() : await res.blob();
  if (!res.ok) {
    const detail: Bilingual = (data && (data as any).detail) || { en: `HTTP ${res.status}` };
    const d = typeof detail === "string" ? { en: detail, ar: detail } : detail;
    if (res.status === 401) authListeners.forEach((fn) => fn(401, d));
    throw new ApiError(res.status, d);
  }
  return data as T;
}

export const get = <T = any>(p: string) => api<T>(p);
export const post = <T = any>(p: string, body: any = {}) => api<T>(p, { method: "POST", body });
export const patch = <T = any>(p: string, body: any = {}) => api<T>(p, { method: "PATCH", body });
export const put = <T = any>(p: string, body: any = {}) => api<T>(p, { method: "PUT", body });

export async function uploadFile(file: File, storeId?: number): Promise<{ id: string }> {
  const form = new FormData();
  form.append("file", file);
  return api(`/api/files${storeId ? `?store_id=${storeId}` : ""}`, { method: "POST", form });
}

export async function openFile(path: string) {
  const blob = await api<Blob>(path);
  const url = URL.createObjectURL(blob);
  window.open(url, "_blank");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function newKey() {
  const a = new Uint8Array(16);
  crypto.getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}
