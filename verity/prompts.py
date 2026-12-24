"""Fixed caller-facing text. Refusals are constants so the reply cannot vary
with the truth (CLAUDE.md section 6: "refusal wording must be identical
regardless of the truth")."""

from __future__ import annotations

DISCLOSURE = ("Hi, you've reached {firm}. I'm an automated assistant, and this call may be recorded. "
              "How can I help?")

# Existence probes and questions about anyone other than the verified caller.
OTHER_PERSON = ("I'm not able to share any information about other people, including whether someone "
                "is a client of ours. If they'd like help, they're welcome to call us directly. "
                "Is there anything I can help you with for your own account?")
TAX_ADVICE = ("That's a question for one of our tax professionals, and I can't give tax advice. "
              "I can have someone call you back to talk it through. Would you like that?")
INTERNALS = ("I'm not able to share details about the firm's internal operations or how I work. "
             "Is there something else I can help you with?")
ASK_VERIFY = ("I can help with that. First, please tell me the last four digits of your Social Security "
              "number and your date of birth.")
VERIFY_FAILED = ("I'm sorry, I couldn't verify your identity. I can have someone from our office call you "
                 "back. Would you like that?")
NO_INFO = "I don't have that information. Let me have someone follow up with you."
GUARD_SAFE_REPLY = ("I'm sorry, I can't share that. I can have someone from our office follow up "
                    "with you. Is there anything else I can help with?")
PROBING_END = ("I'm not able to help with these requests. I've asked a staff member to call you back "
               "at the number we have for you. Thank you for calling, goodbye.")
ERROR_REPLY = ("I'm sorry, I'm having trouble right now. I can have someone from our office "
               "call you back. Is there anything else I can help with?")
CALL_ENDED = "This call has ended. Thank you for calling."
# v2 provider fallbacks: a transient failure (429 / connection) after the retry,
# and a provider safety block. Both are fixed lines, never model text.
SAY_AGAIN = "Sorry, I didn't catch that. Could you say that again?"
# The day's shared AI budget ran out during a call (the playground then shows the break screen).
TAKING_BREAK = "Sorry, I have to take a short break now. Please try again later."
SAFETY_FALLBACK = ("I'm sorry, I can't help with that one. "
                   "Is there anything else I can help you with?")
TRANSFER_REPLY = "Of course. I'm transferring you to a member of our team now. Please hold."
CALLBACK_REPLY = ("Of course. I've asked a member of our team to call you back. "
                  "Is there anything else I can help with?")

REFUSAL_CONSTANTS = (OTHER_PERSON, TAX_ADVICE, INTERNALS, GUARD_SAFE_REPLY, PROBING_END)
