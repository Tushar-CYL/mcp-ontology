import { useEffect, useRef, useState, type RefObject } from 'react'
import type { LabelAnchor, OntologyCoreHandle } from './ontologyCoreScene'

type Props = {
  heroRef: RefObject<HTMLElement | null>
  reducedMotion: boolean
}

/** Lazy-loaded WebGL Ontology Core. RAF pauses when off-screen. */
export function HeroCanvas({ heroRef, reducedMotion }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const handleRef = useRef<OntologyCoreHandle | null>(null)
  const [labels, setLabels] = useState<LabelAnchor[]>([])
  const [ready, setReady] = useState(false)

  useEffect(() => {
    const canvas = canvasRef.current
    const hero = heroRef.current
    if (!canvas || !hero) return

    let cancelled = false
    let labelRaf = 0

    const boot = async () => {
      const { createOntologyCoreScene } = await import('./ontologyCoreScene')
      if (cancelled) return
      const handle = createOntologyCoreScene({ canvas, heroEl: hero, reducedMotion })
      handleRef.current = handle
      setReady(true)

      const syncLabels = () => {
        if (cancelled) return
        labelRaf = requestAnimationFrame(syncLabels)
        const getter = (
          canvas as HTMLCanvasElement & { __labelAnchors?: () => LabelAnchor[] }
        ).__labelAnchors
        if (!getter) return
        const next = getter()
        setLabels((prev) => {
          if (
            prev.length === next.length &&
            prev.every(
              (p, i) =>
                Math.abs(p.x - next[i].x) < 0.5 &&
                Math.abs(p.y - next[i].y) < 0.5 &&
                p.visible === next[i].visible,
            )
          ) {
            return prev
          }
          return next
        })
      }
      if (!reducedMotion) syncLabels()
      else {
        const getter = (
          canvas as HTMLCanvasElement & { __labelAnchors?: () => LabelAnchor[] }
        ).__labelAnchors
        if (getter) setLabels(getter())
      }
    }

    void boot()

    const onResize = () => handleRef.current?.resize()
    window.addEventListener('resize', onResize)

    const io = new IntersectionObserver(
      ([entry]) => {
        handleRef.current?.setVisible(Boolean(entry?.isIntersecting))
      },
      { threshold: 0.05 },
    )
    if (wrapRef.current) io.observe(wrapRef.current)

    return () => {
      cancelled = true
      cancelAnimationFrame(labelRaf)
      window.removeEventListener('resize', onResize)
      io.disconnect()
      handleRef.current?.dispose()
      handleRef.current = null
    }
  }, [heroRef, reducedMotion])

  return (
    <div ref={wrapRef} className="lp-hero-canvas" aria-hidden="true">
      <canvas ref={canvasRef} className={`lp-hero-canvas__gl${ready ? ' is-ready' : ''}`} />
      <div className="lp-hero-canvas__labels">
        {labels.map((l) =>
          l.visible ? (
            <span
              key={l.label}
              className={`lp-hero-canvas__tag${l.accent ? ' is-accent' : ''}`}
              style={{ transform: `translate3d(${l.x}px, ${l.y}px, 0) translate(-50%, -50%)` }}
            >
              {l.label}
            </span>
          ) : null,
        )}
      </div>
    </div>
  )
}
