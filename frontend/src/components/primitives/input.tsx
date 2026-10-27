import * as React from "react"
import { Input as InputPrimitive } from "@base-ui/react/input"
import { cn } from "@/lib/utils"

function Input({ className, type, variant = "field", ...props }: React.ComponentProps<"input"> & {variant?: "field" | "plain"}) {
  return (
    <InputPrimitive
      type={type}
      data-slot="input"
      className={cn(
        "h-12 w-full min-w-0 rounded-2xl border border-transparent bg-input/60 px-4 py-3 text-base text-foreground shadow-[inset_0_0_0_1px_var(--field-edge)] transition-[box-shadow,background-color] duration-250 outline-none placeholder:text-muted-foreground hover:bg-input focus-visible:bg-input focus-visible:ring-2 focus-visible:ring-ring/45 disabled:pointer-events-none disabled:opacity-45 aria-invalid:ring-2 aria-invalid:ring-destructive md:text-sm motion-reduce:transition-none",
        variant === "plain" && "h-full rounded-none border-0 bg-transparent p-0 shadow-none hover:bg-transparent focus-visible:bg-transparent focus-visible:ring-0",
        className
      )}
      {...props}
    />
  )
}

export { Input }
