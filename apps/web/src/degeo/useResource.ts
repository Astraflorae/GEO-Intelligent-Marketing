import { useEffect, useState } from "react";
import { plain } from "./copy";

export function errorText(error: unknown) {
  return error instanceof Error ? plain(error.message) : "请求失败，请稍后重试。";
}

// Each owner is keyed by merchant and, when relevant, report or run.
// A retry keeps the last successful result visible and invalidates older requests.
export function useResource<T>(load: () => Promise<T>) {
  const [version, setVersion] = useState(0);
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let current = true;
    load().then(value => {
      if (current) setData(value);
    }).catch(err => {
      if (current) setError(errorText(err));
    }).finally(() => {
      if (current) setLoading(false);
    });
    return () => { current = false; };
  }, [load, version]);
  function retry() {
    setError("");
    setLoading(true);
    setVersion(v => v + 1);
  }
  return { data, setData, error, loading, retry };
}
