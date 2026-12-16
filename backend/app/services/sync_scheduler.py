"""
Cron interno de sincronizacion con el K20.

Se ejecuta dentro del proceso web (uvicorn), asi que no depende de que el
navegador este abierto ni de tareas externas. Por defecto:

  SYNC_AUTOMATICA_ENABLED=True
  SYNC_HORA_DIARIA=07:00   (hora de Peru, America/Lima)

Tambien admite el modo intervalo con SYNC_INTERVALO_MINUTOS (dejando
SYNC_HORA_DIARIA vacio).

La sincronizacion usa MySQL GET_LOCK en SyncService, por lo que es seguro
aunque coincida con un sync manual desde la web.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import settings
from app.core.database import SessionLocal
from app.services.sync_service import SyncService

logger = logging.getLogger("asistencia-k20.scheduler")

ZONA_HORARIA = "America/Lima"

_scheduler: Optional[BackgroundScheduler] = None


def _parse_hora(valor: str) -> tuple[int, int]:
    """Convierte 'HH:MM' en (hora, minuto). Si es invalido usa 07:00."""
    try:
        partes = str(valor or "").strip().replace(".", ":").split(":")
        hora = int(partes[0])
        minuto = int(partes[1]) if len(partes) > 1 else 0
        if 0 <= hora <= 23 and 0 <= minuto <= 59:
            return hora, minuto
    except Exception:  # noqa: BLE001
        pass
    logger.warning("SYNC_HORA_DIARIA invalida (%r): se usa 07:00.", valor)
    return 7, 0


def _ejecutar_sync(motivo: str = "cron") -> None:
    """Ejecuta una sincronizacion automatica con una sesion propia."""
    db = SessionLocal()
    try:
        logger.info("[scheduler] Iniciando sincronizacion (%s)...", motivo)
        resultado = SyncService.ejecutar_automatica(db)
        logger.info("[scheduler] Sincronizacion completada: %s", resultado)
    except Exception as exc:  # noqa: BLE001
        logger.error("[scheduler] Error en sincronizacion (%s): %s", motivo, exc, exc_info=True)
    finally:
        db.close()


def _ultima_sincronizacion() -> Optional[datetime]:
    """Devuelve cuando termino la ultima sincronizacion completada (si existe)."""
    db = SessionLocal()
    try:
        estado = SyncService.estado(db)
        ultima = estado.get("ultima_sincronizacion_completada") or {}
        valor = ultima.get("finalizado_el") or ultima.get("iniciado_el")
        if not valor:
            return None
        if isinstance(valor, datetime):
            return valor
        return datetime.fromisoformat(str(valor))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[scheduler] No se pudo leer la ultima sincronizacion: %s", exc)
        return None
    finally:
        db.close()


def iniciar_scheduler() -> None:
    """Registra el cron diario (o el intervalo) si la sincronizacion esta activa."""
    global _scheduler

    if not settings.SYNC_AUTOMATICA_ENABLED:
        logger.info("[scheduler] Sincronizacion automatica desactivada (SYNC_AUTOMATICA_ENABLED=False).")
        return

    if _scheduler is not None and _scheduler.running:
        return

    _scheduler = BackgroundScheduler(timezone=ZONA_HORARIA)

    hora_texto = (settings.SYNC_HORA_DIARIA or "").strip()
    if hora_texto:
        hora, minuto = _parse_hora(hora_texto)
        trigger = CronTrigger(hour=hora, minute=minuto, timezone=ZONA_HORARIA)
        descripcion = f"todos los dias a las {hora:02d}:{minuto:02d} ({ZONA_HORARIA})"
    else:
        trigger = IntervalTrigger(minutes=settings.SYNC_INTERVALO_MINUTOS)
        descripcion = f"cada {settings.SYNC_INTERVALO_MINUTOS} minutos"

    _scheduler.add_job(
        _ejecutar_sync,
        trigger=trigger,
        id="k20_sync_cron",
        name="Sincronizacion automatica K20",
        kwargs={"motivo": "cron"},
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
        replace_existing=True,
    )
    _scheduler.start()
    logger.info("[scheduler] Sincronizacion K20 activa: %s", descripcion)

    # Recuperacion: si el servidor estuvo apagado a la hora del cron, se
    # ejecuta una sincronizacion poco despues de arrancar.
    ultima = _ultima_sincronizacion()
    limite = datetime.now(timezone.utc) - timedelta(hours=settings.SYNC_RECUPERACION_HORAS)
    if ultima is None or ultima.replace(tzinfo=timezone.utc) < limite:
        logger.info(
            "[scheduler] Ultima sincronizacion antigua (%s): se programara una de recuperacion.",
            ultima,
        )
        _scheduler.add_job(
            _ejecutar_sync,
            trigger="date",
            run_date=datetime.now(timezone.utc) + timedelta(seconds=30),
            id="k20_sync_recuperacion",
            name="Sincronizacion de recuperacion K20",
            kwargs={"motivo": "recuperacion"},
            max_instances=1,
            replace_existing=True,
        )


def detener_scheduler() -> None:
    """Detiene el cron al apagar la aplicacion."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("[scheduler] Scheduler detenido.")
    _scheduler = None
