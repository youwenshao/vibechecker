import type { z } from "zod";
import type { UpstreamMeeting } from "./upstream.ts";

type MeetingSource = {
  location: string;
  instructor: string;
  sourceTime: string;
  sourceDates: string;
};
type Scheduled = {
  kind: "scheduled";
  weekday: number;
  startMinute: number;
  endMinute: number;
  dates: string[];
};
type Manual = { kind: "manual"; reason: "unscheduled" | "invalid-time" | "invalid-dates" };

export type Meeting = MeetingSource & (Scheduled | Manual);
const weekdays = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
const twelveHour = "((?:0?[1-9]|1[0-2])):([0-5]\\d)\\s*(AM|PM)";
const period = new RegExp("^([A-Za-z]{2})\\s+" + twelveHour + "\\s*-\\s*" + twelveHour + "$", "i");

function minute(hour: string, minutes: string, meridiem: string) {
  return (Number(hour) % 12) * 60 + Number(minutes) + (meridiem.toUpperCase() === "PM" ? 720 : 0);
}

function calendarDate(token: string, years: number[], weekday: number): string | null {
  const match = token.match(/^(\d{1,2})\/(\d{1,2})(?:\/(\d{4}))?$/);
  if (!match) return null;
  const day = Number(match[1]);
  const month = Number(match[2]);
  const explicitYear = match[3];
  for (const year of years) {
    if (explicitYear && Number(explicitYear) !== year) continue;
    if ((month >= 9 && year !== years[0]) || (month <= 6 && year !== years[1])) continue;
    const date = new Date(Date.UTC(year, month - 1, day));
    if (
      date.getUTCFullYear() === year &&
      date.getUTCMonth() + 1 === month &&
      date.getUTCDate() === day &&
      date.getUTCDay() === weekday
    ) {
      return date.toISOString().slice(0, 10);
    }
  }
  return null;
}

export function normalizeMeeting(
  raw: z.output<typeof UpstreamMeeting>,
  academicYear: number,
): Meeting {
  const { location, instructor, time: sourceTime, dates: sourceDates } = raw;
  const source = { location, instructor, sourceTime, sourceDates };
  if (/^(?:TBA)?$/i.test(sourceTime.trim()))
    return { ...source, kind: "manual", reason: "unscheduled" };
  const times = sourceTime.trim().match(period);
  if (!times) return { ...source, kind: "manual", reason: "invalid-time" };
  const day = weekdays.findIndex((weekday) => weekday.toLowerCase() === times[1]!.toLowerCase());
  const startMinute = minute(times[2]!, times[3]!, times[4]!);
  const endMinute = minute(times[5]!, times[6]!, times[7]!);
  if (day < 0 || endMinute <= startMinute)
    return { ...source, kind: "manual", reason: "invalid-time" };

  // CUSIS lists day/month and weekday. Summer dates can fall on either side of the academic-year boundary.
  const dates = sourceDates
    .split(",")
    .map((date) => calendarDate(date.trim(), [academicYear, academicYear + 1], day));
  if (!dates.every((date) => date !== null))
    return { ...source, kind: "manual", reason: "invalid-dates" };
  return {
    ...source,
    kind: "scheduled",
    weekday: day || 7,
    startMinute,
    endMinute,
    dates: [...new Set(dates)].sort(),
  };
}

export function meetingConflict(a: Meeting, b: Meeting): "conflict" | "clear" | "check manually" {
  if (a.kind === "manual" || b.kind === "manual") return "check manually";
  if (a.weekday !== b.weekday || a.startMinute >= b.endMinute || b.startMinute >= a.endMinute)
    return "clear";
  return a.dates.some((date) => b.dates.includes(date)) ? "conflict" : "clear";
}
