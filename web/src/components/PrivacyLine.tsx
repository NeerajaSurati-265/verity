import { useEffect, useState } from "react";

const START = "Fictional businesses, fake data. ";
const END = " We store no audio; text transcripts are kept for 7 days, then deleted. Don't share real personal details.";
const POLICY = { deepgram: "https://developers.deepgram.com/trust-security/your-data", gemini: "https://ai.google.dev/gemini-api/terms" };

/** What happens to the visitor's voice, for the speech-to-text this server really uses. */
export function speechLine(stt: string): string {
  if (stt === "deepgram") return "When you use the microphone, your voice is sent to Deepgram, which turns it into text.";
  if (stt === "gemini") return "When you use the microphone, your voice is sent to Google Gemini, which turns it into text.";
  if (stt === "local") return "Your voice is turned into text on this server, unless you add your own Deepgram or Gemini key.";
  return "When you use the microphone, your voice may be sent to a speech service (Deepgram or Google) that turns it into text.";
}

export function useSpeech(): string {
  const [stt, setStt] = useState("");
  useEffect(() => {
    let on = true;
    fetch("/api/speech").then((r) => r.json()).then((d) => { if (on && typeof d?.stt === "string") setStt(d.stt); }).catch(() => {});
    return () => { on = false; };
  }, []);
  return stt;
}

export function PrivacyLine() {
  const stt = useSpeech();
  const policy = stt === "deepgram" || stt === "gemini" ? POLICY[stt] : null;
  return (
    <p className="text-xs text-[var(--color-muted)] text-center px-4 py-3" data-testid="privacy-line">
      {START}{speechLine(stt)}{END}
      {policy && <> <a href={policy} className="underline" target="_blank" rel="noreferrer">What {stt === "deepgram" ? "Deepgram" : "Google"} does with it</a></>}
    </p>
  );
}
