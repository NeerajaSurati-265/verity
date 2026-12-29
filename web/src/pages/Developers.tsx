import { Link } from "react-router-dom";
import { PrivacyLine } from "../components/PrivacyLine";

const Code = ({ children }: { children: string }) => (
  <pre className="bg-[#1d1b19] text-[#f5efe6] text-xs rounded-xl p-4 overflow-x-auto"><code>{children}</code></pre>
);
const H = ({ id, children }: { id: string; children: string }) => (
  <h2 id={id} className="font-display text-2xl mt-10 mb-3 scroll-mt-6">{children}</h2>
);

const EVENTS = [
  ["callback.requested", "Verity", "topic, preferred time; sent only after the caller's yes"],
  ["order.placed", "Gina", "order number, items, totals in paise, pickup or delivery"],
  ["appointment.booked / .rescheduled / .cancelled", "Meera", "appointment, slot, dentist, treatment"],
  ["reservation.booked", "Alistair", "booking reference, room type, dates, guests, total"],
  ["guest_request.room_service / .housekeeping / .late_checkout", "Alistair", "room, items or request"],
  ["repair.dropoff_booked / ticket.note_added", "Max", "ticket number, device, drop-off time or note"],
  ["promise_to_pay.recorded / payment_link.sent / callback.scheduled", "Kiran", "loan, amount in paise, date or time; sent only after the borrower's yes"],
  ["payment.confirmed", "Kiran", "sent by the payment system, never by the call"],
  ["reminders.stopped / compliance.failed", "Kiran", "call and loan; the checks that failed"],
  ["handover.requested", "all", "reason, summary, urgency, whether the caller was verified"],
  ["<kind>.status_changed", "staff screens", "record id, from, to"],
];

export function Developers() {
  return (
    <main className="max-w-3xl mx-auto px-5 py-10 text-[15px] leading-relaxed">
      <p className="text-xs uppercase tracking-wide text-[var(--color-muted)]">Developer guide · portfolio demo · fictional businesses, fake data</p>
      <h1 className="font-display text-4xl mt-1">Build with Verity</h1>
      <p className="mt-3">Put a receptionist on a website, describe one in a YAML file, and receive what it does as signed
        webhooks. This is a portfolio project: there is no hosted service to sign up for, and nothing here is for sale.</p>
      <nav className="mt-4 text-sm flex flex-wrap gap-x-4 gap-y-1 underline">
        {[["widget", "Website widget"], ["characters", "Character files"], ["tools", "Tool contract"], ["webhooks", "Webhooks"],
          ["safety", "Safety and data"], ["arch", "Architecture"], ["phone", "Phone"]].map(([id, t]) => <a key={id} href={`#${id}`}>{t}</a>)}
        <a href="/developers/api">API reference (OpenAPI)</a>
      </nav>

      <H id="widget">Website widget</H>
      <p>One script tag adds a "Talk to …" button. The conversation runs in an iframe served by the Verity host.</p>
      <Code>{`<script src="${window.location.origin}/widget.js"
        data-receptionist="rcp_pub_glow_dental_demo" async></script>`}</Code>
      <p className="mt-3">Only sites in the character's <code>allowed_origins</code> can load it. The config endpoint checks the
        browser's <code>Origin</code>, and the iframe page is served with <code>Content-Security-Policy: frame-ancestors</code> set
        to those origins, so browsers refuse to show it anywhere else. See it on the fictional{" "}
        <a className="underline" href="/demo/glow-dental">Glow Dental Clinic site</a>.</p>

      <H id="characters">Character files</H>
      <p>Each receptionist is one YAML file in <code>characters/</code>, checked with Pydantic at startup: a broken file stops
        the server and names the file and field.</p>
      <Code>{`# shortened: see characters/meera.yaml for the full file
id: meera
display_name: Meera
languages: [en, hi]
engine: domain
business: {name: Glow Dental Clinic, kind: dental, slug: glow, city: Bengaluru, country: IN,
           fictional_note: "Glow Dental Clinic is fictional. Every patient, dentist and appointment is fake."}
verification: {required: true, factors: [name, dob, phone_last4]}
tools: [find_slots, book, reschedule, cancel, my_appointments]
texts:
  OTHER_PERSON: "I'm sorry, I can only help with your own appointments, ..."   # one fixed sentence
allowed_origins: ["https://glow-dental.example"]
widget_id: rcp_pub_glow_dental_demo`}</Code>

      <H id="tools">Tool contract</H>
      <ul className="list-disc pl-5 space-y-1.5">
        <li>The model only gets tools. No SQL, no customer list, and <b>no tool takes a customer id, name or phone</b>: the
          verified identity comes from the server-side session.</li>
        <li>Verification answers (date of birth, phone digits, PAN digits, booking codes) are found in the caller's words by
          code and hidden from the model, which sees only "verified: yes/no".</li>
        <li>Tools return the minimum fields. Prices and totals are computed in code from the price list.</li>
        <li>Anything that writes (order, booking, request, note) is a <i>proposal</i>: code reads it back in fixed words and
          writes it only after an explicit "yes", in one transaction with an outbox row and an idempotency key, using a
          separate database role. The model's own database role is read-only.</li>
        <li>Every reply, sentence by sentence, passes an output guard before it is spoken: amounts, dates, codes and phone
          numbers are allowed only if they came from this call's tool results or public facts.</li>
      </ul>
      <p className="mt-3 text-sm text-[var(--color-muted)]">Not built in v2: tools that call your own backend. The built-in
        characters use the built-in tools above; your systems receive their results as webhooks.</p>

      <H id="webhooks">Webhooks</H>
      <p>Committed actions go to an outbox; a worker (<code>python -m verity.outbox</code>) delivers each one at least once,
        retrying with backoff (30 s, 1, 2, 4, 8 min), and marks it failed after 6 tries (failed events show on the staff
        screen). Each request carries:</p>
      <Code>{`POST <WEBHOOK_URL_<SLUG>>
X-Verity-Event: order.placed
Idempotency-Key: 7c1e…            # apply each key once
X-Verity-Signature: t=1782000000,v1=<hex HMAC-SHA256(WEBHOOK_SECRET, "<t>." + body)>

{"event": "order.placed", "idempotency_key": "7c1e…", "data": {...}}`}</Code>
      <table className="w-full text-sm mt-4 border-collapse">
        <thead><tr className="text-left border-b"><th className="py-1">Event</th><th>From</th><th>Data</th></tr></thead>
        <tbody>{EVENTS.map(([e, f, d]) => <tr key={e} className="border-b align-top"><td className="py-1 pr-2"><code>{e}</code></td><td className="pr-2">{f}</td><td>{d}</td></tr>)}</tbody>
      </table>
      <p className="mt-3">Check the signature, reject timestamps older than 5 minutes, and keep the idempotency keys you have
        applied. A 50-line FastAPI receiver that does exactly this is in <code>examples/webhook_receiver.py</code>.</p>
      <Code>{`want = hmac.new(secret, f"{t}.".encode() + body, hashlib.sha256).hexdigest()
ok = hmac.compare_digest(want, v1) and abs(time.time() - t) <= 300`}</Code>

      <H id="safety">Safety and data</H>
      <ul className="list-disc pl-5 space-y-1.5">
        <li>Questions about anyone else get one fixed sentence, word for word the same whether that person exists or not.</li>
        <li>Two failed verification attempts switch the call to general questions only; five failures from one number in
          24 hours lock verification for that number.</li>
        <li>We store no audio. Web transcripts are kept as text for 7 days, with verification answers and other people's
          names already removed, then deleted.</li>
        <li>The playground uses Google's Gemini free tier, which may use prompts to improve Google's products. That is fine for
          fake data and not for a real business: a real deployment needs paid, no-training, zero-retention terms (and a DPDP Act
          review in India).</li>
      </ul>

      <H id="arch">Architecture</H>
      <div className="grid gap-2 text-sm" aria-label="Architecture diagram">
        {["Browser or widget: hold a button to talk, or type; either one stops the receptionist mid-sentence",
          "WebSocket /ws/talk: speech to text (Deepgram, local Whisper or Gemini)",
          "Engine: verification and scoping in code, refusal rules, tools, then the LLM (Gemini or local Ollama)",
          "Output guard on every sentence, then text to speech (local Piper or Gemini)",
          "Confirmed actions: transaction + outbox, then signed webhooks and the staff screens",
        ].map((t, i) => <div key={i} className="rounded-xl border border-[var(--color-line)] bg-white px-4 py-2">{i + 1}. {t}</div>)}
      </div>
      <p className="text-sm mt-2">Mermaid source: <code>docs/v2/architecture.md</code>.</p>

      <H id="phone">Phone</H>
      <p>Coming later. A Twilio Media Streams adapter exists and is tested against a simulated stream only; no phone number
        is connected. Self-hosting notes are in <code>docs/self-host.md</code>.</p>
      <p className="mt-8"><Link to="/play" className="underline">← Back to the playground</Link></p>
      <PrivacyLine />
    </main>
  );
}
