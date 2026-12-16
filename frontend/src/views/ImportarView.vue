<template>
  <div class="space-y-6">
    <!-- Header de la sección -->
    <div class="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs">
      <h2 class="text-xl font-bold text-slate-900 tracking-tight">Importar Base de Datos desde Excel</h2>
      <p class="text-xs text-slate-500 mt-1">
        Sube el Excel exportado de la base anterior y la información se importará automáticamente
        a MySQL: marcaciones, trabajadores, nombres y departamentos.
      </p>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <!-- Zona de carga -->
      <div class="lg:col-span-2 bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs space-y-4 flex flex-col">
        <div
          class="border-2 border-dashed rounded-2xl p-8 sm:p-10 text-center transition-colors cursor-pointer select-none flex-1 flex flex-col items-center justify-center"
          :class="[
            arrastrando ? 'border-blue-500 bg-blue-50/70' : 'border-slate-300 bg-slate-50/60 hover:border-blue-400 hover:bg-blue-50/30',
            importando ? 'cursor-wait opacity-90' : '',
          ]"
          role="button"
          tabindex="0"
          :aria-disabled="importando"
          @click="seleccionarArchivo"
          @keydown.enter.prevent="seleccionarArchivo"
          @keydown.space.prevent="seleccionarArchivo"
          @dragover.prevent="onDragOver"
          @dragleave.prevent="arrastrando = false"
          @drop.prevent="onDrop"
        >
          <input
            ref="fileInput"
            type="file"
            accept=".xlsx,.xlsm,.xls"
            class="hidden"
            @click.stop
            @change="onFileSelected"
          />

          <!-- Spinner mientras importa -->
          <template v-if="importando">
            <svg class="animate-spin w-10 h-10 text-blue-600 mx-auto" fill="none" viewBox="0 0 24 24">
              <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
              <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"></path>
            </svg>
            <h3 class="text-sm font-semibold text-slate-800 mt-4">
              {{ progreso > 0 && progreso < 100 ? `Subiendo Excel... ${progreso}%` : 'Procesando archivo en el servidor...' }}
            </h3>
            <p class="text-xs text-slate-500 mt-1">
              Estamos leyendo las hojas y cargando los registros. No cierres esta pestaña.
            </p>
            <div v-if="progreso > 0 && progreso < 100" class="w-full max-w-sm mx-auto mt-4 h-2 bg-slate-200 rounded-full overflow-hidden">
              <div class="h-2 bg-blue-600 rounded-full transition-all duration-200" :style="{ width: `${progreso}%` }"></div>
            </div>
          </template>

          <!-- Estado inicial o listo para otro archivo -->
          <template v-else>
            <div class="w-14 h-14 rounded-2xl bg-blue-50 text-blue-600 flex items-center justify-center mx-auto">
              <svg class="w-7 h-7" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path>
              </svg>
            </div>
            <h3 class="text-sm font-semibold text-slate-800 mt-4">
              Arrastra tu Excel aquí o selecciónalo
            </h3>
            <p class="text-xs text-slate-500 mt-1">
              La importación inicia automáticamente al elegir el archivo.
            </p>
            <span
              class="mt-4 inline-flex items-center px-4 py-2 rounded-lg text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 shadow-xs transition-colors"
            >
              <svg class="w-4 h-4 mr-1.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12"></path>
              </svg>
              Seleccionar Excel
            </span>
            <p class="text-[11px] text-slate-400 mt-3">
              Formatos: .xlsx, .xlsm y .xls · Máximo 50 MB
            </p>
          </template>
        </div>

        <div v-if="nombreArchivo" class="flex items-center justify-between gap-3 bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs">
          <div class="flex items-center min-w-0">
            <svg class="w-4 h-4 text-emerald-600 mr-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path>
            </svg>
            <span class="font-mono text-slate-700 truncate">{{ nombreArchivo }}</span>
          </div>
          <span v-if="!importando" class="text-[11px] text-slate-400 shrink-0">Archivo procesado</span>
        </div>

        <!-- Error de importación -->
        <div v-if="errorMsg" class="bg-rose-50 border border-rose-200 rounded-xl p-4 text-xs text-rose-800 space-y-1.5">
          <p class="font-semibold flex items-center">
            <svg class="w-4 h-4 mr-1.5 text-rose-600 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"></path>
            </svg>
            No se pudo importar el Excel
          </p>
          <p class="text-rose-700 break-words">{{ errorMsg }}</p>
        </div>
      </div>

      <!-- Ayuda de formato -->
      <div class="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs space-y-4">
        <div>
          <h3 class="text-sm font-bold text-slate-900">¿Qué reconoce automáticamente?</h3>
          <p class="text-xs text-slate-500 mt-1">
            No necesitas renombrar hojas ni columnas si usas nombres habituales.
          </p>
        </div>

        <div class="space-y-2.5 text-xs">
          <div class="p-3 rounded-xl bg-blue-50/70 border border-blue-100">
            <p class="font-semibold text-blue-900">Hoja de marcaciones</p>
            <p class="text-blue-800/80 mt-1 leading-relaxed">
              Requiere <code class="font-mono">ID Trabajador / user_id / AC No.</code> y
              <code class="font-mono">Fecha y Hora / timestamp</code>. También lee
              <code class="font-mono">Status</code>, <code class="font-mono">Punch</code>,
              <code class="font-mono">UID</code>, nombre, departamento y fecha sospechosa.
            </p>
          </div>
          <div class="p-3 rounded-xl bg-indigo-50/70 border border-indigo-100">
            <p class="font-semibold text-indigo-900">Hoja de trabajadores</p>
            <p class="text-indigo-800/80 mt-1 leading-relaxed">
              Reconoce <code class="font-mono">ID Trabajador / Código / AC No.</code>,
              <code class="font-mono">Nombre / Name</code> y
              <code class="font-mono">Departamento / Department</code>.
            </p>
          </div>
          <div class="p-3 rounded-xl bg-emerald-50/70 border border-emerald-100">
            <p class="font-semibold text-emerald-900">Varias hojas en un solo libro</p>
            <p class="text-emerald-800/80 mt-1 leading-relaxed">
              Puedes subir un libro con las marcaciones y el padrón de trabajadores en hojas separadas.
            </p>
          </div>
        </div>

        <div class="pt-3 border-t border-slate-100 text-[11px] text-slate-500 space-y-1.5">
          <p class="flex items-start">
            <span class="text-emerald-600 mr-1.5">✓</span>
            <span><strong class="text-slate-700">Idempotente:</strong> si vuelves a subir el mismo Excel no se duplican registros.</span>
          </p>
          <p class="flex items-start">
            <span class="text-emerald-600 mr-1.5">✓</span>
            <span><strong class="text-slate-700">Fechas históricas:</strong> las fechas futuras se conservan y marcan como sospechosas para auditoría.</span>
          </p>
          <p class="flex items-start">
            <span class="text-emerald-600 mr-1.5">✓</span>
            <span>El archivo se procesa en memoria y no queda guardado en el servidor.</span>
          </p>
        </div>
      </div>
    </div>

    <!-- Resultado de la importación -->
    <div v-if="resultado" class="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs space-y-5">
      <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 border-b border-slate-100">
        <div class="flex items-center space-x-3">
          <div class="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
            <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path>
            </svg>
          </div>
          <div>
            <h3 class="text-sm font-bold text-slate-900">Importación completada</h3>
            <p class="text-xs text-slate-500 mt-0.5">
              <span class="font-mono">{{ resultado.archivo }}</span> · Tiempo: {{ resultado.tiempo_segundos }}s
            </p>
          </div>
        </div>
        <button
          type="button"
          @click="seleccionarArchivo"
          class="inline-flex items-center justify-center px-3.5 py-2 border border-slate-300 rounded-lg text-xs font-semibold text-slate-700 bg-white hover:bg-slate-50 transition-colors cursor-pointer"
        >
          Importar otro Excel
        </button>
      </div>

      <!-- Métricas principales -->
      <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div class="rounded-xl border border-slate-200/80 p-4 bg-slate-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Leídos</p>
          <p class="text-xl font-bold font-mono text-slate-900 mt-1">{{ formatNumber(resultado.total_leidos) }}</p>
        </div>
        <div class="rounded-xl border border-emerald-200/70 p-4 bg-emerald-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-emerald-700">Nuevos</p>
          <p class="text-xl font-bold font-mono text-emerald-800 mt-1">{{ formatNumber(resultado.nuevos_registros) }}</p>
        </div>
        <div class="rounded-xl border border-slate-200/80 p-4 bg-slate-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Duplicados omitidos</p>
          <p class="text-xl font-bold font-mono text-slate-900 mt-1">{{ formatNumber(resultado.duplicados_omitidos) }}</p>
        </div>
        <div class="rounded-xl border border-amber-200/70 p-4 bg-amber-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-amber-700">Fechas sospechosas</p>
          <p class="text-xl font-bold font-mono text-amber-800 mt-1">{{ formatNumber(resultado.fechas_sospechosas_detectadas) }}</p>
        </div>
      </div>

      <!-- Trabajadores y errores -->
      <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div class="rounded-xl border border-slate-200/80 p-3.5 bg-slate-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-tight">Trabajadores creados</p>
          <p class="text-lg font-bold font-mono text-slate-900 mt-1">{{ formatNumber(resultado.trabajadores_creados) }}</p>
        </div>
        <div class="rounded-xl border border-slate-200/80 p-3.5 bg-slate-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-tight">Trabajadores actualizados</p>
          <p class="text-lg font-bold font-mono text-slate-900 mt-1">{{ formatNumber(resultado.trabajadores_actualizados) }}</p>
        </div>
        <div class="rounded-xl border border-slate-200/80 p-3.5 bg-slate-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-tight">Filas con error</p>
          <p class="text-lg font-bold font-mono mt-1" :class="resultado.errores > 0 ? 'text-amber-700' : 'text-slate-900'">{{ formatNumber(resultado.errores) }}</p>
        </div>
        <div class="rounded-xl border border-slate-200/80 p-3.5 bg-slate-50/40">
          <p class="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-tight">Trabajadores sin cambios</p>
          <p class="text-lg font-bold font-mono text-slate-900 mt-1">{{ formatNumber(resultado.trabajadores_omitidos) }}</p>
        </div>
      </div>

      <!-- Hojas procesadas -->
      <div v-if="resultado.hojas_procesadas?.length" class="space-y-2">
        <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Hojas procesadas</p>
        <div class="flex flex-wrap gap-2">
          <span
            v-for="hoja in resultado.hojas_procesadas"
            :key="hoja"
            class="inline-flex items-center px-2.5 py-1 rounded-md text-[11px] font-mono bg-slate-100 text-slate-700 border border-slate-200"
          >
            {{ hoja }}
          </span>
        </div>
      </div>

      <div v-if="resultado.mensaje_detalle" class="bg-slate-50 border border-slate-200 rounded-xl p-3.5 text-[11px] text-slate-600 leading-relaxed">
        {{ resultado.mensaje_detalle }}
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, inject } from 'vue'
import { api } from '../services/api'

const showToast = inject('showToast', (type, title, message) => {
  console.log(`[${type}] ${title}: ${message}`)
})

const fileInput = ref(null)
const arrastrando = ref(false)
const importando = ref(false)
const progreso = ref(0)
const nombreArchivo = ref('')
const resultado = ref(null)
const errorMsg = ref('')

const MAX_BYTES = 50 * 1024 * 1024
const EXTENSIONES_VALIDAS = ['.xlsx', '.xlsm', '.xls']

function seleccionarArchivo() {
  if (importando.value) return
  fileInput.value?.click()
}

function onDragOver(event) {
  if (importando.value) return
  if (event.dataTransfer?.items?.length) {
    arrastrando.value = true
  }
}

function onDrop(event) {
  arrastrando.value = false
  if (importando.value) return
  const archivo = event.dataTransfer?.files?.[0]
  if (archivo) procesarArchivo(archivo)
}

function onFileSelected(event) {
  const archivo = event.target.files?.[0]
  // Permite volver a seleccionar el mismo archivo más tarde.
  event.target.value = ''
  if (archivo) procesarArchivo(archivo)
}

async function procesarArchivo(archivo) {
  errorMsg.value = ''
  resultado.value = null
  progreso.value = 0
  nombreArchivo.value = archivo.name || 'archivo.xlsx'

  const nombre = (archivo.name || '').toLowerCase()
  const extension = EXTENSIONES_VALIDAS.find((ext) => nombre.endsWith(ext))
  if (!extension) {
    errorMsg.value = 'Formato no soportado. Selecciona un archivo .xlsx, .xlsm o .xls.'
    showToast('error', 'Archivo no válido', errorMsg.value)
    return
  }
  if (archivo.size > MAX_BYTES) {
    errorMsg.value = 'El archivo supera el límite de 50 MB.'
    showToast('error', 'Archivo demasiado grande', errorMsg.value)
    return
  }

  importando.value = true
  try {
    const res = await api.importarExcel(archivo, (evento) => {
      if (evento.total) {
        progreso.value = Math.min(100, Math.round((evento.loaded / evento.total) * 100))
      }
    })
    progreso.value = 100
    resultado.value = res.data
    showToast(
      'success',
      'Excel importado',
      `Nuevos: ${res.data.nuevos_registros} | Duplicados: ${res.data.duplicados_omitidos} | Sospechosas: ${res.data.fechas_sospechosas_detectadas} | Trabajadores creados: ${res.data.trabajadores_creados}`
    )
    window.dispatchEvent(new CustomEvent('records-imported'))
  } catch (err) {
    errorMsg.value =
      err.response?.data?.detail ||
      (err.code === 'ECONNABORTED'
        ? 'La importación tardó demasiado. Intenta nuevamente.'
        : err.message) ||
      'No se pudo importar el archivo Excel.'
    showToast('error', 'Error al importar Excel', errorMsg.value)
  } finally {
    importando.value = false
  }
}

function formatNumber(num) {
  if (num === null || num === undefined) return '0'
  return new Intl.NumberFormat('es-PE').format(num)
}
</script>
