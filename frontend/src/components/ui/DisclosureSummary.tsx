import type { ReactNode } from 'react'
import { Icon } from '../Icon'

export function DisclosureSummary({children}: {children: ReactNode}) {
  return <summary className="ui-disclosure-summary">
    {children}
    <Icon name="down" size={24} className="ui-disclosure-chevron" />
  </summary>
}
