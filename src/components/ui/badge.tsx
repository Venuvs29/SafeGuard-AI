import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap transition-colors",
  {
    variants: {
      variant: {
        default: "border-transparent bg-[#209F9A] text-white",
        teal: "border-transparent bg-[#DDF6F8] text-[#18827E]",
        yellow: "border-transparent bg-[#fef7db] text-[#8a6105]",
        secondary: "border-transparent bg-[#F4F8F9] text-[#202B46]",
        outline: "border-[#dce8eb] bg-white text-[#202B46]",
        safe: "border-transparent bg-safety-safe-bg text-safety-safe",
        warning: "border-transparent bg-safety-warning-bg text-safety-warning",
        critical: "border-transparent bg-safety-critical-bg text-safety-critical",
        emergency: "border-transparent bg-safety-emergency-bg text-safety-emergency",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
