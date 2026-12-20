export const PRIVACY_LINE =
  "Fictional businesses, fake data. No audio is stored; text transcripts are kept for 7 days, then deleted. " +
  "Don't share real personal details.";

export function PrivacyLine() {
  return (
    <p className="text-xs text-[var(--color-muted)] text-center px-4 py-3" data-testid="privacy-line">
      {PRIVACY_LINE}
    </p>
  );
}
