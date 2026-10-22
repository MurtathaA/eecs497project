import { createContext, useContext, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { createDemoData, STORAGE_KEY, uid } from "./model.js";

const StoreContext = createContext(null);
function loadState() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (
      saved?.version === 1 &&
      Array.isArray(saved.organizations) &&
      saved.organizations.every((org) =>
        ["events", "volunteers", "accounts", "assignments", "activity"].every(
          (key) => Array.isArray(org[key]),
        ),
      )
    )
      return saved;
  } catch {
    /* A malformed or blocked storage entry must not prevent startup. */
  }
  return createDemoData();
}

export function StoreProvider({ children }) {
  const [data, setData] = useState(loadState);
  const [message, setMessage] = useState("");
  const [storageError, setStorageError] = useState(false);
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }, [data]);
  const updateOrganization = (id, transform, activity) => {
    const record = activity
      ? { id: uid(), text: activity, at: new Date().toISOString() }
      : null;
    setData((current) => ({
      ...current,
      organizations: current.organizations.map((org) => {
        if (org.id !== id) return org;
        const next = transform(org);
        return record
          ? { ...next, activity: [record, ...next.activity].slice(0, 30) }
          : next;
      }),
    }));
  };
  const addOrganization = (organization) =>
    setData((current) => ({
      ...current,
      organizations: [...current.organizations, organization],
    }));
  const reset = () => {
    setData(createDemoData());
    setMessage(
      "Demo data reset. Your original sample organization has been restored.",
    );
  };
  return (
    <StoreContext.Provider
      value={{
        data,
        updateOrganization,
        addOrganization,
        reset,
        message,
        setMessage,
        storageError,
      }}
    >
      {children}
    </StoreContext.Provider>
  );
}
export const useStore = () => useContext(StoreContext);
export function useOrganization() {
  const { orgId } = useParams();
  return useStore().data.organizations.find((org) => org.id === orgId);
}
