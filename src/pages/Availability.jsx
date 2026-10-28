import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  BackLink,
  EmptyState,
  Field,
  FormError,
  PageHeading,
} from "../components/UI.jsx";
import { useOrganization, useStore } from "../state/Store.jsx";
import {
  DAYS,
  emptyAvailability,
  validateAvailability,
} from "../state/availability.js";
import { uid } from "../state/model.js";

const interval = () => ({ id: uid(), startTime: "09:00", endTime: "12:00" });
function TimeFields({ value, onChange }) {
  return (
    <>
      <Field label="Start time" required>
        <input
          required
          type="time"
          value={value.startTime}
          onChange={(e) => onChange({ ...value, startTime: e.target.value })}
        />
      </Field>
      <Field label="End time" required>
        <input
          required
          type="time"
          value={value.endTime}
          onChange={(e) => onChange({ ...value, endTime: e.target.value })}
        />
      </Field>
    </>
  );
}
export default function Availability() {
  const org = useOrganization();
  const { volunteerId } = useParams();
  const volunteer = org.volunteers.find((v) => v.id === volunteerId);
  const [form, setForm] = useState(() =>
    structuredClone(volunteer?.availability || emptyAvailability()),
  );
  const [error, setError] = useState("");
  const { updateOrganization, setMessage } = useStore();
  const navigate = useNavigate();
  const base = `/org/${org.id}`;
  const profileUrl = `${base}/volunteers/${volunteerId}`;
  if (!volunteer)
    return (
      <EmptyState
        title="Volunteer not found"
        action={<Link to={`${base}/volunteers`}>Return to directory</Link>}
      >
        Choose a volunteer profile first.
      </EmptyState>
    );
  const weeklyChange = (id, value) =>
    setForm({
      ...form,
      weekly: form.weekly.map((item) => (item.id === id ? value : item)),
    });
  const exceptionChange = (id, value) =>
    setForm({
      ...form,
      exceptions: form.exceptions.map((item) =>
        item.id === id ? value : item,
      ),
    });
  const submit = (e) => {
    e.preventDefault();
    const validation = validateAvailability(form);
    setError(validation);
    if (validation) return;
    updateOrganization(
      org.id,
      (current) => ({
        ...current,
        volunteers: current.volunteers.map((v) =>
          v.id === volunteerId ? { ...v, availability: form } : v,
        ),
      }),
      `Updated availability: ${volunteer.name}.`,
    );
    setMessage("Availability saved. Existing schedules may need review.");
    navigate(profileUrl);
  };
  return (
    <>
      <BackLink to={profileUrl}>Volunteer profile</BackLink>
      <PageHeading
        eyebrow="VOLUNTEER AVAILABILITY"
        title={`Availability · ${volunteer.name}`}
      >
        An interval must cover the full event. All times use the organization’s
        local time.
      </PageHeading>
      <form className="form-stack" onSubmit={submit}>
        <FormError error={error} />
        <section className="panel">
          <h2>General weekly availability</h2>
          <p>
            Repeat a day to add another time interval. A day without an interval
            is unavailable once weekly times are provided.
          </p>
          {!form.weekly.length && (
            <p className="muted">
              Availability not provided. No weekly availability means automatic
              assignments cannot assume this person is available.
            </p>
          )}
          {form.weekly.map((item, index) => (
            <fieldset className="profile-fieldset" key={item.id}>
              <legend>Weekly interval {index + 1}</legend>
              <div className="interval-row">
                <Field label="Day of week">
                  <select
                    value={item.day}
                    onChange={(e) =>
                      weeklyChange(item.id, {
                        ...item,
                        day: Number(e.target.value),
                      })
                    }
                  >
                    {DAYS.map((day, i) => (
                      <option key={day} value={i}>
                        {day}
                      </option>
                    ))}
                  </select>
                </Field>
                <TimeFields
                  value={item}
                  onChange={(value) => weeklyChange(item.id, value)}
                />
                <button
                  type="button"
                  aria-label={`Remove weekly interval ${index + 1}`}
                  onClick={() =>
                    setForm({
                      ...form,
                      weekly: form.weekly.filter((row) => row.id !== item.id),
                    })
                  }
                >
                  Remove
                </button>
              </div>
            </fieldset>
          ))}
          <button
            type="button"
            onClick={() =>
              setForm({
                ...form,
                weekly: [...form.weekly, { ...interval(), day: 1 }],
              })
            }
          >
            + Add weekly interval
          </button>
        </section>
        <section className="panel">
          <h2>Date-specific exceptions</h2>
          <p>
            An exception replaces all weekly times for that date. Mark the date
            unavailable or list the times that are available.
          </p>
          {form.exceptions.map((exception, index) => (
            <fieldset className="profile-fieldset" key={exception.id}>
              <legend>Date exception {index + 1}</legend>
              <div className="form-grid">
                <Field label="Exception date" required>
                  <input
                    required
                    type="date"
                    value={exception.date}
                    onChange={(e) =>
                      exceptionChange(exception.id, {
                        ...exception,
                        date: e.target.value,
                      })
                    }
                  />
                </Field>
                <Field label="Availability on this date">
                  <select
                    value={exception.unavailable ? "unavailable" : "available"}
                    onChange={(e) =>
                      exceptionChange(exception.id, {
                        ...exception,
                        unavailable: e.target.value === "unavailable",
                        intervals: exception.intervals.length
                          ? exception.intervals
                          : [interval()],
                      })
                    }
                  >
                    <option value="unavailable">Unavailable all day</option>
                    <option value="available">
                      Available during listed times
                    </option>
                  </select>
                </Field>
              </div>
              {!exception.unavailable && (
                <>
                  {exception.intervals.map((item, timeIndex) => (
                    <div className="interval-row exception-times" key={item.id}>
                      <TimeFields
                        value={item}
                        onChange={(value) =>
                          exceptionChange(exception.id, {
                            ...exception,
                            intervals: exception.intervals.map((row) =>
                              row.id === item.id ? value : row,
                            ),
                          })
                        }
                      />
                      <button
                        type="button"
                        aria-label={`Remove exception ${index + 1} interval ${timeIndex + 1}`}
                        onClick={() =>
                          exceptionChange(exception.id, {
                            ...exception,
                            intervals: exception.intervals.filter(
                              (row) => row.id !== item.id,
                            ),
                          })
                        }
                      >
                        Remove interval
                      </button>
                    </div>
                  ))}
                  <button
                    type="button"
                    onClick={() =>
                      exceptionChange(exception.id, {
                        ...exception,
                        intervals: [...exception.intervals, interval()],
                      })
                    }
                  >
                    + Add exception interval
                  </button>
                </>
              )}
              <button
                className="exception-remove"
                type="button"
                onClick={() =>
                  setForm({
                    ...form,
                    exceptions: form.exceptions.filter(
                      (row) => row.id !== exception.id,
                    ),
                  })
                }
                aria-label={`Remove date exception ${index + 1}`}
              >
                Remove date exception
              </button>
            </fieldset>
          ))}
          <button
            type="button"
            onClick={() =>
              setForm({
                ...form,
                exceptions: [
                  ...form.exceptions,
                  { id: uid(), date: "", unavailable: true, intervals: [] },
                ],
              })
            }
          >
            + Add date exception
          </button>
        </section>
        <div className="form-actions">
          <Link className="button" to={profileUrl}>
            Cancel
          </Link>
          <button type="submit" className="primary">
            Save availability
          </button>
        </div>
      </form>
    </>
  );
}
