import { createContext, useContext, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { createDemoData, STORAGE_KEY, uid } from "./model.js";
import { normalizeData } from "./migration.js";
import { markSchedulesForReview } from "./scheduling.js";

const StoreContext = createContext(null);
function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const saved = JSON.parse(raw);
      const normalized = normalizeData(saved);
      if (saved.version === 1) {
        try {
          if (!localStorage.getItem(`${STORAGE_KEY}-backup-v1`))
            localStorage.setItem(`${STORAGE_KEY}-backup-v1`, raw);
        } catch {
          /* Migration is still non-destructive if backup storage is full. */
        }
      }
      return { data: normalized, recoveryError: false };
    }
  } catch {
    // Leave unreadable storage intact; only an explicit reset may replace it.
    return { data: createDemoData(), recoveryError: true };
  }
  return { data: createDemoData(), recoveryError: false };
}

export function StoreProvider({ children }) {
  const [initial] = useState(loadState);
  const [data, setData] = useState(initial.data);
  const [recoveryError, setRecoveryError] = useState(initial.recoveryError);
  const [message, setMessage] = useState("");
  const [storageError, setStorageError] = useState(false);
  useEffect(() => {
    if (recoveryError) {
      setStorageError(true);
      return;
    }
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }, [data, recoveryError]);
  const updateOrganization = (id, transform, activity) => {
    const record = activity
      ? { id: uid(), text: activity, at: new Date().toISOString() }
      : null;
    setData((current) => ({
      ...current,
      organizations: current.organizations.map((org) => {
        if (org.id !== id) return org;
        const next = markSchedulesForReview(transform(org));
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
    setRecoveryError(false);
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
        recoveryError,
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
