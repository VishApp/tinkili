import { useLayoutEffect, useRef } from 'react'

const SMALLEST = 10

/** A tab name on one line, scaled down only when a language's word is wider than its tab. */
export function NavLabel({ children }: { children: string }) {
  const ref = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const label = ref.current
    if (!label) return
    const fit = () => {
      label.style.fontSize = ''
      const room = label.clientWidth
      const need = label.scrollWidth
      if (need <= room) return
      const size = parseFloat(getComputedStyle(label).fontSize)
      label.style.fontSize = Math.max(SMALLEST, Math.floor((size * room * 10) / need) / 10) + 'px'
    }
    fit()
    const watch = new ResizeObserver(fit)
    watch.observe(label.parentElement ?? label)
    void document.fonts?.ready.then(fit)
    return () => watch.disconnect()
  }, [children])
  return (
    <span className="navlabel" ref={ref}>
      {children}
    </span>
  )
}
