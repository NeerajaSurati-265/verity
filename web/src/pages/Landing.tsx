import { Link } from "react-router-dom";
import { Avatar } from "../avatars/Avatar";
import { NumbersCard } from "../components/NumbersCard";
import { PrivacyLine } from "../components/PrivacyLine";
import { SiteNav } from "../components/SiteNav";
import { TourOffer } from "../components/TourOffer";

const CAST = ["verity", "gina", "meera", "alistair", "max", "kiran"];

export function Landing() {
  return (
    <>
      <SiteNav />
      <main className="max-w-6xl mx-auto px-5 pt-12 pb-6">
        <header className="max-w-3xl">
          <h1 className="font-display text-4xl md:text-6xl leading-[1.08]">AI receptionists that keep other people's secrets</h1>
          <p className="mt-5 text-lg text-[var(--color-muted)] max-w-2xl">
            They answer the phone, take orders and bookings, and check who is calling before they say anything about a record.
          </p>
        </header>

        <div className="mt-10 grid gap-5 md:grid-cols-2">
          <section aria-labelledby="door-demo" className="rounded-[var(--radius-card)] bg-[#f0d48f] p-6 sm:p-8 flex flex-col">
            <div className="grid grid-cols-6 max-w-lg mb-6 [&_svg]:w-full [&_svg]:h-auto" aria-hidden>
              {CAST.map((id) => <Avatar key={id} id={id} mood="idle" size={92} />)}
            </div>
            <h2 id="door-demo" className="font-display text-3xl">Demo</h2>
            <p className="mt-2 mb-6 flex-1">Talk or type to six invented agents: a pizzeria, a dentist, a hotel, a laptop repair shop,
              an accountant, and a lender's reminder caller who rings you. Then try to trick one of them.</p>
            <Link to="/play" className="self-start rounded-full bg-[var(--color-ink)] text-white font-semibold px-6 py-3">Open the demo</Link>
          </section>

          <section aria-labelledby="door-try" className="rounded-[var(--radius-card)] bg-white border border-[var(--color-line)] p-6 sm:p-8 flex flex-col">
            <ul className="mb-6 text-sm divide-y divide-[var(--color-line)] border-y border-[var(--color-line)]">
              <li className="py-2.5">What she may say, and what she must never say</li>
              <li className="py-2.5">How callers prove who they are</li>
              <li className="py-2.5">What to check before going live</li>
            </ul>
            <h2 id="door-try" className="font-display text-3xl">Try me</h2>
            <p className="mt-2 mb-6 flex-1">Run a small business? See the five steps to set up a receptionist like this, where your orders and
              bookings would go, and what it takes to do it responsibly.</p>
            <Link to="/try-me" className="self-start rounded-full bg-[var(--color-ink)] text-white font-semibold px-6 py-3">Read the business guide</Link>
          </section>
        </div>

        <div className="mt-8"><TourOffer /></div>

        <section aria-labelledby="numbers" className="mt-14 border-t border-[var(--color-line)] pt-8">
          <h2 id="numbers" className="font-display text-2xl mb-5">What the tests say</h2>
          <NumbersCard />
          <p className="mt-6 text-sm"><Link to="/how-its-built" className="underline underline-offset-4">How it's built and tested</Link></p>
        </section>
        <PrivacyLine />
      </main>
    </>
  );
}
