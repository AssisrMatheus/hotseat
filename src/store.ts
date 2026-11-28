// The last overview from the backend, shared by the panel and the launch interceptor.
// The interceptor must decide synchronously whether to cancel a launch, so it can't wait for an RPC.
import { useEffect, useState } from 'react';
import { api } from './api.ts';
import { type ApiError, isOk, type Overview } from './schemas.ts';

let current: Overview | null = null;
const listeners = new Set<(overview: Overview | null) => void>();

export const getCachedOverview = (): Overview | null => current;

export const refreshOverview = async (): Promise<ApiError | Overview> => {
  const reply = await api.getOverview();
  if (isOk(reply)) {
    current = reply;
    listeners.forEach((listener) => {
      listener(current);
    });
  }
  return reply;
};

export const useOverview = (): Overview | null => {
  const [overview, setOverview] = useState(current);
  useEffect(() => {
    listeners.add(setOverview);
    void refreshOverview();
    return () => {
      listeners.delete(setOverview);
    };
  }, []);
  return overview;
};
