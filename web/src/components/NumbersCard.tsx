import { headline, NOT_YET, NUMBERS, type Numbers } from "../lib/numbers";

export function NumbersCard({ numbers = NUMBERS }: { numbers?: Numbers }) {
  return (
    <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-5" data-testid="numbers">
      {headline(numbers).map((h) => (
        <div key={h.label} className="flex flex-col">
          <dt className="text-sm text-[var(--color-muted)]">{h.label}</dt>
          <dd className={h.value === NOT_YET ? "text-base italic text-[var(--color-muted)] py-1.5" : "font-display text-3xl tabular-nums"}>{h.value}</dd>
          <dd className="text-xs text-[var(--color-muted)]">{h.note}</dd>
        </div>
      ))}
    </dl>
  );
}
