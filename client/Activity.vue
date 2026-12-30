<script setup lang="ts">
import VSelect from './VSelect.vue'
import { t, locale } from './i18n'

import { computed, ref } from 'vue'
import { ChartSpline } from '@lucide/vue'
import type { Session } from '../shared/types'
const props = defineProps<{ sessions: Session[] }>()
const days = ref(14),
  hover = ref<number>()
const data = computed(() =>
  Array.from({ length: days.value }, (_, i) => {
    const d = new Date()
    d.setHours(0, 0, 0, 0)
    d.setDate(d.getDate() + i - days.value + 1)
    const end = new Date(d)
    end.setDate(d.getDate() + 1)
    return {
      label: d
        .toLocaleDateString(locale.value, { day: '2-digit', month: 'short' })
        .replace(' de ', ' ')
        .replace('.', ''),
      value: props.sessions.filter((s) => s.created >= +d && s.created < +end).length,
    }
  }),
)
const total = computed(() => data.value.reduce((n, d) => n + d.value, 0))
const step = computed(() => Math.max(1, Math.ceil(Math.max(...data.value.map((d) => d.value)) / 4)))
const points = computed(() =>
  data.value.map((d, i) => ({
    x: (i * 600) / (days.value - 1),
    y: 152 - (148 * d.value) / (4 * step.value),
  })),
)
const path = computed(() =>
  points.value
    .map(({ x, y }, i) => {
      if (!i) return 'M0 ' + y
      const prev = points.value[i - 1],
        dx = (x - prev.x) * 0.42
      return 'C' + (prev.x + dx) + ' ' + prev.y + ' ' + (x - dx) + ' ' + y + ' ' + x + ' ' + y
    })
    .join(' '),
)
function move(e: PointerEvent) {
  const r = (e.currentTarget as Element).getBoundingClientRect()
  hover.value = Math.max(
    0,
    Math.min(days.value - 1, Math.round(((e.clientX - r.left) / r.width) * (days.value - 1))),
  )
}
</script>
<template>
  <section class="card activity">
    <div class="between">
      <h2><ChartSpline />{{ t('Atividade') }}</h2>
      <label
        ><VSelect :aria-label="t('Período')" v-model="days" @change="hover = undefined">
          <option v-for="n in [7, 14, 30]" :value="n">{{ t('Últimos') }} {{ n }} {{ t('dias') }}</option></VSelect
        ></label>
    </div>
    <div class="metric">
      <strong>{{ total }}</strong> {{ t('conversas criadas') }}
    </div>
    <div class="plot" @pointermove="move" @pointerleave="hover = undefined">
      <div class="gridline" v-for="i in 5" :style="{ top: ((4 + (i - 1) * 37) / 156) * 100 + '%' }">
        <span>{{ (5 - i) * step }}</span>
      </div>
      <svg
        viewBox="0 0 600 156"
        preserveAspectRatio="none"
        role="img"
        :aria-label="data.map((d) => d.label + ': ' + d.value).join(', ')"
      >
        <defs>
          <linearGradient id="fill" x2="0" y2="1">
            <stop stop-color="#7855fc" stop-opacity=".26" />
            <stop offset="1" stop-color="#7855fc" stop-opacity=".02" />
          </linearGradient>
        </defs>
        <path :d="path + ' L600 152 H0 Z'" fill="url(#fill)" />
        <path
          :d="path"
          stroke="#7653f5"
          stroke-width="2.7"
          stroke-linecap="round"
          fill="none"
          vector-effect="non-scaling-stroke"
        />
      </svg>
      <div
        class="marker"
        :style="{
          left: points[hover ?? days - 1].x / 6 + '%',
          top: (points[hover ?? days - 1].y / 156) * 100 + '%',
        }"
      ></div>
      <div
        v-if="hover !== undefined"
        class="tooltip"
        :style="{ left: Math.min(85, Math.max(15, points[hover].x / 6)) + '%' }"
      >
        {{ data[hover].label }} · {{ data[hover].value }} {{ t('conversas') }}
      </div>
      <div class="axis">
        <span v-for="i in 6">{{ data[Math.round(((days - 1) * (i - 1)) / 5)].label }}</span>
      </div>
    </div>
  </section>
</template>
