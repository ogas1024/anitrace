import { useCallback, useState } from 'react'
import { Select as Primitive } from '@base-ui/react/select'
import { Icon, type IconName } from '../Icon'

export interface SelectOption {
  value: string
  label: string
  icon?: IconName
  disabled?: boolean
}

export function Select({id, value, options, onValueChange, disabled = false, required = false, name, className = '', 'aria-label': ariaLabel}: {
  id?: string; value: string; options: readonly SelectOption[]
  onValueChange: (value: string) => void
  disabled?: boolean; required?: boolean; name?: string; className?: string; 'aria-label'?: string
}) {
  const [container, setContainer] = useState<HTMLDialogElement | null>(null)
  // Native dialogs live in the top layer: a body portal would be inert behind them.
  const triggerRef = useCallback((node: HTMLButtonElement | null) => {
    if (node) setContainer(node.closest('dialog'))
  }, [])
  const selected = options.find(option => option.value === value)
  return <Primitive.Root value={value} items={options} onValueChange={next => {if (next !== null) onValueChange(next)}} disabled={disabled} required={required} name={name}>
    <Primitive.Trigger ref={triggerRef} id={id} aria-label={ariaLabel} data-value={value} className={`ui-select ${className}`}>
      {selected?.icon && <Icon name={selected.icon} size={17} />}
      <Primitive.Value className="ui-select-value" />
      <Primitive.Icon className="ui-select-chevron"><Icon name="down" size={15} /></Primitive.Icon>
    </Primitive.Trigger>
    <Primitive.Portal container={container ?? undefined}>
      <Primitive.Positioner className="ui-select-positioner" sideOffset={6} collisionPadding={12} alignItemWithTrigger={false} positionMethod="fixed">
        <Primitive.Popup className="ui-select-popup">
          <Primitive.ScrollUpArrow className="ui-select-scroll"><Icon name="down" size={14} /></Primitive.ScrollUpArrow>
          <Primitive.List className="ui-select-list">
            {options.map(option => <Primitive.Item key={option.value} value={option.value} data-value={option.value} disabled={option.disabled} className="ui-select-item">
              {option.icon && <Icon name={option.icon} size={17} />}
              <Primitive.ItemText>{option.label}</Primitive.ItemText>
              <Primitive.ItemIndicator className="ui-select-check"><Icon name="check" size={16} /></Primitive.ItemIndicator>
            </Primitive.Item>)}
          </Primitive.List>
          <Primitive.ScrollDownArrow className="ui-select-scroll"><Icon name="down" size={14} /></Primitive.ScrollDownArrow>
        </Primitive.Popup>
      </Primitive.Positioner>
    </Primitive.Portal>
  </Primitive.Root>
}
