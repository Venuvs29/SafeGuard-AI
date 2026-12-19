import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

interface PageHeaderProps {
  title: string;
  description: string;
  badgeText?: string;
  actions?: ReactNode;
  className?: string;
}

export function PageHeader({
  title,
  description,
  badgeText,
  actions,
  className,
}: PageHeaderProps) {
  return (
    <div
      className={cn(
        "flex flex-col gap-3 md:flex-row md:items-center md:justify-between",
        className,
      )}
    >
      <div className="space-y-1 min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-bold tracking-tight text-[#202B46]">
            {title}
          </h1>
          {badgeText && (
            <span className="inline-flex items-center rounded-full bg-[#DDF6F8] px-2.5 py-0.5 text-[11px] font-semibold text-[#18827E]">
              {badgeText}
            </span>
          )}
        </div>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}
