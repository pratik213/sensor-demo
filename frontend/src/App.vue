<script setup>
import { ref, computed, onUnmounted } from 'vue'
import { Line } from 'vue-chartjs'
import {
  Chart as ChartJS,
  LineElement,
  PointElement,
  LinearScale,
  CategoryScale,
  Title,
  Tooltip,
} from 'chart.js'

// Chart.js only includes the pieces we register, which keeps the bundle small.
ChartJS.register(LineElement, PointElement, LinearScale, CategoryScale, Title, Tooltip)

// Set VITE_API_URL at build time (Render does this); falls back to the local API.
const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const REFRESH_MS = 10000
const POINTS = 30

const deviceId = ref('')
const activeDevice = ref('') // the device we last fetched; auto-refresh uses this
const readings = ref([]) // newest first, as the API returns them
const loading = ref(false)
const error = ref('')
const searched = ref(false)

async function fetchReadings(id, { silent = false } = {}) {
  if (!silent) loading.value = true
  error.value = ''
  try {
    const res = await fetch(
      `${API_URL}/readings/${encodeURIComponent(id)}?limit=${POINTS}`,
    )
    if (!res.ok) throw new Error(`API returned ${res.status}`)
    readings.value = await res.json()
    searched.value = true
  } catch (e) {
    error.value = `Could not load readings: ${e.message}`
    readings.value = []
  } finally {
    loading.value = false
  }
}

// Called by the Get readings button / Enter key: pick a device and load it.
function loadReadings() {
  const id = deviceId.value.trim()
  if (!id) return
  activeDevice.value = id
  fetchReadings(id)
}

// Called by the Refresh button: reload the device we are already showing.
function refresh() {
  if (activeDevice.value) fetchReadings(activeDevice.value)
}

// Auto-refresh every 10 seconds, silently, once a device has been chosen.
const timer = setInterval(() => {
  if (activeDevice.value) fetchReadings(activeDevice.value, { silent: true })
}, REFRESH_MS)
onUnmounted(() => clearInterval(timer))

// The API sends newest first; a time chart reads left-to-right, oldest first.
const chartData = computed(() => {
  const oldestFirst = [...readings.value].reverse()
  return {
    labels: oldestFirst.map((r) => new Date(r.ts).toLocaleTimeString()),
    datasets: [
      {
        label: 'Moisture (%)',
        data: oldestFirst.map((r) => r.moisture),
        borderColor: '#2e7d32',
        backgroundColor: '#2e7d32',
        tension: 0.25,
      },
    ],
  }
})

const chartOptions = {
  responsive: true,
  animation: false, // no re-animation on every 10s refresh
  scales: {
    x: { title: { display: true, text: 'Time' } },
    y: { min: 0, max: 50, title: { display: true, text: 'Moisture (%)' } },
  },
}
</script>

<template>
  <main>
    <h1>Sensor Readings</h1>

    <form @submit.prevent="loadReadings">
      <input v-model="deviceId" list="devices" placeholder="Device ID, e.g. paddock-1" />
      <datalist id="devices">
        <option value="paddock-1" />
        <option value="paddock-2" />
        <option value="paddock-3" />
      </datalist>
      <button :disabled="loading || !deviceId.trim()">
        {{ loading ? 'Loading...' : 'Get readings' }}
      </button>
      <button type="button" :disabled="loading || !activeDevice" @click="refresh">
        Refresh
      </button>
    </form>

    <p v-if="error" class="error">{{ error }}</p>

    <template v-if="readings.length">
      <p class="hint">
        Showing <strong>{{ activeDevice }}</strong> — updates every 10 seconds.
      </p>

      <Line :data="chartData" :options="chartOptions" />

      <table>
        <thead>
          <tr><th>Time</th><th>Moisture</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in readings" :key="r.ts">
            <td>{{ new Date(r.ts).toLocaleString() }}</td>
            <td>{{ r.moisture }}</td>
          </tr>
        </tbody>
      </table>
    </template>
    <p v-else-if="searched && !error">No readings found for this device.</p>
  </main>
</template>

<style>
body { font-family: system-ui, sans-serif; margin: 2rem; }
main { max-width: 720px; }
form { display: flex; gap: 0.5rem; margin-bottom: 1rem; }
input { flex: 1; padding: 0.4rem; }
table { border-collapse: collapse; width: 100%; margin-top: 1.5rem; }
th, td { border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; }
.error { color: #b00020; }
.hint { color: #555; }
</style>
