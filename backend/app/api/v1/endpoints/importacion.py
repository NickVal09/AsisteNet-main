import os
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Query, UploadFile, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.core.database import get_db
from app.core.security import verify_import_authorization
from app.services.import_service import ImportService
from app.services.colaborador_import_service import ColaboradorImportService
from app.services.excel_import_service import (
    ExcelImportService,
    EXTENSIONES_EXCEL,
    MAX_EXCEL_BYTES,
)
from app.schemas.importacion import (
    ImportacionResult,
    ImportacionColaboradoresResult,
    ImportacionExcelResult,
    EjecucionRead,
)
from app.models.ejecucion import EjecucionSincronizacion

router = APIRouter()


@router.post("/csv", response_model=ImportacionResult, dependencies=[Depends(verify_import_authorization)])
def trigger_csv_import(
    archivo_csv: Optional[str] = Query(None, description="Ruta opcional al archivo CSV. Si se omite, usa la ruta por defecto."),
    db: Session = Depends(get_db),
):
    """
    Ejecuta el proceso de importación del archivo CSV de marcaciones hacia MySQL.
    Operación idempotente: puede ejecutarse múltiples veces de manera segura.
    Requiere autorización mediante API Key / Bearer Token o entorno de desarrollo local.
    """
    try:
        resultado = ImportService.import_csv(db=db, csv_file_path=archivo_csv)
        return ImportacionResult(**resultado)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Fallo en la importación: {str(e)}"
        )


@router.post("/colaboradores", response_model=ImportacionColaboradoresResult, dependencies=[Depends(verify_import_authorization)])
def trigger_colaboradores_import(
    archivo_xls: Optional[str] = Query(None, description="Ruta opcional al archivo .xls de colaboradores."),
    db: Session = Depends(get_db),
):
    """
    Ejecuta el importador de colaboradores desde el archivo Excel .xls hacia MySQL.
    - Relaciona los nombres y departamentos con las marcaciones existentes.
    - No elimina ni modifica marcaciones originales.
    - Actualiza trabajadores existentes por su código AC No.
    - Operación idempotente.
    """
    try:
        resultado = ColaboradorImportService.import_from_xls(db=db, xls_file_path=archivo_xls)
        return ImportacionColaboradoresResult(**resultado)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Fallo en la importación de colaboradores: {str(e)}"
        )


@router.post("/excel", response_model=ImportacionExcelResult, dependencies=[Depends(verify_import_authorization)])
def trigger_excel_import(
    archivo: UploadFile = File(
        ...,
        description="Libro Excel exportado de la base anterior (.xlsx, .xlsm o .xls).",
    ),
    db: Session = Depends(get_db),
):
    """
    Importa marcaciones y trabajadores desde un archivo Excel subido desde la web.

    - Detecta automáticamente hojas, encabezados y columnas.
    - Conserva identificadores como texto y fechas históricas sospechosas.
    - Operación idempotente: omite duplicados mediante el hash SHA-256.
    """
    nombre_archivo = os.path.basename(archivo.filename or "").strip()
    if not nombre_archivo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debes seleccionar un archivo Excel.",
        )

    extension = os.path.splitext(nombre_archivo)[1].lower()
    if extension not in EXTENSIONES_EXCEL:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato no soportado. Usa un archivo .xlsx, .xlsm o .xls.",
        )

    try:
        contenido = archivo.file.read(MAX_EXCEL_BYTES + 1)
        if not contenido:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El archivo Excel está vacío.",
            )
        if len(contenido) > MAX_EXCEL_BYTES:
            raise HTTPException(
                status_code=413,
                detail="El archivo supera el límite de 50 MB.",
            )

        resultado = ExcelImportService.import_excel(
            db=db,
            contenido=contenido,
            nombre_archivo=nombre_archivo,
        )
        return ImportacionExcelResult(**resultado)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Fallo en la importación Excel: {str(exc)}",
        ) from exc


@router.get("/historial", response_model=List[EjecucionRead])
def get_import_history(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """Retorna el historial de ejecuciones de importación y sincronización."""
    return db.query(EjecucionSincronizacion).order_by(
        desc(EjecucionSincronizacion.id)
    ).limit(limit).all()

