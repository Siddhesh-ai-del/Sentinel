import { useCallback, useEffect, useRef, useState } from "react";

// Minimal async-data hook: {data, error, loading, reload}.
// fn is re-created by callers via useCallback or captured refs; `deps`
// triggers a refetch when they change.
export function useAsync(fn, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const runId = useRef(0);

  const load = useCallback(async () => {
    const id = ++runId.current;
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await fnRef.current();
      if (runId.current === id) setState({ data, error: null, loading: false });
    } catch (err) {
      if (runId.current === id)
        setState({ data: null, error: err, loading: false });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    load();
  }, [load]);

  return { ...state, reload: load };
}
