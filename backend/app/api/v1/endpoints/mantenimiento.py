"""
Mantenimiento puntual de datos.

Operaciones destructivas, explícitas y auditables. Requieren autorización
administrativa (el router se monta con `verify_authorization`) y una
confirmación por texto para evitar ejecuciones accidentales.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.timezone import ahora_local, limite_futuro
from app.models.marcacion import Marcacion
from app.services.correccion_horas_service import CorreccionHorasService

router = APIRouter()


@router.post("/purgar-fechas-sospechosas")
def purgar_fechas_sospechosas(
    confirmar: str = Query(..., description="Escribe ELIMINAR para confirmar"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Elimina definitivamente las marcaciones marcadas como fecha sospechosa
    (años futuros/anómalos) y devuelve una copia completa de lo eliminado.

    - Requiere `?confirmar=ELIMINAR`.
    - No toca ninguna otra marcación.
    - Recalcula los totales por trabajador (`trabajadores.total_marcaciones`,
      primer y último registro).
    - La respuesta incluye el respaldo de los registros borrados, para poder
      restaurarlos si hiciera falta.
    """
    if (confirmar or "").strip().upper() != "ELIMINAR":
        raise HTTPException(
            status_code=400,
            detail="Confirmación inválida: agregue ?confirmar=ELIMINAR",
        )

    referencia = ahora_local()
    limite = limite_futuro(referencia)
    filas = (
        db.query(Marcacion)
        .filter(
            or_(
                Marcacion.fecha_sospechosa == True,  # noqa: E712
                Marcacion.timestamp > limite,
            )
        )
        .order_by(Marcacion.id)
        .all()
    )

    backup = [
        {
            "id": f.id,
            "uid": f.uid,
            "dispositivo_id": f.dispositivo_id,
            "ejecucion_id": f.ejecucion_id,
            "user_id": f.user_id,
            "timestamp": f.timestamp.isoformat() if f.timestamp else None,
            "status": f.status,
            "punch": f.punch,
            "fecha_sospechosa": f.fecha_sospechosa,
            "motivo_sospecha": f.motivo_sospecha,
            "hash_deduplicacion": f.hash_deduplicacion,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in filas
    ]
    ids = [f.id for f in filas]

    if ids:
        db.query(Marcacion).filter(Marcacion.id.in_(ids)).delete(
            synchronize_session=False
        )
        # El padrón guarda contadores denormalizados: se recalculan para que
        # no sigan contando registros que ya no existen.
        db.execute(
            text(
                """
                UPDATE trabajadores t
                LEFT JOIN (
                    SELECT user_id,
                           COUNT(*) AS total,
                           MIN(timestamp) AS primer,
                           MAX(timestamp) AS ultimo
                    FROM marcaciones
                    GROUP BY user_id
                ) m ON m.user_id = t.user_id
                SET t.total_marcaciones = COALESCE(m.total, 0),
                    t.primer_registro = m.primer,
                    t.ultimo_registro = m.ultimo
                """
            )
        )
        db.commit()

    restantes = db.query(Marcacion).count()

    return {
        "eliminadas": len(ids),
        "ids_eliminados": ids,
        "marcaciones_restantes": restantes,
        "ejecutado_el": datetime.now(timezone.utc).isoformat(),
        "backup": backup,
    }


# ----------------------------------------------------------------------
# Corrección de horas (desfase del reloj del K20)
# ----------------------------------------------------------------------
@router.get("/corregir-horas/preview")
def preview_correccion_horas(
    fecha_desde: datetime = Query(..., description="Inicio del rango (hora Perú)"),
    fecha_hasta: Optional[datetime] = Query(None, description="Fin del rango (hora Perú)"),
    horas: int = Query(4, ge=1, le=12, description="Horas a sumar (1 a 12)"),
    limite: int = Query(200, ge=1, le=1000, description="Máximo de filas de muestra"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Previsualiza el desplazamiento de horas sobre marcaciones no sospechosas.
    No modifica la base de datos. Omite las que ya fueron corregidas.
    """
    try:
        return CorreccionHorasService.preview(
            db,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            horas=horas,
            limite=limite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/corregir-horas")
def aplicar_correccion_horas(
    confirmar: str = Query(..., description="Escribe CORREGIR para confirmar"),
    fecha_desde: datetime = Query(..., description="Inicio del rango (hora Perú)"),
    fecha_hasta: Optional[datetime] = Query(None, description="Fin del rango (hora Perú)"),
    horas: int = Query(4, ge=1, le=12, description="Horas a sumar (1 a 12)"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Suma las horas indicadas al timestamp de las marcaciones del rango,
    conservando minutos y segundos. Guarda respaldo completo en las tablas
    ``correcciones_horas`` y ``correcciones_horas_detalle`` para poder revertir.

    - Requiere ``?confirmar=CORREGIR``.
    - Excluye fechas sospechosas/futuras.
    - Es idempotente: no vuelve a desplazar marcas ya corregidas.
    - Mantiene el hash de deduplicación original para no duplicar en próximas
      sincronizaciones con el K20.
    """
    if (confirmar or "").strip().upper() != "CORREGIR":
        raise HTTPException(
            status_code=400,
            detail="Confirmación inválida: agregue ?confirmar=CORREGIR",
        )
    try:
        return CorreccionHorasService.aplicar(
            db,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            horas=horas,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/corregir-horas/{correccion_id}/revertir")
def revertir_correccion_horas(
    correccion_id: int,
    confirmar: str = Query(..., description="Escribe REVERTIR para confirmar"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Restaura los timestamps originales de una corrección aplicada."""
    if (confirmar or "").strip().upper() != "REVERTIR":
        raise HTTPException(
            status_code=400,
            detail="Confirmación inválida: agregue ?confirmar=REVERTIR",
        )
    try:
        return CorreccionHorasService.revertir(db, correccion_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/correcciones-horas")
def historial_correcciones_horas(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list:
    """Historial de correcciones de horas aplicadas o revertidas."""
    return CorreccionHorasService.historial(db, limit=limit)
