"""
Importación de la base histórica desde un libro Excel (.xlsx, .xlsm o .xls).

La sección "Importar Excel" permite subir un único libro exportado de la base
anterior y cargar automáticamente marcaciones y trabajadores. El importador es
tolerante con el formato de origen:

- Detecta automáticamente la fila de encabezados (aunque haya títulos arriba).
- Reconoce columnas en español o inglés (user_id / ID Trabajador / AC No.,
  timestamp / Fecha y Hora, nombre / Name, departamento / Department, etc.).
- Puede leer varias hojas del mismo libro (marcaciones y/o trabajadores).
- Acepta fechas como celdas de Excel, ISO, `YYYY-MM-DD HH:MM:SS` o `DD/MM/YYYY`.
- Conserva los identificadores como texto (incluidos ceros a la izquierda).
- Es idempotente: usa el mismo hash SHA-256 que la importación CSV para omitir
  duplicados sin alterar los registros existentes.
- Las fechas futuras o marcadas como sospechosas se conservan y se marcan igual
  que en la importación CSV, pero no contaminan el primer/último registro de los
  trabajadores.
"""

import io
import os
import re
import time
import unicodedata
from datetime import date, datetime, time as dtime, timedelta
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

import openpyxl
import xlrd
from openpyxl.utils.datetime import from_excel
from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session

from app.core.timezone import (
    ZONA_HORARIA,
    ahora_local,
    es_fecha_futura,
    limite_futuro,
    motivo_fecha_futura,
)
from app.models.ejecucion import EjecucionSincronizacion
from app.models.marcacion import Marcacion
from app.models.trabajador import Trabajador
from app.services.import_service import ImportService

MAX_EXCEL_BYTES = 50 * 1024 * 1024
EXTENSIONES_EXCEL = {".xlsx", ".xlsm", ".xls"}
TAMANO_LOTE = 2500
FILAS_PREVIEW = 50

# --- Alias de encabezados (ya normalizados sin acentos ni puntuación) -------

_USER_ID_PRINCIPAL = {
    "user id",
    "userid",
    "id trabajador",
    "id del trabajador",
    "id trabajador user id",
    "id trabajador userid",
    "id empleado",
    "id del empleado",
    "trabajador id",
    "empleado id",
    "codigo trabajador",
    "codigo del trabajador",
    "codigo de trabajador",
    "codigo empleado",
    "codigo del empleado",
    "codigo",
    "ac no",
    "acno",
    "ac",
    "nro empleado",
    "numero empleado",
    "numero de empleado",
    "no empleado",
    "id usuario",
    "id del usuario",
    "codigo usuario",
    "codigo de usuario",
    "codigo biometrico",
    "codigo de marcacion",
}

_USER_ID_ALTERNATIVO = {
    "dni",
    "documento",
    "numero de documento",
    "nro documento",
    "nro de documento",
    "cedula",
    "cedula de ciudadania",
    "identificacion",
}

_TIMESTAMP_ALIASES = {
    "timestamp",
    "fecha y hora",
    "fecha hora",
    "fecha y hora marcacion",
    "fecha hora marcacion",
    "fecha y hora de marcacion",
    "fecha hora de marcacion",
    "fecha marcacion",
    "fecha de marcacion",
    "fecha registro",
    "fecha de registro",
    "fecha y hora registro",
    "fecha y hora de registro",
    "fecha marca",
    "fecha de marca",
    "marcacion",
    "marca",
    "datetime",
    "fecha completa",
    "fecha y hora timestamp",
    "timestamp marcacion",
}

_FECHA_ALIASES = {
    "fecha",
    "date",
    "fecha asistencia",
    "fecha de asistencia",
}

_HORA_ALIASES = {
    "hora",
    "time",
    "hora marcacion",
    "hora de marcacion",
    "hora registro",
    "hora de registro",
}

_STATUS_ALIASES = {
    "status",
    "status original",
    "estado",
    "estado original",
    "estatus",
}

_PUNCH_ALIASES = {
    "punch",
    "punch original",
    "punch orig",
    "tipo",
    "tipo marcacion",
    "tipo de marcacion",
    "codigo punch",
    "codigo de punch",
    "punch codigo",
    "tipo punch",
    "tipo de punch",
}

_UID_ALIASES = {
    "uid",
    "uid original",
    "uid orig",
    "id biometrico",
    "id del biometrico",
    "id reloj",
    "id del reloj",
}

_SOSPECHOSA_ALIASES = {
    "fecha sospechosa",
    "es sospechosa",
    "sospechosa",
    "anomalia",
    "fecha anomala",
    "marcado sospechoso",
}

_MOTIVO_ALIASES = {
    "motivo sospecha",
    "motivo de sospecha",
    "motivo",
    "motivo fecha sospechosa",
    "razon sospecha",
}

_NOMBRE_ALIASES = {
    "nombre",
    "nombres",
    "nombre completo",
    "nombre del trabajador",
    "nombre trabajador",
    "nombre del colaborador",
    "nombre colaborador",
    "colaborador",
    "trabajador",
    "name",
    "full name",
    "nombres y apellidos",
    "apellidos y nombres",
    "apellidos nombres",
    "nombre empleado",
    "nombre del empleado",
}

_DEPARTAMENTO_ALIASES = {
    "departamento",
    "department",
    "departamento del trabajador",
    "departamento trabajador",
    "area",
    "area de trabajo",
    "area del trabajador",
    "gerencia",
    "oficina",
    "depto",
    "dep",
    "unidad organizacional",
}

_FORMATOS_FECHA_HORA = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%d/%m/%Y %H:%M:%S.%f",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d-%m-%Y",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
)


def _normalizar_encabezado(valor: Any) -> str:
    if valor is None:
        return ""
    texto = str(valor).strip().lower()
    texto = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    texto = texto.replace("_", " ").replace(".", " ")
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _vacio(valor: Any) -> bool:
    if valor is None:
        return True
    if isinstance(valor, str):
        return valor.strip() == ""
    return False


def _fila_vacia(fila: Sequence[Any]) -> bool:
    return all(_vacio(valor) for valor in fila)


def _valor(fila: Sequence[Any], indice: Optional[int]) -> Any:
    if indice is None or indice < 0 or indice >= len(fila):
        return None
    return fila[indice]


def _buscar_columna(headers: Sequence[str], aliases: set) -> Optional[int]:
    for idx, header in enumerate(headers):
        if header and header in aliases:
            return idx
    # Etiquetas compuestas, por ejemplo "ID Trabajador (user_id)" o
    # "Fecha y Hora (timestamp)".
    for idx, header in enumerate(headers):
        if not header:
            continue
        for alias in aliases:
            if len(alias) >= 5 and (
                header.startswith(alias + " ") or header.endswith(" " + alias)
            ):
                return idx
    return None


def _columnas_vacias() -> Dict[str, Optional[int]]:
    return {
        "user_id": None,
        "timestamp": None,
        "fecha": None,
        "hora": None,
        "status": None,
        "punch": None,
        "uid": None,
        "fecha_sospechosa": None,
        "motivo_sospecha": None,
        "nombre": None,
        "departamento": None,
    }


def _mapear_columnas(
    headers: Sequence[str], nombre_hoja: str
) -> Tuple[Optional[str], Dict[str, Optional[int]], int]:
    cols = _columnas_vacias()

    user_principal = _buscar_columna(headers, _USER_ID_PRINCIPAL)
    user_alternativo = _buscar_columna(headers, _USER_ID_ALTERNATIVO)
    user_col = user_principal if user_principal is not None else user_alternativo

    cols.update(
        {
            "user_id": user_col,
            "timestamp": _buscar_columna(headers, _TIMESTAMP_ALIASES),
            "fecha": _buscar_columna(headers, _FECHA_ALIASES),
            "hora": _buscar_columna(headers, _HORA_ALIASES),
            "status": _buscar_columna(headers, _STATUS_ALIASES),
            "punch": _buscar_columna(headers, _PUNCH_ALIASES),
            "uid": _buscar_columna(headers, _UID_ALIASES),
            "fecha_sospechosa": _buscar_columna(headers, _SOSPECHOSA_ALIASES),
            "motivo_sospecha": _buscar_columna(headers, _MOTIVO_ALIASES),
            "nombre": _buscar_columna(headers, _NOMBRE_ALIASES),
            "departamento": _buscar_columna(headers, _DEPARTAMENTO_ALIASES),
        }
    )

    tiene_marca_temporal = (
        cols["timestamp"] is not None or cols["fecha"] is not None
    )
    if cols["user_id"] is not None and tiene_marca_temporal:
        score = 10
        if cols["timestamp"] is not None:
            score += 5
        if cols["fecha"] is not None:
            score += 2
        if cols["hora"] is not None:
            score += 2
        if cols["status"] is not None:
            score += 2
        if cols["punch"] is not None:
            score += 2
        if cols["uid"] is not None:
            score += 1
        if cols["nombre"] is not None:
            score += 1
        if cols["departamento"] is not None:
            score += 1
        if user_principal is not None:
            score += 2
        return "marcaciones", cols, score

    # Hoja de padrón: debe tener identificador y nombre o departamento.
    if cols["user_id"] is None and (cols["nombre"] is not None or cols["departamento"] is not None):
        # En un padrón simple la primera columna "id" puede ser el código.
        if "id" in headers:
            cols["user_id"] = headers.index("id")

    if cols["user_id"] is not None and (
        cols["nombre"] is not None or cols["departamento"] is not None
    ):
        score = 8
        if user_principal is not None or user_alternativo is not None:
            score += 1
        if cols["nombre"] is not None:
            score += 2
        if cols["departamento"] is not None:
            score += 2
        return "trabajadores", cols, score

    return None, cols, 0


def _detectar_hoja(
    nombre_hoja: str, filas_preview: Sequence[Sequence[Any]]
) -> Optional[Dict[str, Any]]:
    mejor: Optional[Dict[str, Any]] = None
    for idx, fila in enumerate(filas_preview):
        if not fila or _fila_vacia(fila):
            continue
        headers = [_normalizar_encabezado(v) for v in fila]
        modo, cols, score = _mapear_columnas(headers, nombre_hoja)
        if modo and (mejor is None or score > mejor["score"]):
            mejor = {
                "nombre": str(nombre_hoja),
                "modo": modo,
                "fila_cabecera": idx,
                "columnas": cols,
                "score": score,
            }
    return mejor


# --- Lectura de libros ------------------------------------------------------


def _iterar_filas_xls(
    sheet: Any,
    datemode: int,
    inicio: int = 0,
    fin: Optional[int] = None,
) -> Iterator[Tuple[Any, ...]]:
    fin = sheet.nrows if fin is None else min(fin, sheet.nrows)
    for r in range(inicio, fin):
        fila: List[Any] = []
        for c in range(sheet.ncols):
            cell = sheet.cell(r, c)
            valor = cell.value
            if cell.ctype == xlrd.XL_CELL_DATE:
                try:
                    dt = xlrd.xldate_as_datetime(valor, datemode)
                    if isinstance(valor, (int, float)) and 0 <= float(valor) < 1:
                        valor = dt.time()
                    else:
                        valor = dt
                except Exception:  # noqa: BLE001
                    pass
            elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                valor = bool(valor)
            elif cell.ctype in (
                xlrd.XL_CELL_EMPTY,
                xlrd.XL_CELL_BLANK,
                xlrd.XL_CELL_ERROR,
            ):
                valor = None
            fila.append(valor)
        yield tuple(fila)


def _iterar_filas_hoja(det: Dict[str, Any]) -> Iterator[Tuple[Any, ...]]:
    sheet = det["_sheet"]
    inicio = int(det["fila_cabecera"]) + 2  # siguiente fila a la cabecera
    if det["_tipo"] == "xls":
        yield from _iterar_filas_xls(
            sheet, det["_datemode"], inicio=inicio - 1
        )
    else:
        for fila in sheet.iter_rows(min_row=inicio, values_only=True):
            yield fila


def _cerrar_libro(tipo: Optional[str], libro: Any) -> None:
    if libro is None:
        return
    try:
        if tipo == "xls":
            libro.release_resources()
        else:
            libro.close()
    except Exception:  # noqa: BLE001
        pass


def _cargar_hojas(
    contenido: bytes, extension: str
) -> Tuple[str, Any, List[Dict[str, Any]]]:
    hojas: List[Dict[str, Any]] = []
    if extension == ".xls":
        tipo = "xls"
        try:
            libro = xlrd.open_workbook(
                file_contents=contenido, encoding_override="cp1252"
            )
        except Exception as exc:  # noqa: BLE001
            raise ValueError(
                "No se pudo leer el archivo .xls. Verifica que sea un Excel válido y no esté dañado."
            ) from exc
        for idx in range(libro.nsheets):
            sheet = libro.sheet_by_index(idx)
            preview = list(
                _iterar_filas_xls(sheet, libro.datemode, fin=FILAS_PREVIEW)
            )
            det = _detectar_hoja(sheet.name, preview)
            if det:
                det["_sheet"] = sheet
                det["_tipo"] = tipo
                det["_datemode"] = libro.datemode
                hojas.append(det)
        return tipo, libro, hojas

    tipo = "xlsx"
    try:
        libro = openpyxl.load_workbook(
            io.BytesIO(contenido), read_only=True, data_only=True
        )
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            "No se pudo leer el archivo Excel. Verifica que sea un .xlsx/.xlsm válido y no esté dañado."
        ) from exc

    for ws in libro.worksheets:
        try:
            preview = list(
                ws.iter_rows(min_row=1, max_row=FILAS_PREVIEW, values_only=True)
            )
        except Exception:  # noqa: BLE001
            preview = []
        det = _detectar_hoja(ws.title, preview)
        if det:
            det["_sheet"] = ws
            det["_tipo"] = tipo
            det["_datemode"] = 0
            hojas.append(det)
    return tipo, libro, hojas


# --- Conversión de valores --------------------------------------------------


def _texto_id(valor: Any) -> str:
    if valor is None or isinstance(valor, bool):
        return ""
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        if valor.is_integer():
            return str(int(valor))
        return str(valor).strip()
    if isinstance(valor, (datetime, date, dtime)):
        return ""
    texto = str(valor).strip()
    # Excel a veces devuelve un ID numérico como texto "104.0".
    if re.fullmatch(r"\d+\.0+", texto):
        return texto.split(".")[0]
    return texto


def _texto_celda(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "1" if valor else "0"
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        if valor.is_integer():
            return str(int(valor))
        return str(valor).strip()
    if isinstance(valor, datetime):
        return valor.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(valor, date):
        return valor.strftime("%Y-%m-%d")
    if isinstance(valor, dtime):
        return valor.strftime("%H:%M:%S")
    return str(valor).strip()


def _normalizar_datetime(dt: Any) -> Optional[datetime]:
    if isinstance(dt, datetime):
        if dt.tzinfo is not None:
            dt = dt.astimezone(ZONA_HORARIA).replace(tzinfo=None)
        return dt.replace(microsecond=0)
    if isinstance(dt, date):
        return datetime(dt.year, dt.month, dt.day)
    return None


def _parsear_timestamp(valor: Any) -> Optional[datetime]:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (datetime, date)):
        return _normalizar_datetime(valor)
    if isinstance(valor, dtime):
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
        if not (1 <= numero <= 2958465):
            return None
        try:
            convertido = from_excel(numero)
        except Exception:  # noqa: BLE001
            return None
        return _normalizar_datetime(convertido)

    texto = str(valor).strip()
    if not texto:
        return None

    # ISO 8601 (incluye offsets -05:00 / +00:00 y sufijo Z).
    try:
        candidato_iso = texto[:-1] + "+00:00" if texto.endswith(("Z", "z")) else texto
        return _normalizar_datetime(datetime.fromisoformat(candidato_iso))
    except ValueError:
        pass

    for formato in _FORMATOS_FECHA_HORA:
        try:
            return _normalizar_datetime(datetime.strptime(texto, formato))
        except ValueError:
            continue

    # Fechas con sufijo horario en español: "a. m." / "p. m.".
    texto_am_pm = (
        texto.replace("a. m.", "AM")
        .replace("p. m.", "PM")
        .replace("a.m.", "AM")
        .replace("p.m.", "PM")
    )
    if texto_am_pm != texto:
        texto_am_pm = re.sub(r"\s+", " ", texto_am_pm)
        for formato in (
            "%d/%m/%Y %I:%M:%S %p",
            "%d/%m/%Y %I:%M %p",
            "%d-%m-%Y %I:%M:%S %p",
            "%d-%m-%Y %I:%M %p",
        ):
            try:
                return _normalizar_datetime(datetime.strptime(texto_am_pm, formato))
            except ValueError:
                continue

    return None


def _parsear_hora(valor: Any) -> Optional[dtime]:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, dtime):
        return valor.replace(microsecond=0)
    if isinstance(valor, datetime):
        return valor.time().replace(microsecond=0)
    if isinstance(valor, timedelta):
        segundos = int(round(valor.total_seconds())) % 86400
        return dtime(segundos // 3600, (segundos % 3600) // 60, segundos % 60)
    if isinstance(valor, (int, float)):
        numero = float(valor)
        if 0 <= numero < 1:
            segundos = int(round(numero * 86400)) % 86400
            return dtime(segundos // 3600, (segundos % 3600) // 60, segundos % 60)
        if numero == int(numero) and 0 <= int(numero) <= 2400:
            entero = int(numero)
            hh, mm = divmod(entero, 100)
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                return dtime(hh, mm)
        return None

    texto = str(valor).strip().lower()
    if not texto:
        return None
    texto = (
        texto.replace("a. m.", "am")
        .replace("p. m.", "pm")
        .replace("a.m.", "am")
        .replace("p.m.", "pm")
    )
    texto = re.sub(r"\s+", " ", texto)
    if re.fullmatch(r"\d+(\.\d+)?", texto):
        return _parsear_hora(float(texto))
    for formato in ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p", "%H%M", "%H%M%S"):
        try:
            return datetime.strptime(texto, formato).time().replace(microsecond=0)
        except ValueError:
            continue
    return None


def _tiene_hora_explicita(valor: Any) -> bool:
    if isinstance(valor, datetime):
        return valor.time() != dtime.min
    if isinstance(valor, dtime):
        return True
    if isinstance(valor, str):
        return bool(re.search(r"\d{1,2}:\d{2}", valor))
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return not float(valor).is_integer()
    return False


def _extraer_timestamp(
    fila: Sequence[Any], cols: Dict[str, Optional[int]]
) -> Optional[datetime]:
    ts_val = _valor(fila, cols.get("timestamp"))
    fecha_val = _valor(fila, cols.get("fecha"))
    hora_val = _valor(fila, cols.get("hora"))

    if not _vacio(ts_val):
        base = _parsear_timestamp(ts_val)
        if base is not None:
            if not _vacio(hora_val) and not _tiene_hora_explicita(ts_val):
                hora = _parsear_hora(hora_val)
                if hora is None:
                    return None
                base = datetime.combine(base.date(), hora)
            return base
        # Si el timestamp venía solo como hora y existe una columna Fecha,
        # se usa como hora de esa fecha.
        if cols.get("fecha") is not None:
            posible_hora = _parsear_hora(ts_val)
            if posible_hora is not None and _vacio(hora_val):
                hora_val = ts_val
        else:
            return None

    if _vacio(fecha_val):
        return None
    base = _parsear_timestamp(fecha_val)
    if base is None:
        return None
    if not _vacio(hora_val):
        hora = _parsear_hora(hora_val)
        if hora is None:
            return None
        base = datetime.combine(base.date(), hora)
    return base


def _parsear_entero(valor: Any, defecto: Optional[int]) -> Optional[int]:
    if _vacio(valor):
        return defecto
    if isinstance(valor, bool):
        return int(valor)
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        return int(valor)
    texto = str(valor).strip()
    try:
        return int(float(texto))
    except ValueError:
        pass
    coincidencia = re.search(r"-?\d+", texto)
    if coincidencia:
        try:
            return int(coincidencia.group(0))
        except ValueError:
            return defecto
    return defecto


def _parsear_bool(valor: Any) -> bool:
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return valor != 0
    if valor is None:
        return False
    texto = _normalizar_encabezado(valor)
    return texto in {"1", "si", "s", "true", "verdadero", "x", "yes", "y"}


def _limpiar_nombre(valor: Any, user_id: str) -> Optional[str]:
    nombre = _texto_celda(valor).strip()
    if not nombre:
        return None
    if nombre.lower() in {
        "sin nombre registrado",
        "sin nombre",
        "-",
        "—",
        "n/a",
        "na",
    }:
        return None
    if nombre == user_id:
        return None
    if nombre.isdigit() and user_id.isdigit() and int(nombre) == int(user_id):
        return None
    return nombre[:150]


def _limpiar_departamento(valor: Any) -> Optional[str]:
    departamento = _texto_celda(valor).strip()
    if not departamento:
        return None
    if departamento.lower() in {
        "-",
        "—",
        "n/a",
        "na",
        "sin nombre registrado",
        "sin nombre",
        "sin departamento",
        "sin departamento registrado",
        "no registrado",
    }:
        return None
    return departamento[:100]


def _fusionar_metadata(
    metadata: Dict[str, Dict[str, Optional[str]]],
    user_id: str,
    nombre_raw: Any,
    departamento_raw: Any,
) -> None:
    datos = metadata.setdefault(user_id, {"nombre": None, "departamento": None})
    nombre = _limpiar_nombre(nombre_raw, user_id)
    if nombre is not None:
        datos["nombre"] = nombre
    departamento = _limpiar_departamento(departamento_raw)
    if departamento is not None:
        datos["departamento"] = departamento


def _fragmentos(valores: Sequence[str], tamano: int = 400) -> Iterator[Sequence[str]]:
    for inicio in range(0, len(valores), tamano):
        yield valores[inicio : inicio + tamano]


class ExcelImportService:
    @staticmethod
    def import_excel(
        db: Session,
        contenido: bytes,
        nombre_archivo: str = "importacion.xlsx",
    ) -> Dict[str, Any]:
        """
        Importa marcaciones y trabajadores desde un libro Excel.

        `contenido` son los bytes del archivo (subido por la web o leído de
        disco) y `nombre_archivo` se conserva en la auditoría.
        """
        start_time = time.time()
        nombre_archivo = os.path.basename(nombre_archivo or "importacion.xlsx")[:255]
        extension = os.path.splitext(nombre_archivo)[1].lower()
        if extension not in EXTENSIONES_EXCEL:
            raise ValueError(
                "Formato no soportado. Sube un archivo Excel .xlsx, .xlsm o .xls."
            )
        if not contenido:
            raise ValueError("El archivo Excel está vacío.")

        dispositivo = ImportService.get_or_create_default_device(db)

        ejecucion = EjecucionSincronizacion(
            origen="excel_import",
            dispositivo_id=dispositivo.id,
            archivo_nombre=nombre_archivo,
            estado="en_progreso",
            iniciado_el=datetime.utcnow(),
        )
        db.add(ejecucion)
        db.commit()
        db.refresh(ejecucion)
        ejecucion_id = ejecucion.id

        referencia = ahora_local()
        hashes_existentes = {
            h for (h,) in db.query(Marcacion.hash_deduplicacion).all()
        }

        total_leidos = 0
        nuevos_registros = 0
        duplicados_omitidos = 0
        fechas_sospechosas = 0
        errores_count = 0
        metadata_trabajadores: Dict[str, Dict[str, Optional[str]]] = {}
        hojas_procesadas: List[str] = []
        registros_lote: List[Marcacion] = []
        tipo_libro: Optional[str] = None
        libro = None

        try:
            tipo_libro, libro, hojas = _cargar_hojas(contenido, extension)
            if not hojas:
                raise ValueError(
                    "No se reconoció ninguna hoja de marcaciones o trabajadores. "
                    "Se esperaban columnas como 'ID Trabajador'/'user_id' y "
                    "'Fecha y Hora'/'timestamp' (o 'Fecha' + 'Hora'), o bien un "
                    "padrón con 'ID Trabajador', 'Nombre' y 'Departamento'."
                )

            # Primero los padrones para tener nombres/departamentos antes de
            # asociar las marcaciones; el orden de las hojas no importa.
            hojas_ordenadas = sorted(
                hojas, key=lambda d: 0 if d["modo"] == "trabajadores" else 1
            )

            for det in hojas_ordenadas:
                cols = det["columnas"]
                hojas_procesadas.append(f"{det['nombre']} ({det['modo']})")

                if det["modo"] == "trabajadores":
                    for fila in _iterar_filas_hoja(det):
                        if _fila_vacia(fila):
                            continue
                        user_id = _texto_id(_valor(fila, cols.get("user_id")))
                        if not user_id:
                            continue
                        if len(user_id) > 50:
                            errores_count += 1
                            continue
                        _fusionar_metadata(
                            metadata_trabajadores,
                            user_id,
                            _valor(fila, cols.get("nombre")),
                            _valor(fila, cols.get("departamento")),
                        )
                    continue

                for fila in _iterar_filas_hoja(det):
                    if _fila_vacia(fila):
                        continue
                    total_leidos += 1
                    try:
                        user_id = _texto_id(_valor(fila, cols.get("user_id")))
                        if not user_id or len(user_id) > 50:
                            raise ValueError("ID de trabajador inválido o vacío")

                        ts = _extraer_timestamp(fila, cols)
                        if ts is None:
                            raise ValueError("Fecha/hora inválida")

                        status_val = _parsear_entero(
                            _valor(fila, cols.get("status")), 1
                        )
                        punch_val = _parsear_entero(
                            _valor(fila, cols.get("punch")), 0
                        )
                        uid_val = _parsear_entero(
                            _valor(fila, cols.get("uid")), None
                        )
                        if status_val is None:
                            status_val = 1
                        if punch_val is None:
                            punch_val = 0

                        _fusionar_metadata(
                            metadata_trabajadores,
                            user_id,
                            _valor(fila, cols.get("nombre")),
                            _valor(fila, cols.get("departamento")),
                        )

                        marcada_sospechosa = _parsear_bool(
                            _valor(fila, cols.get("fecha_sospechosa"))
                        )
                        es_futura = es_fecha_futura(ts, referencia)
                        es_sospechosa = marcada_sospechosa or es_futura

                        motivo_excel = _texto_celda(
                            _valor(fila, cols.get("motivo_sospecha"))
                        ).strip()
                        motivo = None
                        if es_futura:
                            motivo = motivo_fecha_futura(ts, referencia)
                        elif marcada_sospechosa:
                            motivo = motivo_excel or "marcado_en_archivo_origen"
                        elif motivo_excel:
                            motivo = motivo_excel
                        if motivo:
                            motivo = motivo[:100]

                        if es_sospechosa:
                            fechas_sospechosas += 1

                        ts_str = ts.strftime("%Y-%m-%d %H:%M:%S")
                        dedup_hash = ImportService.calculate_dedup_hash(
                            dispositivo.id,
                            user_id,
                            ts_str,
                            int(status_val),
                            int(punch_val),
                        )
                        if dedup_hash in hashes_existentes:
                            duplicados_omitidos += 1
                            continue
                        hashes_existentes.add(dedup_hash)

                        registros_lote.append(
                            Marcacion(
                                uid=uid_val,
                                dispositivo_id=dispositivo.id,
                                ejecucion_id=ejecucion_id,
                                user_id=user_id,
                                timestamp=ts,
                                status=int(status_val),
                                punch=int(punch_val),
                                fecha_sospechosa=es_sospechosa,
                                motivo_sospecha=motivo[:100] if motivo else None,
                                hash_deduplicacion=dedup_hash,
                            )
                        )
                        nuevos_registros += 1

                        if len(registros_lote) >= TAMANO_LOTE:
                            db.bulk_save_objects(registros_lote)
                            db.commit()
                            registros_lote.clear()

                    except Exception:  # noqa: BLE001
                        errores_count += 1
                        continue

            if registros_lote:
                db.bulk_save_objects(registros_lote)
                db.commit()
                registros_lote.clear()

            _cerrar_libro(tipo_libro, libro)
            libro = None

            creados, actualizados, omitidos = ExcelImportService._sincronizar_trabajadores(
                db, metadata_trabajadores
            )
            db.flush()
            if metadata_trabajadores:
                ExcelImportService._recalcular_trabajadores(
                    db, list(metadata_trabajadores.keys()), referencia
                )

            dispositivo.ultimo_sync = datetime.utcnow()
            db.commit()

            duracion = round(time.time() - start_time, 2)
            mensaje = (
                f"Importación Excel finalizada en {duracion}s. "
                f"Hojas: {', '.join(hojas_procesadas)}. "
                f"Leídos: {total_leidos}, Nuevos: {nuevos_registros}, "
                f"Duplicados: {duplicados_omitidos}, "
                f"Sospechosas: {fechas_sospechosas}, "
                f"Trabajadores creados: {creados}, actualizados: {actualizados}, "
                f"omitidos: {omitidos}, Errores: {errores_count}"
            )

            ejecucion.estado = "completado"
            ejecucion.total_leidos = total_leidos
            ejecucion.nuevos_registros = nuevos_registros
            ejecucion.duplicados_omitidos = duplicados_omitidos
            ejecucion.fechas_sospechosas_detectadas = fechas_sospechosas
            ejecucion.errores = errores_count
            ejecucion.mensaje_detalle = mensaje
            ejecucion.finalizado_el = datetime.utcnow()
            db.commit()

            return {
                "ejecucion_id": ejecucion.id,
                "estado": "completado",
                "archivo": nombre_archivo,
                "hojas_procesadas": hojas_procesadas,
                "total_leidos": total_leidos,
                "nuevos_registros": nuevos_registros,
                "duplicados_omitidos": duplicados_omitidos,
                "fechas_sospechosas_detectadas": fechas_sospechosas,
                "trabajadores_creados": creados,
                "trabajadores_actualizados": actualizados,
                "trabajadores_omitidos": omitidos,
                "errores": errores_count,
                "mensaje_detalle": mensaje,
                "tiempo_segundos": duracion,
            }

        except Exception as exc:  # noqa: BLE001
            _cerrar_libro(tipo_libro, libro)
            db.rollback()
            duracion = round(time.time() - start_time, 2)
            try:
                fallida = (
                    db.query(EjecucionSincronizacion)
                    .filter(EjecucionSincronizacion.id == ejecucion_id)
                    .first()
                )
                if fallida is None:
                    fallida = EjecucionSincronizacion(
                        id=ejecucion_id,
                        origen="excel_import",
                        dispositivo_id=dispositivo.id,
                        archivo_nombre=nombre_archivo,
                        iniciado_el=datetime.utcnow(),
                    )
                    db.add(fallida)
                fallida.estado = "fallido"
                fallida.errores = errores_count
                fallida.mensaje_detalle = (
                    f"Error durante la importación Excel: {str(exc)}"
                )
                fallida.finalizado_el = datetime.utcnow()
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()
            raise

    @staticmethod
    def _sincronizar_trabajadores(
        db: Session,
        metadata: Dict[str, Dict[str, Optional[str]]],
    ) -> Tuple[int, int, int]:
        if not metadata:
            return 0, 0, 0

        existentes = {t.user_id: t for t in db.query(Trabajador).all()}
        creados = 0
        actualizados = 0
        omitidos = 0

        for user_id, datos in metadata.items():
            trabajador = existentes.get(user_id)
            if trabajador is None:
                trabajador = Trabajador(
                    user_id=user_id,
                    nombre=datos.get("nombre"),
                    departamento=datos.get("departamento"),
                    activo=True,
                    total_marcaciones=0,
                )
                db.add(trabajador)
                existentes[user_id] = trabajador
                creados += 1
                continue

            hubo_cambios = False
            nombre_actual = (trabajador.nombre or "").strip() or None
            if nombre_actual is not None and _limpiar_nombre(nombre_actual, user_id) is None:
                trabajador.nombre = None
                nombre_actual = None
                hubo_cambios = True

            nombre_nuevo = datos.get("nombre")
            if nombre_nuevo is not None and nombre_nuevo != nombre_actual:
                trabajador.nombre = nombre_nuevo
                hubo_cambios = True

            dept_actual = _limpiar_departamento(trabajador.departamento)
            if (trabajador.departamento or None) != dept_actual:
                trabajador.departamento = dept_actual
                hubo_cambios = True
            dept_nuevo = datos.get("departamento")
            if dept_nuevo is not None and dept_nuevo != dept_actual:
                trabajador.departamento = dept_nuevo
                hubo_cambios = True

            if hubo_cambios:
                actualizados += 1
            else:
                omitidos += 1

        return creados, actualizados, omitidos

    @staticmethod
    def _recalcular_trabajadores(
        db: Session,
        user_ids: Sequence[str],
        referencia: datetime,
    ) -> None:
        limite = limite_futuro(referencia)
        condicion_valida = and_(
            Marcacion.fecha_sospechosa.is_(False),
            Marcacion.timestamp <= limite,
        )
        minimo_valido = func.min(
            case((condicion_valida, Marcacion.timestamp), else_=None)
        )
        maximo_valido = func.max(
            case((condicion_valida, Marcacion.timestamp), else_=None)
        )

        for chunk in _fragmentos(user_ids, 400):
            resumen_filas = (
                db.query(
                    Marcacion.user_id,
                    func.count(Marcacion.id),
                    minimo_valido,
                    maximo_valido,
                )
                .filter(Marcacion.user_id.in_(chunk))
                .group_by(Marcacion.user_id)
                .all()
            )
            resumen = {
                uid: (total, minimo, maximo)
                for uid, total, minimo, maximo in resumen_filas
            }
            trabajadores = {
                t.user_id: t
                for t in db.query(Trabajador)
                .filter(Trabajador.user_id.in_(chunk))
                .all()
            }
            for uid in chunk:
                trabajador = trabajadores.get(uid)
                if trabajador is None:
                    continue
                total, minimo, maximo = resumen.get(uid, (0, None, None))
                trabajador.total_marcaciones = int(total or 0)
                trabajador.primer_registro = minimo
                trabajador.ultimo_registro = maximo
