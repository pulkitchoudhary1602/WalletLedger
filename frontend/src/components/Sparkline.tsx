import { useEffect, useId, useRef, useState } from 'react'

/** Balance over time, drawn by hand in SVG. `values` are integer paise; only
 * the drawing coordinates are fractional. The drawing is sized to its box, so
 * nothing is stretched. */
export function Sparkline({ values, label, height = 72 }: { values: number[]; label: string; height?: number }) {
  const gradientId = useId()
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(320)

  useEffect(() => {
    const el = box.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(80, Math.round(entry.contentRect.width))))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  if (values.length < 2) return <div ref={box} style={{ height }} />

  let min = values[0]
  let max = values[0]
  for (const v of values) {
    if (v < min) min = v
    if (v > max) max = v
  }
  const span = max - min || 1
  const padX = 5
  const padY = 6
  const points = values.map((v, i) => {
    const x = padX + (i / (values.length - 1)) * (width - padX * 2)
    const y = padY + (1 - (v - min) / span) * (height - padY * 2)
    return [x, y] as const
  })
  const line = points.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ')
  const first = points[0]
  const last = points[points.length - 1]
  const area = `${line} L${last[0].toFixed(1)} ${height} L${first[0].toFixed(1)} ${height} Z`

  return (
    <div ref={box} style={{ height }}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} className="block overflow-visible">
        <defs>
          <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--gold)" stopOpacity="0.2" />
            <stop offset="100%" stopColor="var(--gold)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <line x1={0} x2={width} y1={height - 0.5} y2={height - 0.5} stroke="var(--line-strong)" strokeDasharray="2 4" />
        <path d={area} fill={`url(#${gradientId})`} />
        <path d={line} fill="none" stroke="var(--gold)" strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={last[0]} cy={last[1]} r="3.5" fill="var(--gold)" stroke="var(--ink-2)" strokeWidth="2" />
      </svg>
    </div>
  )
}
