import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

// The API stores UTC times and sends most of them without a timezone
// ("2026-12-06T09:22:17"), which browsers would read as local time.
export function parseApiDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(value);
  const date = new Date(hasZone ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatApiDate(
  value: string | null | undefined,
  style: "datetime" | "date" = "datetime",
): string {
  const date = parseApiDate(value);
  if (!date) return "—";
  return style === "date" ? date.toLocaleDateString() : date.toLocaleString();
}
