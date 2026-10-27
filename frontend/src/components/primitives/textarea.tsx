import * as React from "react"
import { cn } from "@/lib/utils"

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "block min-h-28 w-full resize-y rounded-2xl border border-transparent bg-input/60 px-4 py-3 text-base text-foreground leading-relaxed shadow-[inset_0_0_0_1px_var(--field-edge)] transition-[box-shadow,background-color] duration-250 outline-none placeholder:text-muted-foreground hover:bg-input focus-visible:bg-input focus-visible:ring-2 focus-visible:ring-ring/45 disabled:opacity-45 aria-invalid:ring-2 aria-invalid:ring-destructive md:text-sm motion-reduce:transition-none",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
