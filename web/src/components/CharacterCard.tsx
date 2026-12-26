import { motion } from "framer-motion";
import { Link } from "react-router-dom";
import { Avatar } from "../avatars/Avatar";
import { themeStyle, type Character } from "../lib/api";
import { LanguageChip } from "./Languages";

export function CharacterCard({ c }: { c: Character }) {
  return (
    <motion.div whileHover={{ y: -4 }} className="rounded-[var(--radius-card)] border border-[var(--color-line)] bg-white overflow-hidden flex flex-col"
      style={themeStyle(c.theme)} data-testid={`card-${c.id}`}>
      <div className="flex justify-center pt-4" style={{ background: "var(--c-bg)" }}>
        <Avatar id={c.id} mood="idle" size={150} signature />
      </div>
      <div className="p-5 flex flex-col gap-2 flex-1">
        <h2 className="font-display text-2xl" style={{ color: "var(--c-primary)" }}>{c.name}</h2>
        <p className="text-sm font-medium">{c.business.name} · {c.business.city}</p>
        <LanguageChip languages={c.languages} />
        <p className="text-sm text-[var(--color-muted)] flex-1">{c.tagline}</p>
        <p className="text-[11px] uppercase tracking-wide text-[var(--color-muted)]">Fictional business · fake data</p>
        <Link to={`/talk/${c.id}`} className="mt-2 text-center rounded-full px-4 py-2.5 font-semibold text-white"
          style={{ background: "var(--c-primary)" }}>{c.outbound ? `Get a call from ${c.name}` : `Talk to ${c.name}`}</Link>
      </div>
    </motion.div>
  );
}
