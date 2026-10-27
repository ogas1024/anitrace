import { useId } from 'react'
import { NumberField as Primitive } from '@base-ui/react/number-field'
import { Icon } from '../Icon'

export function NumberField({value, onValueChange, label, disabled = false, min = 0}: {
  value: number | null; onValueChange: (value: number | null) => void; label: string; disabled?: boolean; min?: number
}) {
  const id = useId()
  return <span className="ui-number-field">
    <label htmlFor={id}>{label}</label>
    <Primitive.Root id={id} value={value} onValueChange={onValueChange} min={min} step={1} smallStep={1} disabled={disabled} format={{useGrouping: false}} className="ui-number-root">
      <Primitive.Group className="ui-number-group">
        <Primitive.Decrement className="ui-number-step" aria-label={`减少${label}`}><Icon name="minus" size={14} /></Primitive.Decrement>
        <Primitive.Input className="ui-number-input" placeholder="—" />
        <Primitive.Increment className="ui-number-step" aria-label={`增加${label}`}><Icon name="plus" size={14} /></Primitive.Increment>
      </Primitive.Group>
    </Primitive.Root>
  </span>
}
