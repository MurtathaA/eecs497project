import { emptyAvailability } from "./availability.js";
import { reconcilePublishedOverrides } from "./scheduling.js";

// Keep the v1 storage key. Normalize saved records in place by shape, without
// reseeding, guessing availability, changing IDs, or discarding assignments.
export function normalizeData(data) {
  if (!data || !Array.isArray(data.organizations))
    throw new Error("Saved organizations could not be read.");
  return {
    ...data,
    version: 2,
    organizations: data.organizations.map((org) => reconcilePublishedOverrides({
      ...org,
      events: (org.events || []).map((event) => ({
        ...event,
        excludedEventIds: event.excludedEventIds || [],
        interestedVolunteerIds: event.interestedVolunteerIds || [],
        roles: (event.roles || []).map((role) => ({
          ...role,
          requiredQualifications: role.requiredQualifications || [],
        })),
      })),
      volunteers: (org.volunteers || []).map((volunteer) => ({
        ...volunteer,
        qualifications: volunteer.qualifications || [],
        availability: volunteer.availability
          ? { ...emptyAvailability(), ...volunteer.availability }
          : emptyAvailability(),
      })),
      accounts: org.accounts || [],
      assignments: org.assignments || [],
      activity: org.activity || [],
      schedulingGroups: org.schedulingGroups || [],
      schedule: org.schedule || null,
      publishedSchedule: org.publishedSchedule || null,
    }, Object.hasOwn(org, "publishedOverrides")
      ? org.publishedOverrides
      : org.publishedSchedule?.overrides || [])),
  };
}
