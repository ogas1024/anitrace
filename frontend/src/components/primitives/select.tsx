// shadcn/ui (base-nova): product variants and native-dialog portal support.
import { Select as SelectPrimitive } from '@base-ui/react/select'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'
import { Icon } from '../Icon'

const Select = SelectPrimitive.Root
const selectTriggerVariants = cva(
  'ui-select flex min-h-11 min-w-0 cursor-pointer items-center justify-between gap-2.5 text-sm outline-none select-none transition-[background-color,box-shadow,transform] duration-250 active:scale-[.97] focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:ring-offset-3 focus-visible:ring-offset-background disabled:cursor-default disabled:opacity-40 [&_svg]:shrink-0 motion-reduce:transform-none motion-reduce:transition-none',
  {variants: {variant: {
    field: 'w-full rounded-2xl border border-transparent bg-input/60 px-4 py-3 shadow-[inset_0_0_0_1px_var(--field-edge)] hover:bg-input data-popup-open:bg-input',
    quiet: 'w-auto rounded-full border-0 bg-transparent px-2 py-2 text-xs text-muted-foreground hover:bg-accent hover:text-foreground',
    status: 'w-auto min-w-32 rounded-full border-0 bg-primary px-5 py-3 text-primary-foreground shadow-[0_1px_0_#fff3_inset,0_4px_16px_#0002] hover:bg-primary/90',
  }}, defaultVariants: {variant: 'field'}},
)

function SelectTrigger({className, variant, children, ...props}: SelectPrimitive.Trigger.Props & VariantProps<typeof selectTriggerVariants>) {
  return <SelectPrimitive.Trigger data-slot="select-trigger" className={cn(selectTriggerVariants({variant}), className)} {...props}>
    {children}
    <SelectPrimitive.Icon className="ui-select-chevron ml-auto inline-flex opacity-60 transition-transform duration-300 data-popup-open:rotate-180 motion-reduce:transition-none"><Icon name="down" size={15} /></SelectPrimitive.Icon>
  </SelectPrimitive.Trigger>
}
function SelectValue({className, ...props}: SelectPrimitive.Value.Props) {
  return <SelectPrimitive.Value data-slot="select-value" className={cn('ui-select-value min-w-0 flex-1 truncate text-left', className)} {...props} />
}
function SelectGroup({className, ...props}: SelectPrimitive.Group.Props) {
  return <SelectPrimitive.Group data-slot="select-group" className={cn('p-1.5', className)} {...props} />
}
function SelectContent({className, children, container, alignItemWithTrigger = false, ...props}: SelectPrimitive.Popup.Props & {container?: HTMLElement; alignItemWithTrigger?: boolean}) {
  return <SelectPrimitive.Portal container={container}>
    <SelectPrimitive.Positioner sideOffset={8} collisionPadding={12} align="start" alignItemWithTrigger={alignItemWithTrigger} positionMethod="fixed" className="ui-select-positioner isolate z-50 max-w-[calc(100vw-24px)]">
      <SelectPrimitive.Popup data-slot="select-content" className={cn('ui-select-popup min-w-[max(var(--anchor-width),184px)] max-w-[min(400px,calc(100vw-24px))] origin-(--transform-origin) overflow-hidden rounded-3xl border border-border bg-popover/95 p-1 text-popover-foreground shadow-[var(--popup-shadow)] outline-none backdrop-blur-3xl duration-200 data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95 data-closed:animate-out data-closed:fade-out-0 data-closed:zoom-out-95 motion-reduce:animate-none', className)} {...props}>
        <SelectScrollUpButton />
        <SelectPrimitive.List className="max-h-[min(330px,calc(var(--available-height)-40px))] overflow-y-auto overscroll-contain [scrollbar-width:thin]">{children}</SelectPrimitive.List>
        <SelectScrollDownButton />
      </SelectPrimitive.Popup>
    </SelectPrimitive.Positioner>
  </SelectPrimitive.Portal>
}
function SelectItem({className, children, ...props}: SelectPrimitive.Item.Props) {
  return <SelectPrimitive.Item data-slot="select-item" className={cn('ui-select-item relative flex min-h-11 w-full cursor-default items-center gap-3 rounded-2xl py-2.5 pr-10 pl-3.5 text-[13px] outline-none select-none transition-[background-color,color] duration-150 data-highlighted:bg-accent data-selected:text-foreground data-disabled:pointer-events-none data-disabled:opacity-40 motion-reduce:transition-none', className)} {...props}>
    <SelectPrimitive.ItemText className="flex min-w-0 flex-1 items-center gap-3 whitespace-normal wrap-anywhere">{children}</SelectPrimitive.ItemText>
    <SelectPrimitive.ItemIndicator className="absolute right-3 inline-flex data-checked:animate-check-pop"><Icon name="check" size={15} /></SelectPrimitive.ItemIndicator>
  </SelectPrimitive.Item>
}
function SelectScrollUpButton() {
  return <SelectPrimitive.ScrollUpArrow className="ui-select-scroll flex h-5 items-center justify-center bg-popover text-muted-foreground [&_svg]:rotate-180"><Icon name="down" size={13} /></SelectPrimitive.ScrollUpArrow>
}
function SelectScrollDownButton() {
  return <SelectPrimitive.ScrollDownArrow className="ui-select-scroll flex h-5 items-center justify-center bg-popover text-muted-foreground"><Icon name="down" size={13} /></SelectPrimitive.ScrollDownArrow>
}
export {Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue}
