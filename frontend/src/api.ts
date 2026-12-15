export type Input = {
  mode: "theoretical" | "practical";
  rounds: number;
  groups: number;
  encoding: "HEX" | "Base64";
  ciphertext: string | null;
  unknown_bits?: number | null;
  key_template?: string | null;
  plaintext?: string | null;
};
export type User = { username: string };
export type Policy = { text: string; version: string };
export type Created = { id: string; status: string };
export type Row = Created &
  Pick<Input, "mode" | "groups" | "rounds"> & { created_at: string };
export type Progress = {
  percent: number | null;
  groups: {
    number: number;
    start: string;
    end_exclusive: string;
    percent: number | null;
    matched: boolean;
    status: string | null;
  }[];
};
export type Solution = {
  input: Input;
  status: string;
  progress: Progress;
  complexity: {
    total_keys: string;
    keys_per_group: string;
    full_complexity: string;
    group_complexity: string;
    ideal_speedup: number;
  };
  steps: {
    number: number;
    title: string;
    description: string;
    formula: string | null;
    result: string;
  }[];
  result: {
    executed: boolean;
    checked_keys: number | null;
    candidates: string[];
    execution_time_ms: number | null;
  };
};
const server =
  import.meta.env.VITE_API_URL ||
  "http://" + location.hostname + ":8000/api/v1";
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-CSRF-Protection"] = "1";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(server + path, {
    method,
    headers,
    credentials: "include",
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  }).catch(() => {
    throw Error(
      "Сервер недоступен. Проверьте подключение и повторите попытку.",
    );
  });
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/auth/"))
      window.dispatchEvent(new Event("expired"));
    throw Error(
      data?.message ||
        "Ошибка сервера (" + res.status + "). Повторите попытку.",
    );
  }
  if (data === null && res.status !== 204)
    throw Error("Некорректный ответ сервера.");
  return data;
}
export function validBlock(value: string, format: string) {
  if (format === "HEX") return /^[a-f\d]{32}$/i.test(value);
  try {
    return atob(value).length === 16 && btoa(atob(value)) === value;
  } catch {
    return false;
  }
}
