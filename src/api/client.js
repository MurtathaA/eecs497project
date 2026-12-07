// Optional API utilities. Existing localStorage workflows do not depend on Flask.
export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function createApiClient({ fetchImpl = globalThis.fetch, onUnauthorized } = {}) {
  let csrfToken = null;
  let csrfPending = null;
  const safeMethods = new Set(["GET", "HEAD", "OPTIONS", "TRACE"]);

  async function send(path, options) {
    const { responseType, ...fetchOptions } = options;
    if (typeof path !== "string" || !path.startsWith("/api/")) {
      throw new TypeError("API requests must use a same-origin /api/ path.");
    }
    const parsed = new URL(path, "http://api.local");
    if (parsed.origin !== "http://api.local" || !parsed.pathname.startsWith("/api/")) {
      throw new TypeError("API requests must stay within /api/.");
    }
    let response;
    try {
      response = await fetchImpl(path, {
        ...fetchOptions,
        credentials: "same-origin",
        mode: "same-origin",
        cache: "no-store",
        redirect: "error",
      });
    } catch {
      throw new ApiError(0, "network_error", "Unable to reach the API.");
    }
    if (response.ok && responseType === "blob") {
      if (!response.headers.get("Content-Type")?.startsWith("text/csv")) {
        throw new ApiError(response.status, "invalid_response", "The service did not return a CSV report.");
      }
      const supplied = /filename="([^"]+)"/i.exec(response.headers.get("Content-Disposition") || "")?.[1] || "report.csv";
      const filename = supplied.split(/[\\/]/).pop().replace(/[^a-zA-Z0-9_.-]/g, "_") || "report.csv";
      return { blob: await response.blob(), filename };
    }
    let data = null;
    if (response.status !== 204) {
      try {
        data = await response.json();
      } catch {
        throw new ApiError(response.status, "invalid_response", "The API returned an invalid response.");
      }
    }
    if (!response.ok) {
      const error = new ApiError(
        response.status,
        data?.error || "request_failed",
        data?.message || "API request failed.",
      );
      error.fields = data?.fields || {};
      if (error.status === 401 || error.code === "csrf_failed") csrfToken = null;
      if (error.status === 401 && error.code === "authentication_required") onUnauthorized?.(error);
      throw error;
    }
    return data;
  }

  async function getCsrfToken() {
    if (csrfToken) return csrfToken;
    if (!csrfPending) {
      csrfPending = send("/api/auth/csrf", { method: "GET" })
        .then((data) => {
          if (typeof data?.csrf_token !== "string" || !data.csrf_token) {
            throw new ApiError(0, "invalid_response", "The API did not return a CSRF token.");
          }
          csrfToken = data.csrf_token;
          return csrfToken;
        })
        .finally(() => { csrfPending = null; });
    }
    return csrfPending;
  }

  async function request(path, { method = "GET", body, headers = {}, responseType } = {}) {
    // Validate before fetching a token, including for unsafe external paths.
    const parsed = new URL(path, "http://api.local");
    if (typeof path !== "string" || !path.startsWith("/api/")
        || parsed.origin !== "http://api.local" || !parsed.pathname.startsWith("/api/")) {
      throw new TypeError("API requests must use a same-origin /api/ path.");
    }
    method = method.toUpperCase();
    const requestHeaders = new Headers(headers);
    requestHeaders.set("Accept", responseType === "blob" ? "text/csv" : "application/json");
    if (!safeMethods.has(method)) requestHeaders.set("X-CSRFToken", await getCsrfToken());
    if (body !== undefined) requestHeaders.set("Content-Type", "application/json");
    const data = await send(path, {
      method, headers: requestHeaders, responseType,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    if (method === "POST" && ["/api/auth/login", "/api/auth/register", "/api/auth/logout"].includes(parsed.pathname)) {
      csrfToken = null; // Authentication changes rotate the session CSRF secret.
    }
    return data;
  }

  return {
    request,
    download: (path) => request(path, { responseType: "blob" }),
    getCsrfToken,
    login: (email, password) => request("/api/auth/login", { method: "POST", body: { email, password } }),
    register: (fields) => request("/api/auth/register", { method: "POST", body: fields }),
    logout: () => request("/api/auth/logout", { method: "POST" }),
    currentUser: () => request("/api/auth/me"),
  };
}

export const api = createApiClient();
