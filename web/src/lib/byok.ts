/** The visitor's own Gemini key, and optionally a Deepgram key for listening. sessionStorage by default (gone when the tab closes);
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
  return check({ key: key.trim() });
}
async function check(body: object): Promise<boolean> {
  const r = await fetch("/api/byok/check", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body) });
  return r.ok && (await r.json()).ok === true;
}

const D = "verity.byok.deepgram";
export const DEEPGRAM_KEY_RE = /^[0-9a-f]{40}$/;
export const getDeepgramKey = (): string | null => sessionStorage.getItem(D) ?? localStorage.getItem(D);
export function saveDeepgramKey(key: string, remember: boolean) {
  removeDeepgramKey();
  (remember ? localStorage : sessionStorage).setItem(D, key.trim());
}
export function removeDeepgramKey() {
  sessionStorage.removeItem(D);
  localStorage.removeItem(D);
}
export async function checkDeepgramKey(key: string): Promise<boolean> {
  return DEEPGRAM_KEY_RE.test(key.trim()) && check({ key: key.trim(), provider: "deepgram" });
}
