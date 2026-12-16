<template>
  <header class="bg-white border-b border-slate-200 sticky top-0 z-30 px-3 sm:px-6 py-2.5 sm:py-3.5 flex items-center justify-between gap-2 shadow-xs">
    <!-- Menú (móvil) + Breadcrumb / Título de Sección -->
    <div class="flex items-center gap-2 min-w-0">
      <button
        @click="$emit('toggle-sidebar')"
        class="lg:hidden shrink-0 p-2 -ml-1 rounded-lg text-slate-600 hover:bg-slate-100 transition-colors"
        aria-label="Abrir menú"
      >
        <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16"></path>
        </svg>
      </button>

      <div class="flex items-center text-slate-500 text-sm min-w-0">
        <span class="hidden sm:inline font-medium text-slate-400">Sistema</span>
        <span class="hidden sm:inline mx-2 text-slate-300">/</span>
        <span class="font-semibold text-slate-800 truncate">{{ currentRouteName }}</span>
      </div>
    </div>

    <!-- Acciones y Estado del Dispositivo -->
    <div class="flex items-center space-x-1 sm:space-x-3 shrink-0">
      <!-- Indicador real del K20 (no se pone verde solo por la IP) -->
      <div
        class="hidden xl:flex items-center space-x-2 px-3 py-1.5 rounded-full border text-xs"
        :class="estadoClase"
      >
        <span class="relative flex h-2 w-2">
          <span class="relative inline-flex rounded-full h-2 w-2" :class="puntoClase"></span>
        </span>
        <span class="font-medium">{{ estadoTexto }}</span>
        <span class="font-mono text-[10px] opacity-70">4370</span>
      </div>

      <!-- Reloj en tiempo real -->
      <div class="hidden md:flex items-center space-x-1.5 text-xs text-slate-500 font-mono bg-slate-50 px-2.5 py-1.5 rounded border border-slate-200">
        <span>{{ liveTime }}</span>
      </div>

      <!-- Boton Sincronizar CSV (existente) -->
      <button
        @click="$emit('open-import-modal')"
        class="inline-flex items-center p-2 sm:px-3.5 sm:py-1.5 border border-transparent text-xs font-semibold rounded-lg shadow-xs text-white bg-blue-600 hover:bg-blue-700 transition-colors focus:outline-hidden focus:ring-2 focus:ring-offset-2 focus:ring-blue-500 cursor-pointer"
        title="Sincronizar archivo CSV"
      >
        <svg class="w-4 h-4 sm:w-3.5 sm:h-3.5 sm:mr-1.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12"></path>
        </svg>
        <span class="hidden sm:inline">Sincronizar CSV</span>
      </button>

      <!-- Boton Sincronizar con K20 (Fase 2) -->
      <button
        @click="$emit('open-sync-modal')"
        class="inline-flex items-center p-2 sm:px-3.5 sm:py-1.5 border border-slate-300 text-xs font-semibold rounded-lg text-slate-700 bg-white hover:bg-slate-50 transition-colors cursor-pointer"
        title="Sincronizar con el reloj K20"
      >
        <svg class="w-4 h-4 sm:w-3.5 sm:h-3.5 sm:mr-1.5 text-slate-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"></path>
        </svg>
        <span class="hidden sm:inline">Sincronizar con K20</span>
      </button>

      <!-- Cerrar sesion -->
      <button
        @click="$emit('logout')"
        class="inline-flex items-center gap-1.5 shrink-0 p-2 sm:px-2.5 sm:py-1.5 rounded-lg text-xs font-medium text-slate-500 hover:text-rose-600 hover:bg-rose-50 transition-colors cursor-pointer"
        title="Cerrar sesión"
      >
        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"></path>
        </svg>
        <span class="hidden sm:inline">Salir</span>
      </button>
    </div>
  </header>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../services/api'
import { formatHoraActual } from '../../utils/datetime'

defineEmits(['open-import-modal', 'open-sync-modal', 'logout', 'toggle-sidebar'])

const route = useRoute()
const currentRouteName = computed(() => route.meta.title || route.name || 'Dashboard')

const liveTime = ref('')
let timer = null
let estadoTimer = null

const estadoConexion = ref('configurado') // configurado | comprobada | sin_conexion | error_api
const ultimoError = ref(null)

const estadoClase = computed(() => {
  if (estadoConexion.value === 'comprobada') return 'bg-emerald-50 border-emerald-200 text-emerald-800'
  if (estadoConexion.value === 'sin_conexion') return 'bg-rose-50 border-rose-200 text-rose-800'
  if (estadoConexion.value === 'error_api') return 'bg-amber-50 border-amber-200 text-amber-800'
  return 'bg-slate-100 border-slate-200 text-slate-700'
})

const puntoClase = computed(() => {
  if (estadoConexion.value === 'comprobada') return 'bg-emerald-500'
  if (estadoConexion.value === 'sin_conexion') return 'bg-rose-500'
  if (estadoConexion.value === 'error_api') return 'bg-amber-500'
  return 'bg-slate-400'
})

const estadoTexto = computed(() => {
  if (estadoConexion.value === 'comprobada') return 'K20: Conexión comprobada'
  if (estadoConexion.value === 'sin_conexion') return 'K20: Sin conexión'
  if (estadoConexion.value === 'error_api') return 'K20: Estado no disponible'
  return 'K20: Configurado'
})

async function refrescarEstado() {
  try {
    const res = await api.getK20Status()
    estadoConexion.value = res.data.estado || (res.data.conectado ? 'comprobada' : 'configurado')
    ultimoError.value = res.data.detalles?.ultimo_error || null
  } catch (e) {
    // Un fallo del servidor (500) o de sesión NO significa que el reloj esté
    // desconectado: se muestra un estado aparte y se conserva el último dato.
    estadoConexion.value = 'error_api'
    ultimoError.value = e?.response?.data?.detail || 'No se pudo consultar el estado del K20'
  }
}

function updateTime() {
  liveTime.value = formatHoraActual(new Date())
}

onMounted(() => {
  updateTime()
  timer = setInterval(updateTime, 1000)
  refrescarEstado()
  estadoTimer = setInterval(refrescarEstado, 30000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
  if (estadoTimer) clearInterval(estadoTimer)
})
</script>
