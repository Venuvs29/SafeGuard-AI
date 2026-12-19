import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-full text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0 cursor-pointer",
  {
    variants: {
      variant: {
        default: "bg-[#209F9A] text-white shadow-xs hover:bg-[#18827E]",
        yellow: "bg-[#F5D96B] text-[#202B46] shadow-xs hover:bg-[#ecd056] font-semibold",
        cyan: "bg-[#DDF6F8] text-[#18827E] hover:bg-[#c8edf0]",
        destructive: "bg-[#c93b3b] text-white shadow-xs hover:bg-[#b02f2f]",
        outline:
          "border border-[#dce8eb] bg-white text-[#202B46] hover:bg-[#F4F8F9]",
        secondary: "bg-[#F4F8F9] text-[#202B46] hover:bg-[#e6eff1]",
        ghost: "hover:bg-[#F4F8F9] text-[#202B46]",
        link: "text-[#209F9A] underline-offset-4 hover:underline",
      },
      size: {
        default: "h-9 px-4 py-2",
        sm: "h-8 px-3.5 text-xs",
        lg: "h-10 px-6",
        icon: "h-9 w-9",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp
        className={cn(buttonVariants({ variant, size, className }))}
        ref={ref}
        {...props}
      />
    );
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
