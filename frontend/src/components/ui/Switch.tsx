import { Switch as Primitive } from '@base-ui/react/switch'

export function Switch(props: {checked: boolean; onCheckedChange: (checked: boolean) => void; disabled?: boolean; 'aria-label'?: string}) {
  return <Primitive.Root {...props} className="ui-switch"><Primitive.Thumb className="ui-switch-thumb" /></Primitive.Root>
}
