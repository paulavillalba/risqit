import { useQuery } from "@tanstack/react-query";
import { api, call } from "../api/client";

const PENDING = new Set(["pendiente", "en_proceso"]);

/** One classification request, polled every 1.5 s while the QSVC is still pending. */
export function useClassification(requestId: number | null) {
  return useQuery({
    queryKey: ["classification", requestId],
    enabled: requestId !== null,
    queryFn: () =>
      call(api.GET("/api/classifications/{request_id}", { params: { path: { request_id: requestId! } } })),
    refetchInterval: (q) => (q.state.data?.results.some((r) => PENDING.has(r.state)) ? 1500 : false),
  });
}
