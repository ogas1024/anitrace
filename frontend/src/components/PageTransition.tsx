import { useLayoutEffect, type ReactNode } from 'react'
import { useIsPresent, useReducedMotion } from 'motion/react'
import * as m from 'motion/react-m'

export function PageTransition({children}: {children: ReactNode}) {
  const reduced = useReducedMotion()
  const present = useIsPresent()
  useLayoutEffect(() => {window.scrollTo({top: 0, behavior: 'instant'})}, [])
  return <m.div className="page-transition" inert={!present}
    initial={reduced ? false : {opacity: 0, y: 10}}
    animate={{opacity: 1, y: 0}}
    exit={reduced ? {opacity: 1} : {opacity: 0, y: -5}}
    transition={reduced ? {duration: 0} : {duration: present ? .26 : .12, ease: [.2,.75,.25,1]}}>
    {children}
  </m.div>
}
