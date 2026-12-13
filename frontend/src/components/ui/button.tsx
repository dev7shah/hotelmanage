import type { ButtonHTMLAttributes } from "react";

import { cn } from "@/lib/utils";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "success" | "secondary" | "outline" | "ghost";
  size?: "sm" | "md" | "lg";
}

const variantClasses: Record<NonNullable<ButtonProps["variant"]>, string> = {
  primary:
    "bg-[#18181B] text-white hover:bg-[#27272A] active:bg-[#09090B] disabled:bg-zinc-300 disabled:text-zinc-500",
  success:
    "bg-[#15803D] text-white hover:bg-[#166534] active:bg-[#14532D] disabled:bg-emerald-200 disabled:text-emerald-700",
  secondary:
    "bg-[#F3F1ED] text-[#18181B] hover:bg-[#E7E4DD] border border-[#E6E4DE] disabled:opacity-50",
  outline:
    "bg-white text-[#18181B] border border-[#E6E4DE] hover:bg-[#FAF9F7] disabled:opacity-50",
  ghost: "bg-transparent text-zinc-700 hover:bg-zinc-100 disabled:opacity-50",
};

const sizeClasses: Record<NonNullable<ButtonProps["size"]>, string> = {
  sm: "min-h-9 px-3 text-xs font-medium rounded-lg",
  md: "min-h-11 px-4 text-sm font-medium rounded-lg",
  lg: "min-h-12 px-5 text-sm font-semibold rounded-xl",
};

export function Button({
  className,
  variant = "primary",
  size = "md",
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center gap-2 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-zinc-900 disabled:cursor-not-allowed",
        variantClasses[variant],
        sizeClasses[size],
        className,
      )}
      {...props}
    />
  );
}
