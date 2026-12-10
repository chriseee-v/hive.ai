import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

/** Fetch JSON from the Command Centre API and surface the backend's error text. */
export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const data = (await response.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!response.ok) throw new Error(data?.detail || data?.error || `Request failed (${response.status})`);
  return data as T;
}

type ApiQueryOptions = {
  enabled?: boolean;
  refetchInterval?: number | false;
  staleTime?: number;
  gcTime?: number;
};

/**
 * Shared read cache for deck views. The query key is the cache identity: views
 * that read the same resource share one request and one cached result, and a
 * remount paints the previous data while it revalidates.
 */
export function useApiQuery<T>(key: readonly unknown[], path: string, options: ApiQueryOptions = {}) {
  return useQuery<T>({
    queryKey: key,
    queryFn: () => apiJson<T>(path),
    placeholderData: keepPreviousData,
    ...options,
  });
}
