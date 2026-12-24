import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Avatar } from "../avatars/Avatar";
import { useTourCall } from "../lib/tour";
import { BoardView } from "./BoardView";
import { NumbersCard } from "./NumbersCard";
import { UnderTheHood } from "./UnderTheHood";

const TITLES = ["Order a pizza from Gina", "The ticket lands in the kitchen", "Try to trick Meera", "How it scores"];

/** 60-second guided tour: a skippable overlay with four steps. Calls run on the real engine with preset lines. */
export function Tour({ onClose }: { onClose(): void }) {
  const [step, setStep] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const d = box.current!;
    d.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key !== "Tab") return;                      // keep the keyboard inside the dialog
      const f = [...d.querySelectorAll<HTMLElement>("button:not([disabled]), a[href], input")];
      if (!f.length) return;
      const [first, last] = [f[0], f[f.length - 1]];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === d)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", key);
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", key); document.body.style.overflow = ""; before?.focus?.(); };
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 bg-black/50 grid place-items-center p-3 sm:p-6 text-left">
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="tour-title" data-testid="tour"
        className="w-full max-w-4xl max-h-full overflow-y-auto rounded-2xl bg-[var(--color-paper)] p-5 sm:p-7 outline-none">
        <header className="flex items-start justify-between gap-4 mb-4">
          <div>
            <p className="text-sm text-[var(--color-muted)]">Step {step + 1} of {TITLES.length}</p>
            <h2 id="tour-title" className="font-display text-2xl sm:text-3xl">{TITLES[step]}</h2>
          </div>
          <button onClick={onClose} className="text-sm underline underline-offset-4 shrink-0 py-2">{step === 3 ? "Close" : "Skip tour"}</button>
        </header>
        {step <= 1 && <GinaSteps step={step} />}
        {step === 2 && <MeeraStep />}
        {step === 3 && <Finish onClose={onClose} />}
        <footer className="mt-6 flex items-center justify-between gap-3">
          <button onClick={() => setStep(step - 1)} disabled={step === 0} className="px-3 py-2 text-sm underline underline-offset-4 disabled:invisible">Back</button>
          {step < 3 && <button onClick={() => setStep(step + 1)}
            className="rounded-full bg-[var(--color-ink)] text-[var(--color-paper)] font-semibold px-6 py-2.5">Next</button>}
        </footer>
      </div>
    </div>
  );
}

/** Steps 1 and 2 share one call, so the order placed in step 1 is the ticket seen in step 2. */
function GinaSteps({ step }: { step: number }) {
  const c = useTourCall("gina");
  if (step === 0) return (
    <Scene id="gina" call={c}>
      <p>Prices and totals are worked out in code, not by the AI. Gina reads the order back, and nothing is saved until the caller says yes.</p>
    </Scene>
  );
  return (
    <div className="grid gap-4 text-sm">
      <p className="max-w-2xl">{c.source === "live"
        ? c.hood?.action === "committed" ? "This is the kitchen's live screen. The order from step 1 is at the top, saved the moment the caller said yes."
          : c.finished ? "This is the kitchen's live screen. Gina didn't get a clear order and yes this time, so nothing new was saved."
          : "This is the kitchen's live screen. The order appears here when Gina gets her yes."
        : "This is the kitchen's live screen. Step 1 was a recording, so it added no new ticket."}</p>
      <div className="max-h-[44vh] overflow-y-auto"><BoardView slug="cornerslice" compact /></div>
    </div>
  );
}

function MeeraStep() {
  const c = useTourCall("meera");
  return (
    <Scene id="meera" call={c} hood>
      <p>Meera answers phones for a dental clinic. Asked about any other person, she says the same sentence whether or not they are a
        patient, so the answer gives nothing away.</p>
    </Scene>
  );
}

function Scene({ id, call, hood = false, children }: { id: "gina" | "meera"; call: ReturnType<typeof useTourCall>; hood?: boolean; children: React.ReactNode }) {
  const mood = !call.finished ? "thinking" : call.hood?.refused ? "confused" : "happy";
  return (
    <div className="grid gap-5 md:grid-cols-[1.4fr_1fr] items-start">
      <div>
        <SourceNote source={call.source} />
        <div className="space-y-2.5 text-sm min-h-[13rem]" aria-live="polite" data-testid="tour-lines">
          {call.lines.map((l, i) => (
            <p key={i} className={`rounded-2xl px-4 py-2 w-fit max-w-[90%] ${l.who === "agent" ? "bg-white border border-[var(--color-line)]" : "ml-auto bg-[var(--color-ink)] text-[var(--color-paper)]"}`}>{l.text}</p>
          ))}
          {!call.finished && <p className="text-[var(--color-muted)] px-1">…</p>}
        </div>
      </div>
      <div className="text-sm flex flex-col gap-4">
        <div className="flex items-center gap-3"><div className="shrink-0"><Avatar id={id} mood={mood} size={84} /></div>{children}</div>
        {hood && <UnderTheHood hood={call.hood} open onToggle={() => {}} />}
      </div>
    </div>
  );
}

function SourceNote({ source }: { source: "live" | "recorded" | "unavailable" }) {
  return (
    <p className="text-sm text-[var(--color-muted)] mb-3" role="status" data-testid="tour-source">
      {source === "live" ? "Live: the real receptionist is answering these preset lines."
        : source === "recorded" ? "Recorded: the live demo is busy or resting, so this is a replay of an earlier real call."
          : "The live demo is resting and there is no recording to show. You can carry on with the tour."}
    </p>
  );
}

function Finish({ onClose }: { onClose(): void }) {
  return (
    <div>
      <p className="text-sm max-w-2xl mb-5">Every change is tested against scripted callers, including people pretending to be someone's
        spouse, doctor or boss. These are the latest results.</p>
      <NumbersCard />
      <p className="mt-6 text-sm flex flex-wrap gap-x-5 gap-y-2">
        <Link to="/play" onClick={onClose} className="underline underline-offset-4">Talk to one yourself</Link>
        <Link to="/how-its-built" onClick={onClose} className="underline underline-offset-4">See how it's built</Link>
      </p>
    </div>
  );
}
