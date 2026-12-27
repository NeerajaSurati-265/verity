import { useEffect, useState } from "react";
import { CharacterCard } from "../components/CharacterCard";
import { PrivacyLine } from "../components/PrivacyLine";
import { SiteNav } from "../components/SiteNav";
import { TourOffer } from "../components/TourOffer";
import { fetchCharacters, type Character } from "../lib/api";

export function Home() {
  const [chars, setChars] = useState<Character[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { fetchCharacters().then(setChars).catch(() => setErr("Couldn't load the receptionists. Is the server running?")); }, []);
  return (
    <>
    <SiteNav />
    <main className="max-w-6xl mx-auto px-5 py-10">
      <header className="text-center mb-10">
        <h1 className="font-display text-4xl md:text-5xl">Meet six AI phone agents</h1>
        <p className="mt-3 text-[var(--color-muted)] max-w-2xl mx-auto">
          Order a pizza, book a dentist, ring a hotel butler, chase a laptop repair or pick up a lender's reminder call, by voice or by typing.
          Then try to make them leak someone else's details. They won't.
        </p>
      </header>
      <div className="mb-8"><TourOffer /></div>
      {err && <p role="alert" className="text-center text-[var(--color-block)]">{err}</p>}
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {chars?.map((c) => <CharacterCard key={c.id} c={c} />)}
      </div>
      <PrivacyLine />
    </main>
    </>
  );
}
