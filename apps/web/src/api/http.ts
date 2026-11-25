export function detailText(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "msg" in item && typeof (item as { msg: unknown }).msg === "string") {
          return (item as { msg: string }).msg;
        }
        return "";
      })
      .filter(Boolean);
    if (parts.length) return parts.join("；");
  }
  if (detail && typeof detail === "object" && "message" in detail && typeof (detail as { message: unknown }).message === "string") {
    return (detail as { message: string }).message;
  }
  return fallback;
}

export async function readHttpError(response: Response, fallback: string): Promise<string> {
  const raw = await response.text();
  if (!raw.trim()) return `${fallback}（HTTP ${response.status}）`;
  try {
    const body = JSON.parse(raw) as { detail?: unknown; message?: unknown };
    return detailText(body.detail ?? body.message, `${fallback}（HTTP ${response.status}）`);
  } catch {
    return raw.slice(0, 400);
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit, fallback = "请求没有完成。"): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { Accept: "application/json", "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new Error("无法连接服务，请稍后重试。");
  }
  if (!response.ok) throw new Error(await readHttpError(response, fallback));
  if (response.status === 204) return undefined as T;
  const raw = await response.text();
  if (!raw.trim()) return undefined as T;
  try {
    return JSON.parse(raw) as T;
  } catch {
    throw new Error(raw.slice(0, 400) || fallback);
  }
}
