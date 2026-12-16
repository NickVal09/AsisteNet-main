"""
Mantenimiento puntual de datos.

Operaciones destructivas, explícitas y auditables. Requieren autorización
administrativa (el router se monta con `verify_authorization`) y una
confirmación por texto para evitar ejecuciones accidentales.
"""

from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.timezone import ahora_local, limite_futuro
from app.models.marcacion import Marcacion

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
