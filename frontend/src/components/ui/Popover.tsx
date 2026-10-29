import type { ReactNode } from 'react'
import { Popover, PopoverContent } from '../primitives/popover'

export function AnchoredPanel({anchor, busy, labelledBy, open, setOpen, onClose, children}: {
  anchor: HTMLElement; busy: boolean; labelledBy: string; open: boolean; setOpen: (open: boolean) => void; onClose: () => void; children: ReactNode
}) {
  return <Popover open={open} onOpenChange={(next, details) => {
    if (!next && busy) {details.cancel(); return}
    setOpen(next)
  }} onOpenChangeComplete={next => {
    if (!next) {if (anchor.isConnected) anchor.focus({preventScroll: true}); onClose()}
  }}>
    <PopoverContent anchor={anchor} align="start" sideOffset={10} className="quick-watch-popover" aria-labelledby={labelledBy}
      finalFocus={() => anchor.isConnected ? anchor : false}>
      {children}
    </PopoverContent>
  </Popover>
}
