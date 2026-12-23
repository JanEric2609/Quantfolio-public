/**
 * Sample-size guards (report Phase 5). A statistic from too few observations
 * looks like information and is noise, so below these minimums the UI shows
 * how far along the sample is instead of the number.
 *
 * - Hit rate: at 30 resolved calls the 95 % interval around a true 50 % is
 *   still about +/-18 points; below that a streak of luck reads as skill.
 * - Mean rank IC: one IC per scoring date; a year of monthly dates (12)
 *   before its t-statistic means anything.
 * - Overlapping windows: a prediction is judged over about a month, so
 *   weekly (or daily) scoring dates share most of their market window and
 *   are not separate evidence. Where the backend reports it, the hit rate and
 *   the IC also wait for 12 independent (non-overlapping) months, and the
 *   interval is the backend's, clustered by date.
 * - Annualised Sharpe: a year of history. Its standard error is about
 *   1/sqrt(years), so after a month any figure between -3.5 and +3.5 is noise.
 */
import { formatNumber } from "./format";
import { trNow, fill } from "./pageText";

export const MIN_RESOLVED_FOR_HIT_RATE = 30;
export const MIN_DATES_FOR_IC = 12;
export const MIN_DAYS_FOR_ANNUALISED = 365;

/** Non-overlapping horizons in the record, from the backend. */
export interface WindowInfo {
  windows: number;
  min: number;
  /** 95 % half-width clustered by date, as a fraction; null when not measurable. */
  ciHalfWidth?: number | null;
}

function windowsShort(win: WindowInfo): string {
  return fill(trNow("{n} of {min} independent months; nearby dates share one market window"), { n: win.windows, min: win.min });
}

export interface SampleCheck {
  enough: boolean;
  /** One line for under the number: the sample, and what it means. */
  note: string;
}

function plural(n: number, word: "date" | "day"): string {
  const one = word === "date" ? "{n} date" : "{n} day";
  const many = word === "date" ? "{n} dates" : "{n} days";
  return fill(trNow(n === 1 ? one : many), { n });
}

export function hitRateSample(resolved: number, win?: WindowInfo): SampleCheck {
  if (resolved < MIN_RESOLVED_FOR_HIT_RATE) {
    return {
      enough: false,
      note: fill(trNow("{resolved} of {MIN_RESOLVED_FOR_HIT_RATE} resolved calls needed; too few to tell skill from luck"), { resolved, MIN_RESOLVED_FOR_HIT_RATE }),
    };
  }
  if (win && win.windows < win.min) {
    return { enough: false, note: fill(trNow("{resolved} resolved, but {win}"), { resolved, win: windowsShort(win) }) };
  }
  const half = win?.ciHalfWidth != null ? win.ciHalfWidth : Math.sqrt(0.25 / resolved) * 1.96;
  const over = win ? fill(trNow(" over {n} independent months"), { n: win.windows }) : "";
  return { enough: true, note: fill(trNow("{resolved} resolved{over} · 50 % is chance · ±{n} points"), { resolved, over, n: Math.round(100 * half) }) };
}

export function icSample(dates: number, win?: WindowInfo): SampleCheck {
  if (dates < MIN_DATES_FOR_IC) {
    return {
      enough: false,
      note: fill(trNow("{dates} of {MIN_DATES_FOR_IC} scoring dates needed before the average means anything"), { dates, MIN_DATES_FOR_IC }),
    };
  }
  if (win && win.windows < win.min) {
    return { enough: false, note: fill(trNow("{dates}, but {win}"), { dates: plural(dates, "date"), win: windowsShort(win) }) };
  }
  return {
    enough: true,
    note: fill(trNow("mean over {dates}"), { dates: plural(dates, "date") }) + (win ? fill(trNow(" ({n} independent months)"), { n: win.windows }) : ""),
  };
}

export function annualisedSample(days: number): SampleCheck {
  if (days >= MIN_DAYS_FOR_ANNUALISED) {
    const years = days / 365;
    return { enough: true, note: fill(trNow("{years} years of history · ±{n}"), { years: formatNumber(years, { digits: 1 }), n: formatNumber(1 / Math.sqrt(years), { digits: 1 }) }) };
  }
  return {
    enough: false,
    note: fill(trNow("{days} of history; an annualised figure needs a year before it is more than noise"), { days: plural(days, "day") }),
  };
}

/** The label shown in place of a number whose sample is too small. */
export const TOO_EARLY = "Too early"; // shown through tx()
