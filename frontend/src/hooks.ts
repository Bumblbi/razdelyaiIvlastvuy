import { useEffect, useState } from "react";
import { api } from "./api";
export function useResource<T>(path: string) {
  const [state, set] = useState<{ path: string; data?: T; error?: string }>({
    path,
  });
  useEffect(() => {
    let current = true;
    api<T>(path).then(
      (data) => {
        if (current) set({ path, data });
      },
      (e) => {
        if (current) set({ path, error: e.message });
      },
    );
    return () => {
      current = false;
    };
  }, [path]);
  return state.path === path ? state : { path };
}
export function useAction() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return { run, error, busy };
}
