/**
 * Utilidades centrales de fecha/hora del sistema.
 *
 * El backend trabaja con dos tipos de marcas:
 *  - Marcaciones: hora local de Perú. Ahora la API las envía con offset
 *    `-05:00`, pero también aceptamos cadenas naive por compatibilidad.
 *  - Campos de control (sincronización, última conexión): UTC con `+00:00`.
 *
 * Todas las fechas se muestran en la zona oficial `America/Lima`, sin depender
 * de la zona horaria configurada en el equipo del usuario. Así se evitan
 * desfases de horas/días y los `toISOString()` que cambiaban el día en Perú.
 */

export const ZONA_HORARIA = 'America/Lima'
const OFFSET_PERU = '-05:00' // Perú no tiene horario de verano

function dosDigitos(valor) {
  return String(valor).padStart(2, '0')
}

/**
 * Convierte un valor de la API a Date interpretando correctamente su zona.
 * Devuelve null si el valor está vacío o es una fecha inválida.
 */
export function parseFecha(valor) {
  if (valor === null || valor === undefined || valor === '') return null
  if (valor instanceof Date) {
    return Number.isNaN(valor.getTime()) ? null : valor
  }

  let texto = String(valor).trim()
  if (!texto) return null

  const tieneZona = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(texto)
  if (!tieneZona) {
    if (/^\d{4}-\d{2}-\d{2}$/.test(texto)) {
      texto = `${texto}T00:00:00${OFFSET_PERU}`
    } else if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(texto)) {
      texto = `${texto.replace(' ', 'T')}${OFFSET_PERU}`
    }
  }

  const fecha = new Date(texto)
  return Number.isNaN(fecha.getTime()) ? null : fecha
}

/**
 * Formatea una fecha/hora en hora de Perú.
 * @param {string|Date} valor
 * @param {boolean} incluirSegundos
 */
export function formatFechaHora(valor, incluirSegundos = true) {
  const fecha = parseFecha(valor)
  if (!fecha) return '-'

  const opciones = {
    timeZone: ZONA_HORARIA,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }
  if (incluirSegundos) opciones.second = '2-digit'
  return fecha.toLocaleString('es-PE', opciones)
}

/** Fecha y hora con segundos (uso general en tablas e historial). */
export function formatDateTime(valor) {
  return formatFechaHora(valor, true)
}

/** Fecha y hora sin segundos (paneles y resúmenes). */
export function formatDate(valor) {
  return formatFechaHora(valor, false)
}

/**
 * Devuelve la fecha calendario en Perú (YYYY-MM-DD) desplazada N días.
 * No usa toISOString() sobre la fecha local para evitar el corrimiento de día.
 */
export function fechaLimaISO(offsetDias = 0) {
  const partes = {}
  new Intl.DateTimeFormat('en-US', {
    timeZone: ZONA_HORARIA,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
    .formatToParts(new Date())
    .forEach((p) => {
      if (p.type !== 'literal') partes[p.type] = p.value
    })

  const fecha = new Date(
    Date.UTC(Number(partes.year), Number(partes.month) - 1, Number(partes.day) + offsetDias)
  )
  return `${fecha.getUTCFullYear()}-${dosDigitos(fecha.getUTCMonth() + 1)}-${dosDigitos(
    fecha.getUTCDate()
  )}`
}

/** Primer día del mes actual en Perú (YYYY-MM-01). */
export function primerDiaMesLima() {
  return `${fechaLimaISO(0).slice(0, 8)}01`
}

/** Reloj en vivo mostrado en la barra superior (hora de Perú). */
export function formatHoraActual(fecha = new Date()) {
  const dia = fecha.toLocaleDateString('es-PE', {
    timeZone: ZONA_HORARIA,
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
  const hora = fecha.toLocaleTimeString('es-PE', {
    timeZone: ZONA_HORARIA,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
  return `${dia} ${hora}`
}
