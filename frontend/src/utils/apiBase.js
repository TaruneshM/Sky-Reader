// API callers append canonical /api/... paths. A split deployment may set a public origin.
export function resolveApiBase(configured = "") {
  const base = configured.trim().replace(/\/+$/, "");
  if (!base || base === "/api") return "";
  const url = URL.canParse(base) ? new URL(base) : null;
  if (!url || !["http:", "https:"].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
    throw new Error("VITE_API_URL must be a public HTTP(S) API base.");
  }
  return url.origin + url.pathname.replace(/\/+$/, "").replace(/\/api$/, "");
}

export const API_BASE_URL = resolveApiBase(import.meta.env?.VITE_API_URL);
