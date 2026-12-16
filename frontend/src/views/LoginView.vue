<template>
  <div class="min-h-screen flex items-center justify-center bg-slate-50 px-4">
    <div class="w-full max-w-md bg-white rounded-2xl border border-slate-200/80 shadow-xs p-8">
      <div class="text-center mb-6">
        <h1 class="text-xl font-bold text-slate-900 tracking-tight">Asistencia K20</h1>
        <p class="text-xs text-slate-500 mt-1">
          Inicia sesión para consultar marcaciones y ejecutar sincronizaciones.
        </p>
      </div>

      <form @submit.prevent="submit" class="space-y-4">
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">Usuario</label>
          <input
            v-model="usuario"
            type="text"
            autocomplete="username"
            class="w-full text-sm px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:outline-hidden"
            required
          />
        </div>

        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">Contraseña</label>
          <div class="relative">
            <input
              v-model="password"
              :type="verPassword ? 'text' : 'password'"
              autocomplete="current-password"
              class="w-full text-sm px-3 py-2 pr-10 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:outline-hidden"
              required
            />
            <button
              type="button"
              @click="verPassword = !verPassword"
              class="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded text-slate-400 hover:text-slate-600 transition-colors"
              :aria-label="verPassword ? 'Ocultar contraseña' : 'Ver contraseña'"
              :title="verPassword ? 'Ocultar contraseña' : 'Ver contraseña'"
            >
              <svg v-if="!verPassword" class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"></path>
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"></path>
              </svg>
              <svg v-else class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21"></path>
              </svg>
            </button>
          </div>
        </div>

        <p v-if="error" class="text-xs text-rose-600 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
          {{ error }}
        </p>

        <button
          type="submit"
          :disabled="loading"
          class="w-full px-4 py-2 text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-xs transition-colors disabled:opacity-50"
        >
          <span v-if="!loading">Ingresar</span>
          <span v-else>Ingresando...</span>
        </button>
      </form>

      <p class="text-[11px] text-slate-400 mt-6 text-center">
        Acceso protegido. Las credenciales se configuran en el servidor (.env).
      </p>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { api, setToken, setUsuario, INACTIVIDAD_MINUTOS } from '../services/api'

const router = useRouter()
const route = useRoute()

const usuario = ref('')
const password = ref('')
const verPassword = ref(false)
const loading = ref(false)
const error = ref(
  route.query.inactividad
    ? `Tu sesión se cerró tras ${INACTIVIDAD_MINUTOS} minutos sin actividad. Inicia sesión nuevamente.`
    : (route.query.expirada ? 'Tu sesión expiró. Inicia sesión nuevamente.' : '')
)

async function submit() {
  loading.value = true
  error.value = ''
  try {
    const res = await api.login(usuario.value, password.value)
    setToken(res.data.access_token, res.data.expira_en_minutos)
    setUsuario(res.data.usuario || usuario.value)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    router.push(redirect)
  } catch (err) {
    error.value = err.response?.data?.detail || 'No se pudo iniciar sesión.'
  } finally {
    loading.value = false
  }
}
</script>
