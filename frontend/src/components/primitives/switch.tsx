import { Switch as SwitchPrimitive } from "@base-ui/react/switch"
import { cn } from "@/lib/utils"

function Switch({
  className,
  size = "default",
  ...props
}: SwitchPrimitive.Root.Props & {
  size?: "sm" | "default"
}) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      data-size={size}
      className={cn(
        "ui-switch peer group/switch relative inline-flex h-7 w-[46px] shrink-0 cursor-pointer items-center rounded-full border-0 p-[3px] outline-none transition-[background-color,box-shadow] duration-250 after:absolute after:-inset-y-2 after:inset-x-0 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-4 focus-visible:ring-offset-background data-checked:bg-control-active data-unchecked:bg-foreground/25 data-disabled:cursor-default data-disabled:opacity-40 motion-reduce:transition-none",
        className
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="ui-switch-thumb pointer-events-none block size-[22px] rounded-full bg-white shadow-[0_1px_4px_#0003] transition-transform duration-300 ease-[cubic-bezier(.22,1.6,.4,1)] data-checked:translate-x-[18px] data-unchecked:translate-x-0 motion-reduce:transition-none"
      />
    </SwitchPrimitive.Root>
  )
}

export { Switch }
