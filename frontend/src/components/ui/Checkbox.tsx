import { Checkbox as Primitive } from '@base-ui/react/checkbox'
import { Icon } from '../Icon'

export function Checkbox(props: {checked: boolean; onCheckedChange: (checked: boolean) => void; disabled?: boolean; 'aria-label'?: string}) {
  return <Primitive.Root {...props} className="ui-checkbox">
    <Primitive.Indicator className="ui-checkbox-indicator"><Icon name="check" size={13} /></Primitive.Indicator>
  </Primitive.Root>
}
