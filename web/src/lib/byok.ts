/** The visitor's own Gemini key. sessionStorage by default (gone when the tab closes);
 *  localStorage only if they ask to remember it on this device. Sent only inside the call's
 *  WebSocket, never in a URL; the server keeps it in memory for that call only. */
const K = "verity.byok";
export const KEY_RE = /^AIza[0-9A-Za-z_-]{35}$/;

export function getKey(): string | null {
  return sessionStorage.getItem(K) ?? localStorage.getItem(K);
}
export function saveKey(key: string, remember: boolean) {
  removeKey();
  (remember ? localStorage : sessionStorage).setItem(K, key.trim());
}
export function removeKey() {
  sessionStorage.removeItem(K);
  localStorage.removeItem(K);
}
export async function checkKey(key: string): Promise<boolean> {
  if (!KEY_RE.test(key.trim())) return false;
  const r = await fetch("/api/byok/check", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key: key.trim() }) });
  return r.ok && (await r.json()).ok === true;
}
