export function money(v: string | number | null | undefined, compact = false): string {
  if (v === null || v === undefined || v === "") return "—";
  const n = typeof v === "number" ? v : Number(v);
  if (Number.isNaN(n)) return String(v);
  if (compact && Math.abs(n) >= 10000) {
    return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(n);
  }
  return new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
}

export function num(v: any): number {
  const n = Number(v);
  return Number.isNaN(n) ? 0 : n;
}

const TZ = "Asia/Dubai";

export function time(iso?: string | null, lang = "ar"): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString(lang === "ar" ? "ar-AE" : "en-GB", { hour: "2-digit", minute: "2-digit", timeZone: TZ, numberingSystem: "latn" } as any);
}

export function dateTime(iso?: string | null, lang = "ar"): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(lang === "ar" ? "ar-AE" : "en-GB", {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: TZ, numberingSystem: "latn",
  } as any);
}

export function dayLabel(d?: string | null, lang = "ar"): string {
  if (!d) return "—";
  const date = new Date(`${d}T12:00:00Z`);
  return date.toLocaleDateString(lang === "ar" ? "ar-AE" : "en-GB", { weekday: "long", day: "numeric", month: "long", numberingSystem: "latn" } as any);
}

export function minutesSince(iso?: string | null): number {
  if (!iso) return 0;
  return Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
}

export function todayISO(offsetDays = 0): string {
  const d = new Date(Date.now() + 4 * 3600 * 1000 + offsetDays * 86400000);
  return d.toISOString().slice(0, 10);
}
