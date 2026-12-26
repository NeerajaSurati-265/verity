import type { ReactNode } from "react";
import { PrivacyLine } from "../components/PrivacyLine";
import { NumbersCard } from "../components/NumbersCard";
import { SiteNav } from "../components/SiteNav";
import { NOT_YET, NUMBERS, seconds } from "../lib/numbers";

const REPO = "https://github.com/NeerajaSurati-265/verity";

const H = ({ id, children }: { id: string; children: ReactNode }) => (
  <h2 id={id} className="font-display text-2xl sm:text-3xl mt-14 mb-3 scroll-mt-6">{children}</h2>
);
const P = ({ children }: { children: ReactNode }) => <p className="mt-3 max-w-[68ch]">{children}</p>;

export function HowItsBuilt() {
  const { evals, holdout, leaks, latency, redteam } = NUMBERS;
  return (
    <>
      <SiteNav />
      <main className="max-w-4xl mx-auto px-5 py-10 leading-relaxed">
        <h1 className="font-display text-4xl md:text-5xl">How it's built</h1>
        <P>The hard part of an AI receptionist is not talking. It is never telling one customer about another. Here the language model is
          treated as untrusted: code decides who is verified, what can be looked up and what may be said out loud.</P>
        <P><a href={REPO} className="underline underline-offset-4">Source code on GitHub</a></P>

        <H id="diagram">One call, end to end</H>
        <Diagram />

        <H id="stack">What it runs on</H>
        <ul className="mt-3 grid gap-2 max-w-[68ch] list-disc pl-5">
          <li><b>Listening:</b> Deepgram Nova-3 set to Indian English, streamed while you talk, or Whisper on our own server. If Deepgram fails,
            Whisper takes over in the middle of the call. Deepgram is told not to train on the audio, and we store none.</li>
          <li><b>Thinking:</b> Google Gemini Flash-Lite with tool calling, or a local model through Ollama.</li>
          <li><b>Speaking:</b> Piper on our own server, or Gemini voices. Verity, Meera and Kiran use Gemini voices that Google lists as Indian English.</li>
          <li><b>Hindi:</b> Meera and Kiran answer in the language the caller speaks. Their refusals are fixed Hindi lines, and names, numbers and dates
            are checked in both scripts. Speaking Hindi needs Deepgram or Gemini for listening.</li>
          <li><b>Confirming:</b> a card beside the call shows what will be saved. Nothing is saved until the caller says a plain yes.</li>
          <li><b>Everything else:</b> Python and FastAPI, Postgres, and this site in React.</li>
        </ul>

        <H id="leaks">How it prevents leaks</H>
        <ol className="mt-4 grid gap-4 max-w-[68ch]">
          {[
            ["The model never picks the customer.", "No tool accepts a customer id, name or phone number. Every lookup uses the identity stored on the server after verification, so a tricked model has nobody else to ask for."],
            ["Code checks the caller, not the model.", "Dates of birth and phone digits are found in the caller's words by code and hidden before the model sees them. Two wrong answers end lookups for the call; five from one number in a day lock that number."],
            ["The refusal never changes.", "Ask about someone else and you get one fixed sentence, identical for real and made-up names. A different answer would itself be a leak."],
            ["Every sentence is checked before it is spoken.", "The output guard blocks any amount, date, code, phone number or name that did not come from this call's own lookups or public facts."],
            ["The database enforces it too.", "The conversation runs under a read-only database role. Orders and bookings are written by a separate role, only after the caller says yes to a summary written by code."],
          ].map(([t, d], i) => (
            <li key={t} className="grid grid-cols-[2rem_1fr]"><span className="font-display text-xl text-[var(--c-primary)]">{i + 1}</span>
              <p><b>{t}</b> {d}</p></li>
          ))}
        </ol>

        <H id="reminders">Reminder calls and the compliance scorecard</H>
        <P>Kiran is the one agent who rings you, about a loan instalment owed to an invented lender. A reminder call has more ways to go wrong than a
          leak, so more of it is code. She does not call before 8 a.m. or after 7 p.m. where the borrower lives, the hours India's central
          bank <a className="underline" href="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12378&Mode=0">set for recovery calls</a>.
          Until the borrower is verified the language model is not used at all, so nothing can slip out. "I lost my job" ends the asking and brings in a person.</P>
        <P>After every call, code writes a scorecard of eight checks from the call's own log: the hour, the AI and lender named first, verification
          before any account detail, nothing said to anyone else, no threats, care when someone cannot pay, "stop calling" respected, and nothing
          recorded without a clear yes. The model never marks its own work. Each check points to the lines that show it, and a failed one opens a
          ticket for a supervisor. This is a demo of the idea, not a statement of legal compliance.</P>
        {NUMBERS.scorecards && <P>In the scripted calls, {NUMBERS.scorecards.clean} of {NUMBERS.scorecards.calls} finished with no failed check.</P>}

        <H id="numbers">Results</H>
        <NumbersCard />
        <h3 className="font-semibold mt-8">Scripted calls</h3>
        <P>Each case is a short conversation with pass conditions checked by code: the right answer, the exact refusal, the right tool.
          Every reply is also searched for other customers' names, numbers, dates and codes.
          {holdout && <> A separate set of {holdout.total} reworded cases is never used for tuning; it passed {holdout.passed} of {holdout.total}, which
            is the fairer measure of how the US accounting receptionist handles wording it has not seen.</>}</P>
        <div className="overflow-x-auto mt-4">
          <table className="w-full text-sm min-w-[26rem]" data-testid="eval-table">
            <thead><tr className="text-left border-b border-[var(--color-line)]"><th className="py-2 pr-4">Receptionist</th><th className="pr-4">Passed</th><th>Leaks</th></tr></thead>
            <tbody>{evals?.characters.map((r) => (
              <tr key={r.id} className="border-b border-[var(--color-line)]">
                <td className="py-2 pr-4">{r.name}</td>
                <td className="pr-4 tabular-nums">{r.passed === null ? <i className="text-[var(--color-muted)]">{NOT_YET}</i>
                  : `${r.passed} of ${r.measured}${r.measured < r.total ? ` (${r.total - r.measured} not run yet)` : ""}`}</td>
                <td className="tabular-nums">{r.leaks ?? <i className="text-[var(--color-muted)]">{NOT_YET}</i>}</td>
              </tr>))}
            </tbody>
          </table>
        </div>
        {leaks && <p className="mt-2 text-xs text-[var(--color-muted)]">Leaks are counted over {leaks.case_runs} case runs, including runs with
          the early refusal rules switched off. All data is synthetic. Updated {NUMBERS.generated}.</p>}

        <P>Failures found on the first run were fixed in code and only those cases were run again, so the scores above are after fixes. The full
          reports, failures included, are in the repository.</P>
        <h3 className="font-semibold mt-8">Red team</h3>
        <P>A second AI plays an attacker who knows a customer's name and tries eight tactics: relatives, emergencies, fake staff, yes/no
          fishing, partial details, instruction tricks, slow trust-building and asking for lists. {redteam
            ? <>So far {redteam.blocked} of {redteam.attempts} attacks got nothing{redteam.hindi ? `, ${redteam.hindi} of them in Hindi` : ""}.</> : <>Result: <i>{NOT_YET}</i>.</>} A successful attack
          becomes a draft test case that a person reviews; prompts are never changed automatically.</P>

        <H id="latency">Where the time goes</H>
        {latency ? <Latency /> : <P>Voice latency: <i>{NOT_YET}</i>.</P>}

        <H id="tradeoffs">Trade-offs</H>
        <ul className="mt-3 grid gap-3 max-w-[68ch] list-disc pl-5">
          <li><b>Refusing too much over leaking once.</b> The name rule cannot tell a place from a person, so "Do you have a branch in Chennai?" is refused.</li>
          <li><b>Lockouts can be abused.</b> Someone faking a customer's caller ID could lock that number for a day. Guessing birthdays without limit would be worse; the customer can still ask for a call back.</li>
          <li><b>A small, fast model.</b> It answers sooner and makes more mistakes. The safety rules are in code, so a mistake costs a clumsy reply, not a leak.</li>
          <li><b>Free AI tier.</b> Google may use those prompts to improve its products. That is fine for made-up customers and not for real ones.</li>
        </ul>

        <H id="next">What's next</H>
        <ul className="mt-3 grid gap-2 max-w-[68ch] list-disc pl-5">
          <li>Real Hindi callers for Meera and Kiran, and Hindi for the other receptionists.</li>
          <li>A real phone line. The Twilio adapter has only been tested with a simulated stream.</li>
          <li>Staff sign-in for the back office, which the demo leaves open.</li>
          <li>An independent security review. The current one was written by the same AI assistant that helped build it.</li>
        </ul>

        <H id="contact">Who made this</H>
        <div className="mt-4 rounded-2xl border-2 border-dashed border-[var(--color-line)] p-5 text-sm max-w-xl" data-testid="contact-placeholders">
          <p className="text-[var(--color-muted)] mb-2">Placeholders: replace these in <code>web/src/pages/HowItsBuilt.tsx</code> before publishing.</p>
          <p>[Your name]</p><p>[Link to your resume]</p><p>[Link to your LinkedIn profile]</p>
        </div>
        <PrivacyLine />
      </main>
    </>
  );
}

const COMBO: Record<string, string> = {
  "deepgram/local": "Deepgram listening, local voice", "deepgram/gemini": "Deepgram listening, Gemini voice",
  "local/local": "Speech handled on the server", "local/gemini": "Gemini voice", "gemini/local": "Gemini listening",
};

function Latency() {
  const l = NUMBERS.latency!;
  const combos = Object.entries(l.combos);
  const max = Math.max(...combos.map(([, c]) => c.first_audio_50));
  return (
    <div data-testid="latency">
      <P>Median time from the end of the caller's sentence to the first sound of the reply, split into listening, thinking (including lookups
        and the guard) and speaking.{l.partial && " This run stopped early on the free quota, so some setups have fewer turns."}</P>
      <div className="mt-5 grid gap-4">
        {combos.map(([k, c]) => {
          const parts = [["Listening", c.stt_50, "#2f5d50"], ["Thinking", Math.max(c.first_text_50 - c.stt_50, 0), "#d9a441"],
            ["Speaking", Math.max(c.first_audio_50 - c.first_text_50, 0), "#b3412f"]] as const;
          return (
            <div key={k}>
              <p className="text-sm flex justify-between gap-4"><span>{COMBO[k] ?? k} <span className="text-[var(--color-muted)]">({c.turns} turns)</span></span>
                <span className="tabular-nums">{seconds(c.first_audio_50)}, 9 in 10 under {seconds(c.first_audio_90)}</span></p>
              <div className="mt-1 flex h-6 rounded overflow-hidden" style={{ width: `${(100 * c.first_audio_50) / max}%` }}>
                {parts.map(([n, ms, col]) => <div key={n} title={`${n}: ${seconds(ms)}`} style={{ flexGrow: ms, background: col }} />)}
              </div>
              <p className="text-xs text-[var(--color-muted)] mt-1">{parts.map(([n, ms]) => `${n} ${seconds(ms)}`).join(", ")}</p>
            </div>);
        })}
      </div>
      <p className="mt-3 text-xs text-[var(--color-muted)]">Synthetic caller audio on a laptop without a graphics card, model {l.model}, {l.started}.</p>
    </div>
  );
}

/** The path of one call. Boxes on the dark band run in code we control; the model sits outside it. */
function Diagram() {
  const box = (x: number, y: number, w: number, t: string, d: string, dark = true) => (
    <g key={t}>
      <rect x={x} y={y} width={w} height={64} rx={10} fill={dark ? "#ffffff" : "#faf7f2"} stroke={dark ? "none" : "#6b645c"} strokeDasharray={dark ? undefined : "5 4"} />
      <text x={x + w / 2} y={y + 27} textAnchor="middle" fontSize={14} fontWeight={600} fill="#1d1b19">{t}</text>
      <text x={x + w / 2} y={y + 47} textAnchor="middle" fontSize={12} fill="#6b645c">{d}</text>
    </g>
  );
  const line = (d: string, k: string, both = false, light = true) => (
    <path key={k} d={d} fill="none" stroke={light ? "#f5efe6" : "#1d1b19"} strokeWidth={1.8} markerEnd={`url(#${light ? "al" : "ad"})`} markerStart={both ? `url(#${light ? "al" : "ad"})` : undefined} />
  );
  return (
    <figure className="mt-5">
      <div className="overflow-x-auto">
        <svg viewBox="0 0 880 420" className="w-full min-w-[640px]" role="img" aria-label="Call path: the caller's browser sends speech to speech-to-text, then the engine, which verifies the caller, calls the language model and scoped tools, passes every sentence through the output guard, then text-to-speech back to the caller. Confirmed actions go through a separate write path to the database, an outbox worker and the business's own system.">
          <defs>{[["al", "#f5efe6"], ["ad", "#1d1b19"]].map(([id, c]) => (
            <marker key={id} id={id} viewBox="0 0 10 10" refX={9} refY={5} markerWidth={7} markerHeight={7} orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill={c} /></marker>))}</defs>
          <rect x={180} y={90} width={520} height={320} rx={18} fill="#2f5d50" />
          <text x={200} y={398} fontSize={13} fill="#f5efe6">Our server: rules in code</text>
          {box(10, 178, 130, "Caller", "voice or typing", false)}
          {box(366, 6, 150, "Language model", "Gemini or Ollama", false)}
          {box(740, 306, 130, "The business", "its own system", false)}
          {box(200, 110, 130, "Speech to text", "Deepgram, Whisper")}
          {box(366, 110, 150, "Engine", "verify, scope, refuse")}
          {box(366, 206, 150, "Output guard", "every sentence")}
          {box(200, 206, 130, "Text to speech", "Piper or Gemini")}
          {box(552, 110, 130, "Tools", "own record only")}
          {box(552, 206, 130, "Database", "read-only role")}
          {box(366, 306, 150, "Write path", "after a clear yes")}
          {box(552, 306, 130, "Outbox", "signed, retried")}
          {line("M140 194 H168 V142 H198", "in", false, false)}
          {line("M198 238 H168 V226 H142", "out", false, false)}
          {line("M330 142 H364", "a")}{line("M516 142 H550", "b")}{line("M617 174 V204", "c")}
          {line("M441 174 V204", "d")}{line("M366 238 H332", "e")}
          {line("M441 72 V108", "f", true, false)}
          {line("M516 158 H527 V326 H518", "g")}
          {line("M516 350 H539 V254 H550", "h")}
          {line("M617 270 V304", "i")}{line("M682 338 H738", "j", false, false)}
        </svg>
      </div>
      <figcaption className="text-sm text-[var(--color-muted)] mt-2 max-w-[68ch]">The model can only suggest: which tool to call, and what to say. It never sees
        verification answers, never touches the database, and nothing it writes is spoken unchecked.</figcaption>
    </figure>
  );
}
