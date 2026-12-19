import { cn } from "@/lib/utils";

/**
 * Deterministic visual QR-style placeholder generated from a code string.
 * Clearly labeled as a placeholder — not a scannable backend credential.
 */
export function QrBadgePlaceholder({
  code,
  size = "md",
  className,
}: {
  code: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const hash = Array.from(code).reduce((acc, ch) => acc + ch.charCodeAt(0) * 31, 7);
  const cells = 7;
  const pxSize = size === "sm" ? "h-10 w-10 p-1" : size === "lg" ? "h-28 w-28 p-2.5" : "h-16 w-16 p-1.5";

  const isFinder = (r: number, c: number) =>
    (r < 2 && c < 2) || (r < 2 && c >= cells - 2) || (r >= cells - 2 && c < 2);

  return (
    <div
      className={cn(
        "inline-grid grid-cols-7 gap-[2px] rounded-xl border border-[#dce8eb] bg-white",
        pxSize,
        className,
      )}
      aria-label={`QR placeholder for ${code}`}
      title={`Placeholder QR ID: ${code}`}
    >
      {Array.from({ length: cells * cells }).map((_, idx) => {
        const r = Math.floor(idx / cells);
        const c = idx % cells;
        const filled = isFinder(r, c) || ((hash + r * 17 + c * 29 + idx * 7) % 3 !== 0);
        return (
          <span
            key={idx}
            className={cn(
              "rounded-[1px]",
              filled ? "bg-[#202B46]" : "bg-[#DDF6F8]/60",
            )}
          />
        );
      })}
    </div>
  );
}
