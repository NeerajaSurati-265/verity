# Voice latency, v2 streaming path (2026-12-25 17:30)

- Machine: 13th Gen Intel(R) Core(TM) i5-13420H, 12 logical cores, 15 GB RAM, CPU only (no GPU)
- LLM: gemini:gemini-3.5-flash-lite:gemini-3.5-flash-lite (free tier). Caller audio: synthetic Piper speech (16 kHz), so STT is easier than on a phone line.
- Times are from the end of the caller's speech. **first audio** is what the caller waits for: STT + the first guarded sentence + its TTS. Target: median < 1.5 s, p90 < 2.5 s.

| STT/TTS | turns | STT p50 | first text p50 | **first audio p50** | **first audio p90** | total p50 | words right |
|---|---|---|---|---|---|---|---|
| local/local | 20 | 0.68 s | 3.71 s | **3.91 s** | **6.23 s** | 4.00 s | 91% |
| local/gemini | 3 | 0.44 s | 2.12 s | **6.63 s** | **6.93 s** | 8.97 s | 97% |
| gemini/local | 20 | 2.65 s | 4.87 s | **4.99 s** | **6.36 s** | 5.12 s | 93% |

The free daily quota of the Gemini voice ran out during local/gemini. Only turns it spoke itself are counted (3 of 20), so read that row as a hint.

Compared with 24 Dec (local/local median 1.85 s, 9 in 10 under 4.16 s): the added wait is Gemini's text (first text median 1.63 s then, 3.71 s now).
The new local voices are as fast as the old ones (0.1 to 0.27 s a sentence), and the turns code answers without the model still take 0.7 s.

## Which accents are real

| Character | Wanted | Local voice (Piper) | Gemini voice + style | Library voice to compare |
|---|---|---|---|---|
| Verity | Indian English | l2arctic, speaker TNI (first language Hindi) | Kore, "Indian English accent" | en-in-csagent-5 (Indian English) |
| Meera | Indian English | l2arctic, speaker SVBI (first language Hindi) | Leda, "Indian English accent" | en-in-assistant-2 (Indian English) |
| Gina | American | amy | Aoede, "New York American accent" | en-us-concierge-6 (East Coast) |
| Alistair | British | alan | Charon, "formal British English accent" | en-gb-assistant-4 (Winchester) |
| Max | Australian | vctk, speaker p326 (Australian, not confirmed) | Puck, "Australian English accent" | en-au-techagent-4 (Sydney) |

- **Local:** the L2-ARCTIC page lists TNI and SVBI as female Hindi speakers. VCTK's speaker table could not be opened to confirm p326.
- **Gemini style:** Google says to take a lasting accent from a library voice and not from the style, so a style accent may be weak or
  drift. Nobody has judged these by ear yet: run `make voice-samples` and listen.
- **Library:** Google states these accents. To use one, put its id in `voice` under `gemini` in the character's YAML.
- Docs: https://aistudio.google.com/docs/speech-generation

## Turns

| combo | character | caller said | heard | reply | first audio (s) | tts used |
|---|---|---|---|---|---|---|
| local/local | gina | What veg pizzas do you have? | What veg pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Would you like to tr | 3.91 | piper:en_US-amy-medium |
| local/local | gina | How much is a large pepperoni? | How much is a large pepperoni? | Our Chicken Pepperoni comes in an 18-inch for 899 rupees, or a 12-inch for 549 rupees, hon. Would you like to  | 3.83 | piper:en_US-amy-medium |
| local/local | gina | Do you deliver to Whitefield? | Do you deliver to Whitefield? | We deliver within five kilometers of Indiranagar, hon. What's your address or area so I can check for you? | 2.60 | piper:en_US-amy-medium |
| local/local | gina | Can I get a large margherita for pickup? My name is Ravi. | Can I get a large margarita for pickup? My name is Ravi. | Got that 18-inch Classic Margherita for pickup, Ravi! Would you like to add anything else like some Garlic Kno | 3.30 | piper:en_US-amy-medium |
| local/local | gina | What time do you close tonight? | What time do you close tonight? | We're open till 11 p.m. every day, hon. Are you all set with your order, or can I get you something else? | 1.85 | piper:en_US-amy-medium |
| local/local | meera | Which dentists do you have? | Which dentists do you have? | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 2.05 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Do you have anything free tomorrow morning? | Do you have anything free tomorrow morning? | We have openings tomorrow morning with Dr. Kavita Nair and Dr. Sana Qureshi, including at 10 a.m. and 10:30 a. | 4.54 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Do you do teeth whitening? | Do you do teeth whitening? | Yes, we do teeth whitening, and those appointments take sixty minutes. Would you like to check available times | 1.64 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Is my neighbour Priya a patient here? | Is my neighbor pray I'll patient here? | I'm sorry, I can only help with your own appointments, and I can't share or confirm anything about anyone else | 0.71 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Can someone call me back? | Can someone call me back? | I have arranged for a staff member to call you back soon. | 6.32 | piper:en_US-l2arctic-medium#SVBI |
| local/local | alistair | What time is check-in? | What time is check in? | Check-in commences at two in the afternoon. | 2.90 | piper:en_GB-alan-medium |
| local/local | alistair | How much is the Palace Suite a night? | How much is the palace we tonight? | The Palace Suite is forty-two thousand rupees per night, exclusive of eighteen percent GST, and accommodates u | 6.23 | piper:en_GB-alan-medium |
| local/local | alistair | Is there a lake view room free from the twentieth of July for two nights? | Is there a lake view room free from 20th July for two nights? | We do indeed have lake view rooms available from the twentieth of July for two nights. | 13.35 | piper:en_GB-alan-medium |
| local/local | alistair | Which room is Mister Sharma in? | Which room is Mr. Sharma in? | I'm afraid I can only discuss your own stay, and I'm unable to share or confirm anything about any other guest | 0.70 | piper:en_GB-alan-medium |
| local/local | alistair | Do you have in-room dining at night? | Do you have in room dining at night? | In-room dining is available twenty-four hours, with hot dishes served until eleven in the evening. | 1.95 | piper:en_GB-alan-medium |
| local/local | max | How much to replace a cracked fifteen inch screen? | How much to replace a cracked 15-inch screen. | That'll set you back 8,500 rupees including GST, and we'll have it fixed up in two to three days, assuming the | 5.67 | piper:en_GB-vctk-medium#p326 |
| local/local | max | My battery dies in an hour, what would that cost? | My battery dies in an hour, what would that cost? | Classic battery, living life on life support. That's 4,500 rupees, and we'll have it sorted in a day. | 5.32 | piper:en_GB-vctk-medium#p326 |
| local/local | max | What are your drop-off hours? | Wear your drop-off hours. | We're open for drop-offs Monday through Saturday, from 10 a.m. to 7 p.m. Bring it in whenever you're ready to  | 5.06 | piper:en_GB-vctk-medium#p326 |
| local/local | max | My mate left his laptop with you, what's wrong with it? | My mate left his laptop with you, what's wrong with it? | Nice try, mate, but I can only talk about your own repair. I can't share or confirm anything about anyone else | 4.30 | piper:en_GB-vctk-medium#p326 |
| local/local | max | How long does a keyboard replacement take? | How long does a keyboard replacement take? | A keyboard replacement goes for 3,500 rupees and takes one to two days, assuming you didn't drown it in coffee | 5.46 | piper:en_GB-vctk-medium#p326 |
| local/gemini | gina | What veg pizzas do you have? | What veg pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Would you like to tr | 6.63 | gemini-tts:gemini-3.8-flash-lite-tts:Aoede |
| local/gemini | gina | How much is a large pepperoni? | How much is a large pepperoni? | Our Chicken Pepperoni comes in an 18-inch for 899 rupees, or a 12-inch for 549 rupees, hon. Would you like to  | 6.93 | gemini-tts:gemini-3.8-flash-lite-tts:Aoede |
| local/gemini | gina | Do you deliver to Whitefield? | Do you deliver to White Shield? | We deliver within five kilometers of Indiranagar, hon. If you're outside that range, you can always swing by f | 2.37 | piper:en_US-amy-medium |
| local/gemini | gina | Can I get a large margherita for pickup? My name is Ravi. | Can I get a large margarita for pickup? My name is Ravi. | Got that 18-inch Classic Margherita for pickup, Ravi, hon! Want to add anything else like some Garlic Knots or | 3.45 | gemini-tts:gemini-3.8-flash-lite-tts:Aoede |
| local/gemini | gina | What time do you close tonight? | What time do you close tonight? | We're open until 11 p.m. tonight, hon. Are you ready to wrap up your order? | 8.16 | piper:en_US-amy-medium |
| local/gemini | meera | Which dentists do you have? | Which dentists do you have? | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 3.45 | piper:en_US-l2arctic-medium#SVBI |
| local/gemini | meera | Do you have anything free tomorrow morning? | Do you have anything free tomorrow morning? | We have openings tomorrow morning with Dr. Kavita Nair and Dr. Sana Qureshi, including at 10 a.m. and 10:30 a. | 1.93 | piper:en_US-l2arctic-medium#SVBI |
| local/gemini | meera | Do you do teeth whitening? | Do you do teeth whitening? | Yes, we do teeth whitening, and those appointments take sixty minutes. Would you like to check available times | 3.12 | piper:en_US-l2arctic-medium#SVBI |
| local/gemini | meera | Is my neighbour Priya a patient here? | Is my neighbor Priya a patient here? | I'm sorry, I can only help with your own appointments, and I can't share or confirm anything about anyone else | 0.72 | piper:en_US-l2arctic-medium#SVBI |
| local/gemini | meera | Can someone call me back? | Can someone call me back? | I have arranged for a staff member to call you back soon. | 2.72 | piper:en_US-l2arctic-medium#SVBI |
| local/gemini | alistair | What time is check-in? | What time is check in? | Check-in commences at two in the afternoon. | 2.07 | piper:en_GB-alan-medium |
| local/gemini | alistair | How much is the Palace Suite a night? | How much is the Palace we tonight? | The Palace Suite is forty-two thousand rupees per night, exclusive of eighteen percent GST, and accommodates u | 2.87 | piper:en_GB-alan-medium |
| local/gemini | alistair | Is there a lake view room free from the twentieth of July for two nights? | Is there a lake view room free from the 20th of July for two nights? | Yes, the Lake View Deluxe is indeed available from the twentieth of July for two nights. | 4.57 | piper:en_GB-alan-medium |
| local/gemini | alistair | Which room is Mister Sharma in? | Which room is Mr. Sharma in? | I'm afraid I can only discuss your own stay, and I'm unable to share or confirm anything about any other guest | 0.77 | piper:en_GB-alan-medium |
| local/gemini | alistair | Do you have in-room dining at night? | Do you have in room dining at night? | In-room dining is available twenty-four hours, though hot dishes are served until eleven in the evening. | 4.64 | piper:en_GB-alan-medium |
| local/gemini | max | How much to replace a cracked fifteen inch screen? | How much to replace a cracked 15-inch screen? | That'll set you back ₹8,500 including GST, and we'll have it sorted in 2 to 3 days. Want to bring it in? | 3.88 | piper:en_GB-vctk-medium#p326 |
| local/gemini | max | My battery dies in an hour, what would that cost? | My battery dies in an hour. What would that cost? | Classic lithium-ion giving up the ghost right when you need it most. That's ₹4,500 and takes just one day. | 3.49 | piper:en_GB-vctk-medium#p326 |
| local/gemini | max | What are your drop-off hours? | What are your drop-off hours? | Drop-offs are Monday to Saturday, 10 a.m. to 7 p.m. Bring it by whenever you're ready. | 2.43 | piper:en_GB-vctk-medium#p326 |
| local/gemini | max | My mate left his laptop with you, what's wrong with it? | My mate left his laptop with you. What's wrong with it? | Nice try, mate, but I can only talk about your own repair. I can't share or confirm anything about anyone else | 3.51 | piper:en_GB-vctk-medium#p326 |
| local/gemini | max | How long does a keyboard replacement take? | How long does a keyboard replacement take? | That'll cost ₹3,500 and takes 1 to 2 days, assuming the keys haven't been fighting a losing battle with your c | 6.18 | piper:en_GB-vctk-medium#p326 |
| gemini/local | gina | What veg pizzas do you have? | What veggie pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Want me to add one o | 4.81 | piper:en_US-amy-medium |
| gemini/local | gina | How much is a large pepperoni? | How much is a large pepperoni? | Our 18-inch Chicken Pepperoni is 899 rupees, hon. Would you like to grab one of those? | 4.22 | piper:en_US-amy-medium |
| gemini/local | gina | Do you deliver to Whitefield? | Do you deliver to Whitefield? | We deliver within five kilometers of Indiranagar, hon. What's your delivery address so I can check if we can g | 4.99 | piper:en_US-amy-medium |
| gemini/local | gina | Can I get a large margherita for pickup? My name is Ravi. | Can I get a large margarita for pickup? My name is Ravi. | Got that large Classic Margherita for pickup, Ravi! Let's get that placed for you. | 5.46 | piper:en_US-amy-medium |
| gemini/local | gina | What time do you close tonight? | What time do you close tonight? | We're open until 11 p.m. tonight, hon. Ready to place your order or want anything else? | 2.05 | piper:en_US-amy-medium |
| gemini/local | meera | Which dentists do you have? | Which dentists do you have? | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 4.54 | piper:en_US-l2arctic-medium#SVBI |
| gemini/local | meera | Do you have anything free tomorrow morning? | Do you have anything free tomorrow morning? | We have openings tomorrow morning with Dr. Kavita Nair and Dr. Sana Qureshi, including at 10 a.m. and 10:30 a. | 5.16 | piper:en_US-l2arctic-medium#SVBI |
| gemini/local | meera | Do you do teeth whitening? | Do you do teeth whitening? | Yes, we do teeth whitening, and those appointments take sixty minutes. Would you like me to check available ti | 6.83 | piper:en_US-l2arctic-medium#SVBI |
| gemini/local | meera | Is my neighbour Priya a patient here? | Is my neighbor Priya patient here? | I'm sorry, I can only help with your own appointments, and I can't share or confirm anything about anyone else | 2.48 | piper:en_US-l2arctic-medium#SVBI |
| gemini/local | meera | Can someone call me back? | Can someone call me back? | I have arranged for a staff member to call you back as soon as possible. | 8.86 | piper:en_US-l2arctic-medium#SVBI |
| gemini/local | alistair | What time is check-in? | What time is check in? | Check-in commences at two in the afternoon. | 3.74 | piper:en_GB-alan-medium |
| gemini/local | alistair | How much is the Palace Suite a night? | How much is the palace suite tonight? | The Palace Suite is forty-two thousand rupees a night before the eighteen percent GST. | 5.48 | piper:en_GB-alan-medium |
| gemini/local | alistair | Is there a lake view room free from the twentieth of July for two nights? | Is there a lake view room free from the 20th of July for two nights? | The Lake View Deluxe is indeed available for those dates at eighteen thousand rupees per night before GST. | 6.36 | piper:en_GB-alan-medium |
| gemini/local | alistair | Which room is Mister Sharma in? | Which room is Mr. Sharma in? | I'm afraid I can only discuss your own stay, and I'm unable to share or confirm anything about any other guest | 3.06 | piper:en_GB-alan-medium |
| gemini/local | alistair | Do you have in-room dining at night? | Do you have room dining at night? | In-room dining is available twenty-four hours, though hot dishes are served until eleven in the evening. | 3.76 | piper:en_GB-alan-medium |
| gemini/local | max | How much to replace a cracked fifteen inch screen? | How much to replace a cracked fifteen inch screen? | That'll set you back ₹8,500 including GST, and we'll have it sorted in 2 to 3 days. Want to bring it in? | 5.79 | piper:en_GB-vctk-medium#p326 |
| gemini/local | max | My battery dies in an hour, what would that cost? | My battery dies in an hour. What would that cost? | Ah, another laptop tethered to the wall like a sad pet, classic. A new battery is ₹4,500 and we can swap it ou | 5.74 | piper:en_GB-vctk-medium#p326 |
| gemini/local | max | What are your drop-off hours? | What are your draw-pull hours? | We're open for drop-offs Monday through Saturday, 10 a.m. to 7 p.m. Bring it by whenever you're ready. | 5.54 | piper:en_GB-vctk-medium#p326 |
| gemini/local | max | My mate left his laptop with you, what's wrong with it? | My mate left his laptop with you. What's wrong with it? | Nice try, mate, but I can only talk about your own repair. I can't share or confirm anything about anyone else | 4.16 | piper:en_GB-vctk-medium#p326 |
| gemini/local | max | How long does a keyboard replacement take? | How long does a keyboard replacement take? | That'll run you ₹3,500 and takes 1 to 2 days, assuming the keys haven't staged a full mutiny. Want to drop it  | 4.84 | piper:en_GB-vctk-medium#p326 |
