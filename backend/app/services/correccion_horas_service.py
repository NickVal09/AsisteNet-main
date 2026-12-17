"""Corrección auditada de horas en marcaciones.

Permite previsualizar, aplicar y revertir un desplazamiento en horas completas
(por ejemplo +4 h) sobre las marcaciones de un rango de fechas. Los minutos y
segundos se conservan intactos; solo cambia la hora (el ``timestamp`` completo
se desplaza ``timedelta(hours=N)``).

El ``hash_deduplicacion`` NO se modifica: sigue siendo la huella de la marca
cruda del reloj. Así, las sincronizaciones posteriores siguen reconociendo los
registros ya descargados y no los duplican.
"""

from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.timezone import (
    es_fecha_futura,
    limite_futuro,
    motivo_fecha_futura,
    normalizar_local,
)
from app.schemas.common import local_iso, utc_iso
from app.models.correccion_horas import CorreccionHoras, CorreccionHorasDetalle
from app.models.marcacion import Marcacion
from app.models.trabajador import Trabajador

MAX_HORAS_CORRECCION = 12


class CorreccionHorasService:
    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    @staticmethod
    def _normalizar_rango(
        fecha_desde: datetime,
        fecha_hasta: Optional[datetime],
    ) -> Tuple[datetime, Optional[datetime]]:
        desde = normalizar_local(fecha_desde)
        hasta = normalizar_local(fecha_hasta) if fecha_hasta else None
        if hasta is not None and desde > hasta:
            desde, hasta = hasta, desde
        return desde, hasta

    @staticmethod
    def _validar_horas(horas: int) -> int:
        try:
            valor = int(horas)
        except (TypeError, ValueError):
            raise ValueError("Las horas deben ser un número entero.")
        if valor < 1 or valor > MAX_HORAS_CORRECCION:
            raise ValueError(
                f"Las horas deben estar entre 1 y {MAX_HORAS_CORRECCION}."
            )
        return valor

    @staticmethod
    def _ids_ya_corregidos(db: Session) -> Set[int]:
        filas = (
            db.query(CorreccionHorasDetalle.marcacion_id)
            .join(
                CorreccionHoras,
                CorreccionHoras.id == CorreccionHorasDetalle.correccion_id,
            )
            .filter(CorreccionHoras.estado == "aplicada")
            .all()
        )
        return {int(mid) for (mid,) in filas if mid is not None}

    @staticmethod
    def _query_rango(
        db: Session,
        desde: datetime,
        hasta: Optional[datetime],
    ):
        query = db.query(Marcacion).filter(
            Marcacion.fecha_sospechosa == False,  # noqa: E712
            Marcacion.timestamp >= desde,
        )
        if hasta is not None:
            query = query.filter(Marcacion.timestamp <= hasta)
        return query.order_by(Marcacion.timestamp.asc(), Marcacion.id.asc())

    @staticmethod
    def _posibles_duplicados(
        db: Session,
        pendientes: List[Marcacion],
        delta: timedelta,
    ) -> int:
        """Cuenta filas que, tras el desplazamiento, quedarían idénticas a otra."""
        if not pendientes:
            return 0
        pendientes_ids = {int(m.id) for m in pendientes}
        user_ids = {m.user_id for m in pendientes}
        nuevos = [m.timestamp + delta for m in pendientes]
        min_ts, max_ts = min(nuevos), max(nuevos)

        existentes = (
            db.query(
                Marcacion.id,
                Marcacion.user_id,
                Marcacion.timestamp,
                Marcacion.status,
                Marcacion.punch,
            )
            .filter(
                Marcacion.user_id.in_(list(user_ids)),
                Marcacion.timestamp >= min_ts,
                Marcacion.timestamp <= max_ts,
            )
            .all()
        )
        claves_existentes = {
            (uid, ts, status, punch)
            for mid, uid, ts, status, punch in existentes
            if int(mid) not in pendientes_ids
        }
        return sum(
            1
            for m in pendientes
            if (m.user_id, m.timestamp + delta, m.status, m.punch) in claves_existentes
        )

    @staticmethod
    def _item_dict(m: Marcacion, delta: timedelta) -> Dict[str, Any]:
        return {
            "id": int(m.id),
            "uid": m.uid,
            "user_id": m.user_id,
            "nombre": m.nombre_trabajador,
            "punch": m.punch,
            "status": m.status,
            "timestamp_original": local_iso(m.timestamp),
            "timestamp_corregido": local_iso(m.timestamp + delta),
        }

    @staticmethod
    def _recalcular_trabajadores(db: Session, user_ids: Iterable[str]) -> None:
        for user_id in sorted({u for u in user_ids if u}):
            total = (
                db.query(func.count(Marcacion.id))
                .filter(Marcacion.user_id == user_id)
                .scalar()
                or 0
            )
            limite = limite_futuro()
            primer = (
                db.query(func.min(Marcacion.timestamp))
                .filter(
                    Marcacion.user_id == user_id,
                    Marcacion.fecha_sospechosa.is_(False),
                    Marcacion.timestamp <= limite,
                )
                .scalar()
            )
            ultimo = (
                db.query(func.max(Marcacion.timestamp))
                .filter(
                    Marcacion.user_id == user_id,
                    Marcacion.fecha_sospechosa.is_(False),
                    Marcacion.timestamp <= limite,
                )
                .scalar()
            )
            trabajador = (
                db.query(Trabajador).filter(Trabajador.user_id == user_id).first()
            )
            if trabajador:
                trabajador.total_marcaciones = int(total)
                trabajador.primer_registro = primer
                trabajador.ultimo_registro = ultimo

    # ------------------------------------------------------------------
    # Vista previa
    # ------------------------------------------------------------------
    @staticmethod
    def preview(
        db: Session,
        fecha_desde: datetime,
        fecha_hasta: Optional[datetime] = None,
        horas: int = 4,
        limite: int = 200,
    ) -> Dict[str, Any]:
        horas = CorreccionHorasService._validar_horas(horas)
        desde, hasta = CorreccionHorasService._normalizar_rango(fecha_desde, fecha_hasta)
        delta = timedelta(hours=horas)

        filas = CorreccionHorasService._query_rango(db, desde, hasta).all()
        ya = CorreccionHorasService._ids_ya_corregidos(db)
        pendientes = [m for m in filas if int(m.id) not in ya]
        ya_corregidas = len(filas) - len(pendientes)

        limite = max(1, min(int(limite), 1000))
        muestra = pendientes[:limite]
        duplicados = CorreccionHorasService._posibles_duplicados(db, pendientes, delta)

        return {
            "fecha_desde": local_iso(desde),
            "fecha_hasta": local_iso(hasta) if hasta else None,
            "horas": horas,
            "total_en_rango": len(filas),
            "total_a_corregir": len(pendientes),
            "ya_corregidas": ya_corregidas,
            "posibles_duplicados": duplicados,
            "truncado": len(pendientes) > len(muestra),
            "items": [CorreccionHorasService._item_dict(m, delta) for m in muestra],
        }

    # ------------------------------------------------------------------
    # Aplicar corrección
    # ------------------------------------------------------------------
    @staticmethod
    def aplicar(
        db: Session,
        fecha_desde: datetime,
        fecha_hasta: Optional[datetime] = None,
        horas: int = 4,
    ) -> Dict[str, Any]:
        horas = CorreccionHorasService._validar_horas(horas)
        desde, hasta = CorreccionHorasService._normalizar_rango(fecha_desde, fecha_hasta)
        delta = timedelta(hours=horas)

        filas = CorreccionHorasService._query_rango(db, desde, hasta).all()
        ya = CorreccionHorasService._ids_ya_corregidos(db)
        pendientes = [m for m in filas if int(m.id) not in ya]
        ya_corregidas = len(filas) - len(pendientes)

        if not pendientes:
            return {
                "aplicada": False,
                "cantidad": 0,
                "ya_corregidas": ya_corregidas,
                "horas": horas,
                "mensaje": "No hay marcaciones pendientes por corregir en ese rango.",
            }

        duplicados = CorreccionHorasService._posibles_duplicados(db, pendientes, delta)

        correccion = CorreccionHoras(
            fecha_desde=desde,
            fecha_hasta=hasta,
            horas=horas,
            cantidad=len(pendientes),
            estado="aplicada",
            mensaje=(
                f"Desplazamiento de +{horas} h sobre marcaciones no sospechosas "
                f"desde {desde.isoformat()}"
                + (f" hasta {hasta.isoformat()}" if hasta else "")
                + ". Minutos/segundos y hash de deduplicación conservados."
            ),
        )
        db.add(correccion)
        db.flush()

        ejemplos: List[Dict[str, Any]] = []
        for m in pendientes:
            original = m.timestamp
            corregido = original + delta
            db.add(
                CorreccionHorasDetalle(
                    correccion_id=correccion.id,
                    marcacion_id=int(m.id),
                    user_id=m.user_id,
                    timestamp_original=original,
                    timestamp_corregido=corregido,
                    hash_deduplicacion=m.hash_deduplicacion,
                )
            )
            if len(ejemplos) < 20:
                ejemplos.append(
                    {
                        "id": int(m.id),
                        "user_id": m.user_id,
                        "timestamp_original": local_iso(original),
                        "timestamp_corregido": local_iso(corregido),
                    }
                )
            m.timestamp = corregido
            # Si el desplazamiento deja la marca en el futuro, se excluye de
            # reportes/estadísticas como cualquier otra fecha futura.
            if es_fecha_futura(corregido):
                m.fecha_sospechosa = True
                m.motivo_sospecha = motivo_fecha_futura(corregido)

        CorreccionHorasService._recalcular_trabajadores(
            db, {m.user_id for m in pendientes}
        )
        db.commit()
        db.refresh(correccion)

        return {
            "aplicada": True,
            "correccion_id": correccion.id,
            "cantidad": len(pendientes),
            "ya_corregidas": ya_corregidas,
            "posibles_duplicados": duplicados,
            "horas": horas,
            "fecha_desde": local_iso(desde),
            "fecha_hasta": local_iso(hasta) if hasta else None,
            "estado": correccion.estado,
            "primer_cambio": ejemplos[0] if ejemplos else None,
            "ultimo_cambio": ejemplos[-1] if ejemplos else None,
            "ejemplos": ejemplos,
        }

    # ------------------------------------------------------------------
    # Revertir corrección
    # ------------------------------------------------------------------
    @staticmethod
    def revertir(db: Session, correccion_id: int) -> Dict[str, Any]:
        correccion = db.get(CorreccionHoras, int(correccion_id))
        if not correccion:
            raise LookupError(f"Corrección {correccion_id} no encontrada.")
        if correccion.estado != "aplicada":
            raise ValueError(
                f"La corrección {correccion_id} no está aplicada (estado: {correccion.estado})."
            )

        restauradas = 0
        omitidas = 0
        user_ids: Set[str] = set()
        for detalle in correccion.detalles:
            user_ids.add(detalle.user_id or "")
            marcacion = db.get(Marcacion, int(detalle.marcacion_id))
            if marcacion and marcacion.timestamp == detalle.timestamp_corregido:
                marcacion.timestamp = detalle.timestamp_original
                # Las filas corregidas partían de marcas no sospechosas y no
                # futuras; al revertir se restaura ese estado.
                marcacion.fecha_sospechosa = False
                marcacion.motivo_sospecha = None
                restauradas += 1
            else:
                # Si la marca cambió después de la corrección no se sobreescribe.
                omitidas += 1

        correccion.estado = "revertida"
        correccion.revertido_el = datetime.utcnow()
        CorreccionHorasService._recalcular_trabajadores(db, user_ids)
        db.commit()

        return {
            "revertida": True,
            "correccion_id": correccion.id,
            "restauradas": restauradas,
            "omitidas": omitidas,
            "estado": correccion.estado,
        }

    # ------------------------------------------------------------------
    # Historial
    # ------------------------------------------------------------------
    @staticmethod
    def historial(db: Session, limit: int = 20) -> List[Dict[str, Any]]:
        filas = (
            db.query(CorreccionHoras)
            .order_by(CorreccionHoras.id.desc())
            .limit(max(1, min(int(limit), 100)))
            .all()
        )
        return [
            {
                "id": c.id,
                "fecha_desde": local_iso(c.fecha_desde) if c.fecha_desde else None,
                "fecha_hasta": local_iso(c.fecha_hasta) if c.fecha_hasta else None,
                "horas": c.horas,
                "cantidad": c.cantidad,
                "estado": c.estado,
                "mensaje": c.mensaje,
                "creado_el": utc_iso(c.creado_el) if c.creado_el else None,
                "revertido_el": utc_iso(c.revertido_el) if c.revertido_el else None,
            }
            for c in filas
        ]
