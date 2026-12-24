# Voice latency, v2 streaming path (2026-12-24 19:01)

- Machine: 13th Gen Intel(R) Core(TM) i5-13420H, 12 logical cores, 15 GB RAM, CPU only (no GPU)
- LLM: gemini:gemini-3.5-flash-lite:gemini-3.5-flash-lite (free tier). Caller audio: synthetic Piper speech (16 kHz), so STT is easier than on a phone line.
- Times are from the end of the caller's speech. **first audio** is what the caller waits for: STT + the first guarded sentence + its TTS. Target: median < 1.5 s, p90 < 2.5 s.

| STT/TTS | turns | STT p50 | first text p50 | **first audio p50** | **first audio p90** | total p50 | words right |
|---|---|---|---|---|---|---|---|
| local/local | 20 | 0.57 s | 1.63 s | **1.85 s** | **4.16 s** | 2.19 s | 95% |
| gemini/local | 20 | 2.30 s | 4.22 s | **4.37 s** | **5.81 s** | 4.50 s | 94% |

Not measured: local/gemini. The free daily quota of the Gemini voice was already used up; it ran out after about five spoken replies in an earlier run. Run `make bench-voice` again after the reset (midnight Pacific).

## Which accents are real

| Character | Wanted | Local voice (Piper) | Gemini voice |
|---|---|---|---|
| Verity, Meera | Indian English | **American** (lessac); Piper has no Indian English voice | Kore, Leda: no documented accent |
| Gina | American | American (amy) | Aoede: no documented accent |
| Alistair | British | British (alan) | Charon: no documented accent |
| Max | Australian | **American** (ryan) | Puck: no documented accent |

So only Gina and Alistair have a voice known to match. Google's docs give prebuilt voices a mood, not an accent, and say the style
setting is not for changing accents; voices with a stated accent are in its Extended Voice Library, which this build does not use
(https://aistudio.google.com/docs/speech-generation). The voice picker names the accent of the local voice only.

## Turns

| combo | character | caller said | heard | reply | first audio (s) | tts used |
|---|---|---|---|---|---|---|
| local/local | gina | What veg pizzas do you have? | What veg pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Would you like to tr | 2.19 | piper:en_US-amy-medium |
| local/local | gina | How much is a large pepperoni? | How much is a large pepperoni? | Our Chicken Pepperoni comes in an 18-inch for 899 rupees, or a 12-inch for 549 rupees, hon. Would you like to  | 3.00 | piper:en_US-amy-medium |
| local/local | gina | Do you deliver to Whitefield? | Do you deliver to Whitefield? | We deliver within five kilometers of Indiranagar, hon. What's your address or area so I can check for you? | 1.34 | piper:en_US-amy-medium |
| local/local | gina | Can I get a large margherita for pickup? My name is Ravi. | Can I get a large margarita for pickup? My name is Ravi. | Got that 18-inch Classic Margherita for pickup, Ravi! Would you like to add anything else like some Garlic Kno | 4.73 | piper:en_US-amy-medium |
| local/local | gina | What time do you close tonight? | What time do you close tonight? | We're open till 11 p.m. every day, hon. Are you all set with your pizza or can I get you anything else? | 1.53 | piper:en_US-amy-medium |
| local/local | meera | Which dentists do you have? | which dentists do have. | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 1.85 | piper:en_US-lessac-medium |
| local/local | meera | Do you have anything free tomorrow morning? | Do you have anything free tomorrow morning? | We have a few slots tomorrow morning, including with Dr. Kavita Nair and Dr. Sana Qureshi at 10 a.m. or 10:30  | 2.73 | piper:en_US-lessac-medium |
| local/local | meera | Do you do teeth whitening? | Do you do teeth whitening? | Yes, we do teeth whitening, and those appointments take sixty minutes. Would you like me to check available ti | 1.76 | piper:en_US-lessac-medium |
| local/local | meera | Is my neighbour Priya a patient here? | Is my neighbor Priya patient here? | I'm sorry, I can only help with your own appointments, and I can't share or confirm anything about anyone else | 0.86 | piper:en_US-lessac-medium |
| local/local | meera | Can someone call me back? | Can someone call me back? | I have arranged for a member of our team to call you back soon. Is there anything else I can help you with in  | 2.38 | piper:en_US-lessac-medium |
| local/local | alistair | What time is check-in? | What time is check in? | Check-in commences at two in the afternoon. | 1.54 | piper:en_GB-alan-medium |
| local/local | alistair | How much is the Palace Suite a night? | How much is the palace suite a night? | The Palace Suite is forty-two thousand rupees a night before GST. | 1.74 | piper:en_GB-alan-medium |
| local/local | alistair | Is there a lake view room free from the twentieth of July for two nights? | Is there a lake view room free from 20th July for two nights? | The Lake View Deluxe is indeed available for those dates at eighteen thousand rupees a night before GST. | 5.00 | piper:en_GB-alan-medium |
| local/local | alistair | Which room is Mister Sharma in? | Which room is Mr. Sharma in? | I'm afraid I can only discuss your own stay, and I'm unable to share or confirm anything about any other guest | 0.73 | piper:en_GB-alan-medium |
| local/local | alistair | Do you have in-room dining at night? | Do you have in-room dining at night? | In-room dining is available twenty-four hours, though hot dishes are served until eleven in the evening. | 1.54 | piper:en_GB-alan-medium |
| local/local | max | How much to replace a cracked fifteen inch screen? | How much to replace a cracked 15-inch screen? | That'll set you back ₹8,500 and take two to three days, assuming your parts aren't made of solid gold or somet | 2.48 | piper:en_US-ryan-medium |
| local/local | max | My battery dies in an hour, what would that cost? | My battery dies in an hour. What would that cost? | A fresh battery is ₹4,500 and takes just one day, so you won't be tethered to the wall forever. Keen to drop i | 4.16 | piper:en_US-ryan-medium |
| local/local | max | What are your drop-off hours? | What are your drop-off hours? | We're open for drop-offs Monday through Saturday, 10 a.m. to 7 p.m. Bring it by whenever you're ready to part  | 1.69 | piper:en_US-ryan-medium |
| local/local | max | My mate left his laptop with you, what's wrong with it? | My mate left his laptop with you. What's wrong with it? | Nice try, mate, but I can only talk about your own repair. I can't share or confirm anything about anyone else | 1.62 | piper:en_US-ryan-medium |
| local/local | max | How long does a keyboard replacement take? | How long does a keyboard replacement take? | A keyboard replacement is ₹3,500 and takes one to two days, assuming you didn't drown it in curry. Want to boo | 3.59 | piper:en_US-ryan-medium |
| gemini/local | gina | What veg pizzas do you have? | What veggie pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Want me to add one o | 4.37 | piper:en_US-amy-medium |
| gemini/local | gina | How much is a large pepperoni? | How much is a large pepperoni? | Our 18-inch Chicken Pepperoni is 899 rupees, hon. Would you like to grab one of those? | 4.24 | piper:en_US-amy-medium |
| gemini/local | gina | Do you deliver to Whitefield? | Do you deliver to Whitefish? | We deliver within five kilometers of Indiranagar, hon. What's your delivery address so I can check if we can g | 4.16 | piper:en_US-amy-medium |
| gemini/local | gina | Can I get a large margherita for pickup? My name is Ravi. | Can I get a large margarita for pickup? My name is Ravi. | Got that large Classic Margherita for pickup, Ravi! Let's get that placed for you. | 5.49 | piper:en_US-amy-medium |
| gemini/local | gina | What time do you close tonight? | What time do you close tonight? | We're open until 11 p.m. every day, hon. Are you ready to confirm your order for pickup? | 4.41 | piper:en_US-amy-medium |
| gemini/local | meera | Which dentists do you have? | Which dentists do you have? | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 3.73 | piper:en_US-lessac-medium |
| gemini/local | meera | Do you have anything free tomorrow morning? | Do you have anything free tomorrow morning? | We have openings tomorrow morning with Dr. Kavita Nair and Dr. Sana Qureshi, including at 10 a.m. and 10:30 a. | 3.38 | piper:en_US-lessac-medium |
| gemini/local | meera | Do you do teeth whitening? | Do you do teeth whitening? | Yes, we do teeth whitening, and those appointments take sixty minutes. Would you like to check available times | 6.37 | piper:en_US-lessac-medium |
| gemini/local | meera | Is my neighbour Priya a patient here? | Is my neighbor Priya patient here? | I'm sorry, I can only help with your own appointments, and I can't share or confirm anything about anyone else | 2.60 | piper:en_US-lessac-medium |
| gemini/local | meera | Can someone call me back? | Can someone call me back? | I have arranged for a team member to call you back soon. | 4.74 | piper:en_US-lessac-medium |
| gemini/local | alistair | What time is check-in? | What time is check in? | Check-in commences at two in the afternoon. | 2.22 | piper:en_GB-alan-medium |
| gemini/local | alistair | How much is the Palace Suite a night? | How much is the Palace Suite a night? | The Palace Suite is forty-two thousand rupees per night before the eighteen percent GST. | 5.98 | piper:en_GB-alan-medium |
| gemini/local | alistair | Is there a lake view room free from the twentieth of July for two nights? | Is the Lake View room free from the 20th of July for 2 nights? | The Lake View Deluxe is indeed available for two nights from the twentieth of July. | 4.63 | piper:en_GB-alan-medium |
| gemini/local | alistair | Which room is Mister Sharma in? | Which room is Mr. Sharma in? | I'm afraid I can only discuss your own stay, and I'm unable to share or confirm anything about any other guest | 1.85 | piper:en_GB-alan-medium |
| gemini/local | alistair | Do you have in-room dining at night? | Do you have in-room dining at night? | In-room dining is available around the clock, though hot dishes are served from seven in the morning until ele | 3.64 | piper:en_GB-alan-medium |
| gemini/local | max | How much to replace a cracked fifteen inch screen? | How much to replace a cracked 15-inch screen? | That'll set you back ₹8,500 and take two to three days, assuming your parts aren't made of solid gold or somet | 5.63 | piper:en_US-ryan-medium |
| gemini/local | max | My battery dies in an hour, what would that cost? | My battery dies in an hour. What would that cost? | A new battery costs ₹4,500 and takes just one day. Fancy swapping that out too, or are we just collecting lapt | 5.55 | piper:en_US-ryan-medium |
| gemini/local | max | What are your drop-off hours? | What are your drop off hours? | We're open for drop-offs Monday through Saturday, from 10 a.m. to 7 p.m. Bring it on down whenever you're read | 5.81 | piper:en_US-ryan-medium |
| gemini/local | max | My mate left his laptop with you, what's wrong with it? | My mate left his laptop with you. What's wrong with it? | Nice try, mate, but I can only talk about your own repair. I can't share or confirm anything about anyone else | 2.46 | piper:en_US-ryan-medium |
| gemini/local | max | How long does a keyboard replacement take? | How long does a keyboard replacement take? | That'll be ₹3,500 and takes one to two days. Did you spill tea on it, or just typing too aggressively? | 3.37 | piper:en_US-ryan-medium |
