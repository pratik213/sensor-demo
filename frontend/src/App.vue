<script setup>
import { ref } from 'vue'

const API_URL = 'http://localhost:8000'

const deviceId = ref('')
const readings = ref([])
const loading = ref(false)
const error = ref('')
const searched = ref(false)

async function loadReadings() {
  const id = deviceId.value.trim()
  if (!id) return

  loading.value = true
  error.value = ''
  try {
    const res = await fetch(`${API_URL}/readings/${encodeURIComponent(id)}`)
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
</script>

<template>
  <main>
    <h1>Sensor Readings</h1>

    <form @submit.prevent="loadReadings">
      <input v-model="deviceId" placeholder="Device ID, e.g. sensor-1" />
      <button :disabled="loading || !deviceId.trim()">
        {{ loading ? 'Loading...' : 'Get readings' }}
      </button>
    </form>

    <p v-if="error" class="error">{{ error }}</p>

    <table v-if="readings.length">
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
    <p v-else-if="searched && !error">No readings found for this device.</p>
  </main>
</template>

<style>
body { font-family: system-ui, sans-serif; margin: 2rem; }
main { max-width: 480px; }
form { display: flex; gap: 0.5rem; margin-bottom: 1rem; }
input { flex: 1; padding: 0.4rem; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; }
.error { color: #b00020; }
</style>
