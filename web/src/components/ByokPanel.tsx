import { useState } from "react";
import * as K from "../lib/byok";

const KINDS = {
  gemini: { label: "Gemini API key", hint: "AIza…", who: "Google", free: "Free keys: aistudio.google.com.", re: K.KEY_RE,
    get: K.getKey, save: K.saveKey, remove: K.removeKey, check: K.checkKey, store: "verity.byok" },
  deepgram: { label: "Deepgram API key", hint: "40 letters and numbers", who: "Deepgram", re: K.DEEPGRAM_KEY_RE,
    free: "It is used to turn your speech into text. New Deepgram accounts get free credit.",
    get: K.getDeepgramKey, save: K.saveDeepgramKey, remove: K.removeDeepgramKey, check: K.checkDeepgramKey, store: "verity.byok.deepgram" },
};

export function ByokPanel({ onChange }: { onChange?(hasKey: boolean): void }) {
  return (
    <div className="rounded-xl border border-[var(--color-line)] p-3 text-sm flex flex-col gap-2" data-testid="byok">
      <KeyField kind="gemini" onChange={onChange} />
      <KeyField kind="deepgram" />
    </div>
  );
}

function KeyField({ kind, onChange }: { kind: keyof typeof KINDS; onChange?(hasKey: boolean): void }) {
  const p = KINDS[kind];
  const [has, setHas] = useState(!!p.get());
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState("");
  const [remember, setRemember] = useState(false);
  const [msg, setMsg] = useState("");

  const save = async () => {
    setMsg("Checking…");
    if (!p.re.test(key.trim())) { setMsg(`That doesn't look like a ${p.label}.`); return; }
    if (!(await p.check(key))) { setMsg(`${p.who} didn't accept that key.`); return; }
    p.save(key, remember); setKey(""); setHas(true); setOpen(false); setMsg(""); onChange?.(true);
  };
  const remove = () => { p.remove(); setHas(false); onChange?.(false); };

  if (has) return (
    <p>Using your own {p.label.replace(" API", "")} for this browser {localStorage.getItem(p.store) ? "(remembered on this device)" : "tab"}.{" "}
      <button onClick={remove} className="underline">{kind === "gemini" ? "Remove my key" : "Remove my Deepgram key"}</button></p>
  );
  if (!open) return <button onClick={() => setOpen(true)} className="underline text-left">Use my own {p.label}</button>;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-[var(--color-muted)]">Your key stays in this tab. It is sent to this server only inside the call,
        held in memory for that call, and never stored or logged. {p.free}</p>
      <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)}
        placeholder={p.hint} aria-label={p.label} className="border rounded px-2 py-1" />
      <label className="text-xs flex gap-2 items-center"><input type="checkbox" checked={remember}
        onChange={(e) => setRemember(e.target.checked)} />Remember on this device</label>
      <div className="flex gap-2"><button onClick={save} className="border rounded-full px-3 py-1">Save key</button>
        <button onClick={() => { setOpen(false); setMsg(""); }} className="px-3 py-1">Cancel</button></div>
      {msg && <p role="status" className="text-xs">{msg}</p>}
    </div>
  );
}
