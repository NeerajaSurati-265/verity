import { Link } from "react-router-dom";
import { PrivacyLine } from "../components/PrivacyLine";
import { SiteNav } from "../components/SiteNav";

const STEPS = [
  { t: "Pick a receptionist", d: "Start from Gina (orders), Meera (appointments), Alistair (hotel), Max (repairs) or Verity (accounting).", link: ["/play", "Talk to them"] },
  { t: "Describe your business", d: "One YAML file: name, hours, price list, what she may do, how callers prove who they are, and her fixed refusal lines.", link: ["/developers#characters", "See a character file"] },
  { t: "Connect your systems", d: "Every confirmed order or booking becomes a signed webhook to your system, retried until it lands, never applied twice.", link: ["/developers#webhooks", "Webhooks"] },
  { t: "Put it on your site", d: "One script tag adds a \"Talk to…\" button. Only the sites you list can show it.", link: ["/demo/glow-dental", "See it on a clinic site"] },
  { t: "Watch it work", d: "Staff see each order and booking the moment it is confirmed, and an owner dashboard counts calls, refusals and hand-overs.", link: ["/dashboard/glow", "Glow Dental dashboard"] },
];

const CHECKLIST = [
  "Business facts, prices and hours checked by a person (the receptionist only says approved facts)",
  "Refusal lines and hand-over rules agreed: when she passes a call to a person",
  "Staff sign-in on the back office and dashboard (the demo has none)",
  "Paid AI and speech providers with no-training, zero-retention terms; the provider list published",
  "India, DPDP Act 2023: a clear notice at the start of the call, a stated purpose, only the data needed, a retention period, a way for callers to ask for access, correction or deletion, a grievance contact, reasonable security safeguards and a breach-response plan",
  "Recording disclosure at the start of every call",
  "Test calls, including someone trying to get another customer's details",
];

export function TryMe() {
  return (
    <>
    <SiteNav />
    <main className="max-w-4xl mx-auto px-5 py-10">
      <p className="text-xs uppercase tracking-wide text-[var(--color-muted)]">For businesses · portfolio demo · not for sale</p>
      <h1 className="font-display text-4xl mt-1">A receptionist that keeps secrets</h1>
      <p className="mt-3 max-w-2xl">She answers, takes orders and bookings, and checks who is calling before saying anything about
        their records. Ask her about another customer and she gives the same polite sentence every time.</p>
      <ol className="mt-8 grid gap-4">
        {STEPS.map((s, i) => (
          <li key={s.t} className="rounded-2xl bg-white border border-[var(--color-line)] p-5 flex gap-4 items-start">
            <span className="font-display text-3xl text-[var(--c-primary)] w-8 shrink-0">{i + 1}</span>
            <div><h2 className="font-semibold">{s.t}</h2><p className="text-sm text-[var(--color-muted)]">{s.d}</p>
              <Link to={s.link[0]} reloadDocument={s.link[0].startsWith("/demo")} className="text-sm underline">{s.link[1]}</Link></div>
          </li>
        ))}
      </ol>
      <section className="mt-10">
        <h2 className="font-display text-2xl">What it might cost</h2>
        <p className="text-sm text-[var(--color-muted)] mb-3">Illustrative only. This is a portfolio project, not a product: nothing is for sale.</p>
        <div className="grid sm:grid-cols-3 gap-4">
          {[["Starter", "₹—", "one receptionist, web widget"], ["Busy", "₹—", "plus phone line, webhooks"], ["Group", "₹—", "several branches"]].map(([n, p, d]) => (
            <div key={n} className="rounded-2xl border border-dashed border-[var(--color-line)] p-4 bg-white">
              <p className="font-semibold">{n}</p><p className="text-2xl font-display">{p}</p><p className="text-xs text-[var(--color-muted)]">{d}</p>
              <p className="text-[11px] mt-2 uppercase tracking-wide">Not for sale</p></div>))}
        </div>
      </section>
      <section className="mt-10">
        <h2 className="font-display text-2xl">Before going live</h2>
        <p className="text-sm text-[var(--color-muted)] mb-3">A starting checklist, not legal advice.</p>
        <ul className="space-y-2">{CHECKLIST.map((c) => <li key={c} className="flex gap-2 text-sm"><span aria-hidden>☐</span>{c}</li>)}</ul>
      </section>
      <PrivacyLine />
    </main>
    </>
  );
}
