/** Shown only for a character who speaks more than English. */
const NAMES: Record<string, string> = { en: "English", hi: "हिन्दी" };

export const speaksHindi = (languages?: string[]) => !!languages?.includes("hi");

export function LanguageChip({ languages }: { languages?: string[] }) {
  if (!languages || languages.length < 2) return null;
  return (
    <span data-testid="languages" className="self-start rounded-full border px-2.5 py-0.5 text-xs"
      style={{ borderColor: "var(--c-primary)", color: "var(--c-primary)" }}>
      {languages.map((l, i) => <span key={l} lang={l}>{i > 0 && " · "}{NAMES[l] ?? l}</span>)}
    </span>
  );
}
