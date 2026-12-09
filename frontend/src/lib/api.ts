// Thin fetch helpers. Every call returns parsed JSON or throws an Error with a readable message.
async function parse(res: Response) {
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = data?.detail ?? data?.error ?? res.statusText;
    throw new Error(typeof detail === "string" ? detail : "Request failed");
  }
  return data;
}

export const api = {
  get: (url: string) => fetch(url).then(parse),
  send: (method: string, url: string, body?: unknown) =>
    fetch(url, {
      method,
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    }).then(parse),
  post: (url: string, body: unknown = {}) => api.send("POST", url, body),
  put: (url: string, body: unknown) => api.send("PUT", url, body),
  patch: (url: string, body: unknown) => api.send("PATCH", url, body),
  del: (url: string) => api.send("DELETE", url),
  upload: (url: string, form: FormData) => fetch(url, { method: "POST", body: form }).then(parse),
};

export const money = (n: number | null | undefined) => (n == null ? "--" : "$" + Math.round(n).toLocaleString("en-US"));

export const clock = (at: number | string) => {
  const d = typeof at === "number" ? new Date(at * 1000) : new Date(at);
  return d.toLocaleTimeString("en-US", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
};

/** "now", "4 min ago", "2 h ago". Both times are in seconds. */
export const ago = (at: number, now: number) => {
  const s = Math.max(0, now - at);
  if (s < 50) return "now";
  if (s < 3570) return `${Math.max(1, Math.round(s / 60))} min ago`;
  return `${Math.round(s / 3600)} h ago`;
};

export const day = (at: string) =>
  new Date(at).toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });

export const CATEGORY_LABEL: Record<string, string> = {
  collectible_card: "Card",
  stunt_jump: "Stunt jump",
  wildlife: "Wildlife",
  hidden_package: "Package",
  fence: "Fence",
  shop: "Shop",
  gym: "Gym",
  atm: "ATM",
  landmark: "Landmark",
  activity: "Activity",
  other: "Other",
};

export const categoryLabel = (c: string) => CATEGORY_LABEL[c] ?? c.replace(/_/g, " ");
