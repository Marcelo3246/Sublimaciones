import { useQuery } from "@tanstack/react-query";
import { obtenerMetricas } from "../api/reportesApi";
import { useLocalActivo } from "../../../hooks/useLocalActivo";

export function useMetricas({ anio, mes } = {}) {
  const localId = useLocalActivo((state) => state.localId);

  return useQuery({
    queryKey: ["reports", "metrics", anio, mes, localId ?? "todos"],
    queryFn: ({ queryKey }) =>
      obtenerMetricas({ anio: queryKey[2], mes: queryKey[3], localId: queryKey[4] }),
    staleTime: 30_000,
  });
}