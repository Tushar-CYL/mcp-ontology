import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import {
  BarChart, GraphChart, HeatmapChart, LineChart, PieChart, RadarChart, SankeyChart, ScatterChart, TreemapChart,
} from 'echarts/charts'
import {
  GridComponent, LegendComponent, RadarComponent, TitleComponent, TooltipComponent, VisualMapComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsCoreOption } from 'echarts/core'
import { cx } from '../utils/cx'

// Only the parts the product uses are registered, so the bundle stays sane.
echarts.use([
  BarChart,
  GraphChart,
  HeatmapChart,
  LineChart,
  PieChart,
  RadarChart,
  SankeyChart,
  ScatterChart,
  TreemapChart,
  GridComponent,
  LegendComponent,
  RadarComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
])

type ChartInstance = ReturnType<typeof echarts.init>
export type ChartOption = EChartsCoreOption
export type ChartEventHandler = (params: unknown) => void

interface EChartProps {
  option: ChartOption
  /** Describes the chart for screen readers and anyone not seeing it. */
  ariaLabel: string
  height?: number | string
  className?: string
  onEvents?: Record<string, ChartEventHandler>
  notMerge?: boolean
  /** Receives the chart instance once ready (e.g. to export a PNG). */
  onReady?: (chart: ChartInstance) => void
}

export function EChart({
  option,
  ariaLabel,
  height = 360,
  className,
  onEvents,
  notMerge = true,
  onReady,
}: EChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<ChartInstance | null>(null)
  const readyRef = useRef(onReady)
  readyRef.current = onReady

  useEffect(() => {
    const element = containerRef.current
    if (!element) return

    const chart = echarts.init(element)
    chartRef.current = chart
    readyRef.current?.(chart)
    const observer = new ResizeObserver(() => chart.resize())
    observer.observe(element)

    return () => {
      observer.disconnect()
      chart.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    chartRef.current?.setOption(option, { notMerge })
  }, [option, notMerge])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart || !onEvents) return
    const entries = Object.entries(onEvents)
    for (const [event, handler] of entries) {
      chart.on(event, handler)
    }
    return () => {
      for (const [event] of entries) {
        chart.off(event)
      }
    }
  }, [onEvents])

  return (
    <div
      ref={containerRef}
      className={cx('echart', className)}
      style={{ height }}
      role="img"
      aria-label={ariaLabel}
    />
  )
}
