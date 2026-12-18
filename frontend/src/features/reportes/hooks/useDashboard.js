import { useQuery } from "@tanstack/react-query";
import { obtenerDashboard } from "../api/reportesApi";

export function useDashboard(localId = "todos") {
  return useQuery({
    queryKey: ["reports", "dashboard", localId],
    queryFn: ({ queryKey }) => obtenerDashboard(queryKey[2]),
    staleTime: 30_000,
  });
}