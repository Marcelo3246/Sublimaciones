"""Servicios de reportes: dashboard (RF-56) y métricas generales.

El módulo no tiene tablas propias: todo se calcula a partir de los datos de
ventas, inventario, compras, producción y núcleo.
"""

from datetime import datetime, timezone

from django.db.models import Count, Q, Sum
from django.db.models.functions import Lower, Trim
from django.utils import timezone as django_timezone

from backend.apps.catalog.models import VarianteProducto, Producto
from backend.apps.core.models import Usuario
from backend.apps.inventory.models import NivelMinimo, Stock
from backend.apps.inventory.permissions import locales_operables
from backend.apps.production.models import OrdenProduccion
from backend.apps.purchasing.models import FacturaCompra
from backend.apps.sales.choices import EstadoPedido
from backend.apps.sales.models import PedidoVenta


class DashboardService:
    """Calcula el dashboard limitado a los locales que opera el usuario."""

    def __init__(self, usuario, local_id=None):
        """Recibe el usuario autenticado y un local opcional para filtrar."""
        self.locales = locales_operables(usuario)
        if local_id and local_id != "todos":
            try:
                local_id = int(local_id)
            except (TypeError, ValueError):
                local_id = None
            if local_id is not None:
                self.locales = self.locales.filter(id=local_id) 
    def _pedidos(self):
        """Retorna los pedidos activos de los locales del usuario."""
        return PedidoVenta.objects.filter(
            activo=True, local__in=self.locales
        )

    def ventas_hoy(self):
        """Retorna cantidad y totales por moneda confirmados hoy."""
        pedidos = self._pedidos().filter(
            confirmado_en__date=django_timezone.localdate()
        ).exclude(estado=EstadoPedido.ANULADO)
        totales = (
            pedidos.values("moneda")
            .annotate(suma=Sum("total"), cantidad=Count("id"))
            .order_by("moneda")
        )
        return {
            "pedidos": sum(fila["cantidad"] for fila in totales),
            "totales": [
                {"moneda": f["moneda"], "total": f"{f['suma']:.2f}"}
                for f in totales
            ],
        }

    def pedidos_en_produccion(self):
        """Retorna los pedidos en producción ordenados por compromiso."""
        pedidos = list(
            self._pedidos()
            .filter(estado=EstadoPedido.EN_PRODUCCION)
            .select_related("cliente")
            .order_by("fecha_compromiso", "id")
        )
        hoy = django_timezone.localdate()
        return {
            "cantidad": len(pedidos),
            "atrasados": sum(
                1
                for p in pedidos
                if p.fecha_compromiso and p.fecha_compromiso < hoy
            ),
            "pedidos": [
                {
                    "id": p.id,
                    "codigo": p.codigo,
                    "cliente": p.cliente.nombre,
                    "fecha_compromiso": p.fecha_compromiso,
                    "total": f"{p.total:.2f}",
                    "moneda": p.moneda,
                }
                for p in pedidos
            ],
        }

    def _disponible(self, nivel):
        """Retorna el saldo disponible del ítem vigilado por un nivel."""
        filtro = (
            Q(material=nivel.material)
            if nivel.material_id
            else Q(variante__producto=nivel.producto, variante__activo=True)
        )
        saldo = Stock.objects.filter(
            filtro, local=nivel.local, activo=True
        ).aggregate(total=Sum("cantidad_disponible"))["total"]
        return saldo or 0

    def stock_critico(self):
        """Retorna los ítems con saldo menor o igual a su nivel mínimo."""
        niveles = (
            NivelMinimo.objects.filter(activo=True, local__in=self.locales)
            .filter(Q(material__activo=True) | Q(producto__activo=True))
            .select_related("local", "material", "producto")
            .order_by("local__codigo", "id")
        )
        items = []
        for nivel in niveles:
            disponible = self._disponible(nivel)
            if disponible > nivel.cantidad_minima_alerta:
                continue
            item = nivel.material if nivel.material_id else nivel.producto
            items.append(
                {
                    "id": nivel.id,
                    "tipo": "MATERIAL" if nivel.material_id else "PRODUCTO",
                    "nombre": item.nombre,
                    "local": nivel.local.nombre,
                    "cantidad_disponible": str(disponible),
                    "cantidad_minima_alerta": str(
                        nivel.cantidad_minima_alerta
                    ),
                }
            )

        # Calcular faltante para ordenar urgencia de compra
        for item in items:
            item["faltante"] = str(
                float(item["cantidad_minima_alerta"])
                - float(item["cantidad_disponible"])
            )

        top_3_comprar = sorted(
            items,
            key=lambda i: float(i["faltante"]),
            reverse=True,
        )[:3]

        return {
            "cantidad": len(items),
            "sin_existencia": sum(
                1 for i in items if float(i["cantidad_disponible"]) == 0
            ),
            "items": items,
            "top_3_comprar": top_3_comprar,
        }

    def resumen(self):
        """Retorna la respuesta completa que consume el frontend."""
        return {
            "ventas_hoy": self.ventas_hoy(),
            "pedidos_en_produccion": self.pedidos_en_produccion(),
            "stock_critico": self.stock_critico(),
        }


class CalculadorDeMetricas:
    """Métricas generales del negocio mediante el ORM de Django."""

    def __init__(self, local_id=None):
        self.local_id = local_id if (local_id and str(local_id).lower() != "todos") else None

    def _rango_mes(self, anio, mes):
        inicio = datetime(anio, mes, 1, tzinfo=timezone.utc)
        siguiente = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
        return inicio, datetime(*siguiente, 1, tzinfo=timezone.utc)

    def _limpiar_serie(self, filas, etiqueta_vacia="Sin especificar"):
        acumulado = {}
        for etiqueta_raw, valor_raw in filas:
            etiqueta = str(etiqueta_raw or "").strip() or etiqueta_vacia
            valor = 0.0 if valor_raw is None else float(valor_raw)
            acumulado[etiqueta] = acumulado.get(etiqueta, 0.0) + valor
        return sorted(
            [
                {"etiqueta": k, "valor": round(v, 2)}
                for k, v in acumulado.items()
            ],
            key=lambda item: item["valor"],
            reverse=True,
        )

    def usuarios_nuevos_mes(self, anio, mes):
        inicio, fin = self._rango_mes(anio, mes)
        qs = (
            Usuario.objects.filter(
                activo=True,
                creado_en__gte=inicio,
                creado_en__lt=fin,
            )
            .exclude(correo__isnull=True)
            .exclude(correo__regex=r"^\s*$")
        )
        if self.local_id:
            qs = qs.filter(local_id=self.local_id)

        return (
            qs.annotate(correo_norm=Lower(Trim("correo")))
            .values("correo_norm")
            .distinct()
            .count()
        )

    def cantidad_por_producto_grafica(self):
        qs = (
            OrdenProduccion.objects.filter(activo=True)
            .exclude(estado="ANULADA")
        )
        if self.local_id:
            qs = qs.filter(local_origen_id=self.local_id)

        filas = (
            qs.values("variante__producto__nombre")
            .annotate(total=Sum("cantidad"))
            .order_by("-total")
        )
        return [
            {
                "etiqueta": f["variante__producto__nombre"] or "Producto sin nombre",
                "valor": round(float(f["total"] or 0), 2),
            }
            for f in filas
        ]

    def facturas_por_moneda_grafica(self, anio, mes):
        inicio, fin = self._rango_mes(anio, mes)
        qs = FacturaCompra.objects.filter(
            activo=True,
            fecha_emision__gte=inicio.date(),
            fecha_emision__lt=fin.date(),
        )
        if self.local_id:
            # FacturaCompra no tiene local directo; filtra por la orden o recepción:
            # Ajusta según cuál use tu modelo (orden_compra__local o recepcion_compra__local)
            qs = qs.filter(
                Q(orden_compra__local_id=self.local_id)
                | Q(recepcion_compra__local_id=self.local_id)
            )

        filas = (
            qs.values("moneda")
            .annotate(total=Sum("total"))
            .order_by("moneda")
        )
        return [
            {
                "etiqueta": f["moneda"] or "Sin moneda",
                "valor": round(float(f["total"] or 0), 2),
            }
            for f in filas
        ]

    def resumen(self, anio, mes):
        productos = self.cantidad_por_producto_grafica()
        return {
            "anio": anio,
            "mes": mes,
            "usuarios_nuevos": self.usuarios_nuevos_mes(anio, mes),
            "producto_mas_producido": productos[0] if productos else None,
            "produccion_por_producto": productos,
            "compras_por_moneda": self.facturas_por_moneda_grafica(anio, mes),
        }