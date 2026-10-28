export const DAYS = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];
export const emptyAvailability = () => ({ weekly: [], exceptions: [] });
export const parseTags = (text) => [
  ...new Set(
    text
      .split(",")
      .map((tag) => tag.trim())
      .filter(Boolean),
  ),
];
const tagKey = (text) => text.trim().toLowerCase();
const validTime = (time) => /^([01]\d|2[0-3]):[0-5]\d$/.test(time);
const validInterval = (interval) =>
  validTime(interval.startTime) &&
  validTime(interval.endTime) &&
  interval.startTime < interval.endTime;

export function validateAvailability(availability) {
  if (
    availability.weekly.some(
      (interval) =>
        !Number.isInteger(Number(interval.day)) ||
        Number(interval.day) < 0 ||
        Number(interval.day) > 6 ||
        !validInterval(interval),
    )
  )
    return "Each weekly interval needs a day and an end time later than its start time.";
  const dates = new Set();
  for (const exception of availability.exceptions) {
    if (
      !/^\d{4}-\d{2}-\d{2}$/.test(exception.date) ||
      Number.isNaN(new Date(`${exception.date}T12:00:00`).getTime())
    )
      return "Choose a valid date for each exception.";
    if (dates.has(exception.date))
      return "Use one exception per date. Add multiple intervals within that exception if needed.";
    dates.add(exception.date);
    if (
      !exception.unavailable &&
      (!exception.intervals.length ||
        exception.intervals.some((interval) => !validInterval(interval)))
    )
      return "Each available-date exception needs a time interval with an end later than its start.";
  }
  return "";
}

export function availabilityFor(volunteer, event) {
  const availability = volunteer.availability || emptyAvailability();
  const exception = availability.exceptions.find(
    (item) => item.date === event.date,
  );
  let intervals;
  if (exception) {
    if (exception.unavailable)
      return {
        status: "Unavailable",
        reason: "Marked unavailable on this date.",
      };
    intervals = exception.intervals;
  } else {
    if (!availability.weekly.length)
      return {
        status: "Availability not provided",
        reason: "No confirmed weekly availability or exception for this date.",
      };
    const day = new Date(`${event.date}T12:00:00`).getDay();
    intervals = availability.weekly.filter((item) => Number(item.day) === day);
  }
  const available = intervals.some(
    (interval) =>
      validInterval(interval) &&
      interval.startTime <= event.startTime &&
      interval.endTime >= event.endTime,
  );
  return available
    ? {
        status: "Available",
        reason: exception
          ? "A date-specific interval covers the entire event."
          : "Weekly availability covers the entire event.",
      }
    : {
        status: "Unavailable",
        reason: "No available interval covers the entire event.",
      };
}

export function availabilitySummary(volunteer) {
  const availability = volunteer.availability || emptyAvailability();
  if (!availability.weekly.length && !availability.exceptions.length)
    return "Availability not provided";
  const days = [...new Set(availability.weekly.map((item) => Number(item.day)))]
    .sort((a, b) => a - b)
    .map((day) => DAYS[day].slice(0, 3));
  return [
    days.length
      ? `${days.join(", ")} · ${availability.weekly.length} time intervals`
      : "No weekly times",
    availability.exceptions.length
      ? `${availability.exceptions.length} date exceptions`
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function eligibilityFor(volunteer, role) {
  const required = role.requiredQualifications || [];
  if (role.eligibility?.trim() && !required.length)
    return {
      status: "Eligibility not confirmed",
      reason: `Eligibility not confirmed: “${role.eligibility}” has no explicit qualification tags. Edit this role to confirm its requirements.`,
    };
  const qualifications = new Set((volunteer.qualifications || []).map(tagKey));
  const missing = required.filter((tag) => !qualifications.has(tagKey(tag)));
  return missing.length
    ? {
        status: "Not qualified",
        reason: `Missing qualifications: ${missing.join(", ")}.`,
      }
    : {
        status: "Qualified",
        reason: required.length
          ? `Confirmed qualifications: ${required.join(", ")}.`
          : "No qualification requirements specified.",
      };
}
