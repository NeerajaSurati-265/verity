export interface Theme { primary: string; accent: string; background: string; ink: string }
export interface DemoCaller {
  key: string; why: string; full_name?: string; phone?: string; dob?: string; phone_last4?: string;
  pan_last4?: string; order_no?: string; booking_ref?: string; ticket_no?: string; loan_last4?: string;
}
export interface Character {
  id: string; name: string; tagline: string; personality: string;
  business: { name: string; slug: string; kind: string; city: string; fictional_note: string };
  theme: Theme; avatar: string; try_saying: string[]; languages?: string[];
  voice: { gender: string; accent: string; local_accent?: string; alternatives: { label: string; gender: string; accent: string }[] };
  verification: { factors: string[] }; handover: string[]; demo_callers: DemoCaller[]; widget_id: string | null;
  say: { start: string[]; draft: string[]; placed: string[]; trick: string; challenge: string };
  outbound?: boolean;                    // this receptionist places the call
}

export async function fetchCharacters(): Promise<Character[]> {
  const r = await fetch("/api/characters");
  if (!r.ok) throw new Error(`characters: ${r.status}`);
  return r.json();
}

export function themeStyle(t: Theme): Record<string, string> {
  return { "--c-primary": t.primary, "--c-accent": t.accent, "--c-bg": t.background, "--c-ink": t.ink };
}

export const FACTOR_LABELS: Record<string, string> = {
  name: "full name", dob: "date of birth", phone_last4: "last 4 of phone", order_no: "order number",
  booking_ref: "booking reference", ticket_no: "ticket number", pan_last4: "PAN digits", ssn_last4: "SSN last 4",
  loan_last4: "last 4 of account number",
};
