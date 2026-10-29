import { useCallback, useState } from 'react'
import { Select as Root, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from '../primitives/select'
import { cn } from '@/lib/utils'
import { Icon, type IconName } from '../Icon'

export interface SelectOption {value: string; label: string; icon?: IconName; disabled?: boolean}
export function Select({id, value, options, onValueChange, disabled = false, required = false, name, className = '', 'aria-label': ariaLabel}: {
  id?: string; value: string; options: readonly SelectOption[]; onValueChange: (value: string) => void
  disabled?: boolean; required?: boolean; name?: string; className?: string; 'aria-label'?: string
}) {
  const [container, setContainer] = useState<HTMLElement | null>(null)
  const triggerRef = useCallback((node: HTMLButtonElement | null) => {if (node) setContainer(node.closest<HTMLElement>('dialog, [data-slot="popover-content"]'))}, [])
  const selected = options.find(option => option.value === value)
  const variant = className.includes('ui-select-quiet') ? 'quiet' : className.includes('ui-select-status') ? 'status' : 'field'
  return <Root value={value} items={options} onValueChange={next => {if (next !== null) onValueChange(next)}} disabled={disabled} required={required} name={name}>
    <SelectTrigger ref={triggerRef} id={id} aria-label={ariaLabel} data-value={value} variant={variant} className={cn(className)}>
      {selected?.icon && <Icon name={selected.icon} size={17} />}
      <SelectValue />
    </SelectTrigger>
    <SelectContent container={container ?? undefined}>
      <SelectGroup>{options.map(option => <SelectItem key={option.value} value={option.value} data-value={option.value} disabled={option.disabled}>
        {option.icon && <Icon name={option.icon} size={17} />}{option.label}
      </SelectItem>)}</SelectGroup>
    </SelectContent>
  </Root>
}
