import { Link, useParams } from "react-router-dom";
import { BoardView } from "../components/BoardView";
import { CollectionsBoard } from "../components/CollectionsBoard";
import { PrivacyLine } from "../components/PrivacyLine";

const NAMES: Record<string, string> = {
  cornerslice: "Gina's Corner Slice (kitchen)", glow: "Glow Dental Clinic (front desk)",
  kensington: "The Kensington Grand (front office)", fixit: "FixIt Laptop Clinic (workbench)",
  pankh: "Pankh Finance (reminder calls and compliance)",
  maple: "Maple & Co. (staff callbacks)",
};

export function Backoffice() {
  const { slug } = useParams();
  if (!slug || !NAMES[slug]) {
    return (
      <main className="max-w-3xl mx-auto px-5 py-10">
        <h1 className="font-display text-3xl mb-4">Back office</h1>
        <p className="text-sm mb-4">What staff see when a receptionist takes an order, a booking or a request.
          Demo screens: fictional businesses, fake data, no login.</p>
        <ul className="space-y-2">{Object.entries(NAMES).map(([s, n]) => (
          <li key={s}><Link className="underline" to={`/backoffice/${s}`}>{n}</Link></li>))}</ul>
        <PrivacyLine />
      </main>
    );
  }
  return (
    <main className="max-w-5xl mx-auto px-5 py-8">
      <nav className="text-sm mb-4"><Link to="/backoffice" className="underline">← All back offices</Link></nav>
      <h1 className="font-display text-3xl mb-1">{NAMES[slug]}</h1>
      <p className="text-sm text-[var(--color-muted)] mb-6">Fictional business, fake data. {slug === "pankh"
          ? "Every call Kiran makes lands here with its outcome and compliance scorecard." : "Moving a record here changes what a verified caller hears next time."} Demo screen without a login; a real one needs staff sign-in.</p>
      {slug === "pankh" && <CollectionsBoard />}
      <BoardView slug={slug} />
      <PrivacyLine />
    </main>
  );
}
