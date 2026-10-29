import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"

const buttonVariants = cva(
  "button group/button inline-flex shrink-0 cursor-pointer items-center justify-center rounded-full border border-transparent bg-clip-padding text-sm font-medium whitespace-nowrap outline-none select-none transition-[background-color,box-shadow,transform,opacity] duration-250 ease-[cubic-bezier(.2,.8,.2,1)] active:scale-[.96] focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-4 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-40 aria-invalid:ring-2 aria-invalid:ring-destructive [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg]:size-[18px] motion-reduce:transform-none motion-reduce:transition-none",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground shadow-[0_1px_0_#fff3_inset] hover:shadow-[0_1px_0_#fff5_inset,0_0_18px_var(--control-glow)] hover:bg-primary/95",
        outline: "border-border bg-transparent text-foreground hover:bg-accent",
        secondary: "bg-secondary text-secondary-foreground shadow-[0_1px_0_#ffffff0a_inset] hover:bg-accent",
        ghost: "bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground aria-expanded:bg-accent",
        menu: "justify-start rounded-xl bg-transparent text-foreground hover:bg-accent hover:shadow-[inset_0_0_0_1px_var(--field-edge)]",
        destructive: "bg-destructive/10 text-destructive hover:bg-destructive/20",
        link: "bg-transparent text-muted-foreground hover:text-foreground underline-offset-4 hover:underline",
      },
      size: {
        default: "min-h-11 gap-2 px-5 py-2.5",
        xs: "min-h-11 gap-1.5 px-3 text-xs",
        sm: "min-h-11 gap-2 px-4 text-xs",
        lg: "min-h-12 gap-2.5 px-7 text-[15px]",
        icon: "size-11 p-0",
        "icon-xs": "size-11 p-0",
        "icon-sm": "size-11 p-0",
        "icon-lg": "size-12 p-0",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant, size }), variant === "link" && "px-0 py-1", className)}
      {...props}
    />
  )
}

export { Button, buttonVariants }
