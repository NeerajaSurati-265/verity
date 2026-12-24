import { useState } from "react";
import { Tour } from "./Tour";

const SEEN = "verity.tour.seen";
const seen = () => { try { return localStorage.getItem(SEEN) === "1"; } catch { return true; } };
const markSeen = () => { try { localStorage.setItem(SEEN, "1"); } catch { /* private mode: just offer again */ } };

/** The guided tour: offered once on a first visit, always available from the button after that. */
export function TourOffer() {
  const [offer, setOffer] = useState(() => !seen());
  const [open, setOpen] = useState(false);
  const start = () => { markSeen(); setOffer(false); setOpen(true); };
  return (
    <>
      {offer ? (
        <div role="region" aria-label="Guided tour" data-testid="tour-offer"
          className="mx-auto max-w-xl rounded-2xl bg-[var(--color-ink)] text-[var(--color-paper)] px-5 py-4 flex flex-wrap items-center gap-x-5 gap-y-3">
          <p className="flex-1 min-w-[14rem] text-sm">First time here? See an order, a trick question and the results in 60 seconds.</p>
          <div className="flex gap-2 text-sm">
            <button onClick={start} className="rounded-full bg-[var(--color-paper)] text-[var(--color-ink)] font-semibold px-4 py-2">Take the tour</button>
            <button onClick={() => { markSeen(); setOffer(false); }} className="rounded-full px-3 py-2 underline underline-offset-4">No thanks</button>
          </div>
        </div>
      ) : (
        <p className="text-center"><button onClick={start} className="text-sm underline underline-offset-4">Take the 60-second tour</button></p>
      )}
      {open && <Tour onClose={() => setOpen(false)} />}
    </>
  );
}
