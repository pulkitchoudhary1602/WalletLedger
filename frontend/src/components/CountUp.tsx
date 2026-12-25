import { useEffect, useRef, useState } from 'react'
import { useReducedMotion } from 'motion/react'
import { Money } from './ui'

/** Animates from the previous balance to the new one. Every frame shows a whole
 * number of paise; the last frame is exactly the target. */
export function CountUp({ paise, className, paiseClassName }: { paise: number; className?: string; paiseClassName?: string }) {
  const reduce = useReducedMotion()
  const [shown, setShown] = useState(paise)
  const from = useRef(paise)

  useEffect(() => {
    const start = from.current
    const delta = paise - start
    if (reduce || delta === 0) {
      from.current = paise
      setShown(paise)
      return
    }
    const duration = 900
    const t0 = performance.now()
    let frame = 0
    const tick = (now: number) => {
      const t = Math.min(1, (now - t0) / duration)
      const eased = 1 - (1 - t) ** 4
      // Progress is a fraction, but the shown value is rounded to whole paise.
      const value = t === 1 ? paise : start + Math.round(delta * eased)
      from.current = value
      setShown(value)
      if (t < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [paise, reduce])

  return <Money paise={shown} className={className} paiseClassName={paiseClassName} />
}
