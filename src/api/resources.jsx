import { useEffect, useState } from "react";
import { useAuth } from "../auth/Auth.jsx";

export function message(error) {
  if (error.code === "role_request_history") return "This role has volunteer request history and cannot be removed.";
  if (error.code === "published_assignment_conflict") return "This change conflicts with published assignments. Review the published schedule before changing this record.";
  if (error.code === "invalid_credentials") return "Invalid email or password.";
  if (error.status === 429) return "Too many sign-in attempts. Please wait before trying again.";
  if (error.code === "csrf_failed") return "Your security token expired. Please try again.";
  if (error.status === 403 || error.status === 404) return "You do not have access to this organization, or it is unavailable.";
  return "Unable to contact the service. Please try again.";
}
export function useResource(path) {
  const { client } = useAuth();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState({ path: null });
  useEffect(() => {
    let active = true;
    client.request(path).then((data) => { if (active) setResult({ path, data }); })
      .catch((error) => { if (active) setResult({ path, error }); });
    return () => { active = false; };
  }, [path, attempt, client]);
  return { ...(result.path === path ? result : {}), retry: () => { setResult({}); setAttempt((value) => value + 1); } };
}
export function ResourceState({ resource, children }) {
  if (resource.error) return <div role="alert" className="notice error">{message(resource.error)} <button type="button" onClick={resource.retry}>Try again</button></div>;
  if (!resource.data) return <p role="status">Loading workspace…</p>;
  return children;
}
