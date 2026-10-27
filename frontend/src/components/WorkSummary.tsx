import { Button } from './ui/Button'
import { useLayoutEffect, useRef, useState } from 'react'

export function WorkSummary({ summary }: { summary: string }) {
  const text = useRef<HTMLParagraphElement>(null)
  const [expanded, setExpanded] = useState(false)
  const [overflowing, setOverflowing] = useState(false)
  useLayoutEffect(() => {
    const element = text.current
    if (!element) return
    const measure = () => {
      const lineHeight = Number.parseFloat(getComputedStyle(element).lineHeight)
      setOverflowing(element.scrollHeight > lineHeight * 4 + 1)
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [summary])
  return <div className="work-summary">
    <p id="work-summary" ref={text} className={`hero-summary ${expanded ? 'is-expanded' : ''}`}>{summary || '暂无作品简介。'}</p>
    {(overflowing || expanded) && <Button variant="link" className="text-button summary-toggle" aria-expanded={expanded}
      aria-controls="work-summary" onClick={() => setExpanded(!expanded)}>{expanded ? '收起简介' : '展开简介'}</Button>}
  </div>
}
