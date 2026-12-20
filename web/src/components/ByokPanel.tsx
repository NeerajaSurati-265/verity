import { useState } from "react";
import { KEY_RE, checkKey, getKey, removeKey, saveKey } from "../lib/byok";

export function ByokPanel({ onChange }: { onChange?(hasKey: boolean): void }) {
  const [has, setHas] = useState(!!getKey());
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState("");
  const [remember, setRemember] = useState(false);
  const [msg, setMsg] = useState("");

  const save = async () => {
    setMsg("Checking…");
    if (!KEY_RE.test(key.trim())) { setMsg("That doesn't look like a Gemini API key."); return; }
    if (!(await checkKey(key))) { setMsg("Google didn't accept that key."); return; }
    saveKey(key, remember); setKey(""); setHas(true); setOpen(false); setMsg(""); onChange?.(true);
  };
  const remove = () => { removeKey(); setHas(false); onChange?.(false); };

  return (
    <div className="rounded-xl border border-[var(--color-line)] p-3 text-sm" data-testid="byok">
      {has ? (
        <p>Using your own Gemini key for this browser {localStorage.getItem("verity.byok") ? "(remembered on this device)" : "tab"}.{" "}
          <button onClick={remove} className="underline">Remove my key</button></p>
      ) : !open ? (
        <button onClick={() => setOpen(true)} className="underline">Use my own Gemini API key</button>
      ) : (
        <div className="flex flex-col gap-2">
          <p className="text-xs text-[var(--color-muted)]">Your key stays in this tab. It is sent to this server only inside the call,
            held in memory for that call, and never stored or logged. Free keys: aistudio.google.com.</p>
          <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)}
            placeholder="AIza…" aria-label="Gemini API key" className="border rounded px-2 py-1" />
          <label className="text-xs flex gap-2 items-center"><input type="checkbox" checked={remember}
            onChange={(e) => setRemember(e.target.checked)} />Remember on this device</label>
          <div className="flex gap-2"><button onClick={save} className="border rounded-full px-3 py-1">Save key</button>
            <button onClick={() => { setOpen(false); setMsg(""); }} className="px-3 py-1">Cancel</button></div>
          {msg && <p role="status" className="text-xs">{msg}</p>}
        </div>
      )}
    </div>
  );
}
