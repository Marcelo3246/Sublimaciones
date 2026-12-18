import { http } from "../../../services/http";

const USA_MOCK = import.meta.env.VITE_AUTH_MOCK === "true";

const DASHBOARD_VACIO = {
  ventas_hoy: { pedidos: 0, totales: [] },
  pedidos_en_produccion: { cantidad: 0, atrasados: 0, pedidos: [] },
  stock_critico: { cantidad: 0, sin_existencia: 0, items: [] },
};

export async function obtenerDashboard(localId) {
  if (USA_MOCK) {
    await new Promise((resolver) => setTimeout(resolver, 400));
    return DASHBOARD_VACIO;
  }

  const params = {};
  const limpio = typeof localId === "string" ? localId.trim() : localId;
  if (limpio && String(limpio).toLowerCase() !== "todos") {
    params.local = limpio;
  }

  const { data } = await http.get("/reports/dashboard/", { params });
  return data;
}

export async function obtenerMetricas({ anio, mes, localId } = {}) {
  if (USA_MOCK) {
    return {
      anio: anio ?? new Date().getFullYear(),
      mes: mes ?? new Date().getMonth() + 1,
      usuarios_nuevos: 0,
      producto_mas_producido: null,
      produccion_por_producto: [],
      compras_por_moneda: [],
    };
  }

  const params = {};
  if (anio) params.anio = anio;
  if (mes) params.mes = mes;
  if (localId && String(localId).toLowerCase() !== "todos") {
    params.local = localId;
  }

  const { data } = await http.get("/reports/metrics/", { params });
  return data;
}