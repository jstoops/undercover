const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const smallDollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 4,
});
const day = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeZone: "UTC",
});
const moment = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
});
const clock = new Intl.DateTimeFormat("en-US", { timeStyle: "medium" });

/** An amount in US dollars, such as $1,250.00. */
export function money(amount: number): string {
  return dollars.format(amount);
}

/** What the model cost, which is often under a cent, such as $0.0021. */
export function modelCost(amount: number): string {
  return smallDollars.format(amount);
}

/** A share of a whole, such as 0.84 shown as 84%. */
export function percent(share: number): string {
  return `${String(Math.round(share * 100))}%`;
}

/** The judge's grade as a number, from 0 for F to 3 for A, such as 1.85. */
export function gradeScore(score: number): string {
  return score.toFixed(2);
}

/** A length of time, such as 42 s or 3 min 5 s. */
export function duration(seconds: number): string {
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = `${String(whole % 60)} s`;
  return minutes === 0 ? rest : `${String(minutes)} min ${rest}`;
}

/** A calendar date such as 2026-06-18, shown as Jun 18, 2026. */
export function date(isoDate: string): string {
  return day.format(new Date(isoDate));
}

/** A moment in time, shown in the viewer's time zone. */
export function dateTime(isoTime: string): string {
  return moment.format(new Date(isoTime));
}

/** The time of day of a moment, such as 3:04:05 PM. */
export function time(isoTime: string): string {
  return clock.format(new Date(isoTime));
}

/** A code such as trip_delay, shown as Trip delay. */
export function humanize(code: string): string {
  const words = code.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
