# Voice latency, v2 streaming path (2026-12-26 15:24)

- Machine: 13th Gen Intel(R) Core(TM) i5-13420H, 12 logical cores, 15 GB RAM, CPU only (no GPU)
- LLM: gemini:gemini-3.5-flash-lite:gemini-3.5-flash-lite (free tier). Caller audio: synthetic Piper speech (16 kHz), so STT is easier than on a phone line.
- Audio is played in real time. Times start when the caller stops talking, so they include the pause that ends a turn (0.7 s of quiet in the browser, or Deepgram's own signal). Runs before 26 Dec left that pause out. **first audio** is what the caller waits for. Target: median < 1.5 s, p90 < 2.5 s.

| STT/TTS | measured | turns | STT p50 | first text p50 | **first audio p50** | **first audio p90** | total p50 | words right |
|---|---|---|---|---|---|---|---|---|
| local/local | 2026-12-26 02:18 | 20 | 1.92 s | 6.09 s | **6.25 s** | **9.10 s** | 6.33 s | 93% |
| deepgram/local | 2026-12-26 15:19 | 20 | 0.60 s | 1.51 s | **1.68 s** | **2.29 s** | 1.84 s | 97% |
| deepgram/gemini | 2026-12-26 15:24 | 3 | 0.62 s | 1.55 s | **4.41 s** | **5.03 s** | 6.56 s | 100% |

"first text" is mostly Gemini's own speed, which changes from minute to minute on the free tier. Compare the setups by the STT column; do not read the whole difference in first audio as a gain from the speech engine.

## Where the wait goes (deepgram/local, median ms, turns that asked the model)

| Stage | before (8 turns) | now (18 turns) |
|---|---|---|
| caller stops -> words ready | 955 | 602 |
| checks in code before the model | 1 | 1 |
| our own requests-per-minute wait | 0 | 0 |
| model request -> first token (all rounds) | 898 | 835 |
| tools | 0 | 0 |
| first token -> first whole sentence | 118 | 106 |
| output guard | 1 | 1 |
| speech for the first sentence | 168 | 120 |
| **first audio** | **2137** | **1713** |

Medians of each stage do not add up exactly to the median of the whole. Model rounds per turn: 1.38 before, 1.39 now.

What changed (26 Dec 2026):
- Deepgram's end-of-speech pause is 300 ms, not 500 (its docs suggest 300 to 500 for conversations), and its EU endpoint is used, which is nearer to India than the global one. Dictated numbers, half sentences and a bare yes or no still wait for the longer pause.
- The connection to Gemini stays open between turns and is opened during the greeting (about 40 ms a turn, 150 ms on the first).
- The start of a long first sentence is played while the rest is synthesised (local voices), and voices are loaded when the server starts.
- "One moment" is said after 1.5 s, not 0.7 s: it played in most turns and pushed the real answer back.

What is left is mostly the model: the free Flash-Lite tier needs about a second for its first word, and a turn that looks something up asks it twice.

## Speech-to-text accuracy

The 12 recordings in models/test_wavs, whole file at once, 2026-12-26. "Indian" is the same lines said by the local Indian-accented voice, which says them a little differently each run. All of it is generated speech: a real voice in a real room scores lower.

| Engine | American voice | Indian-accented voice | time per utterance, median (max) |
|---|---|---|---|
| faster-whisper:base.en:int8 | 99.1% | 86.7% | 0.42 s (0.48) |
| faster-whisper:small.en:int8 | 99.4% | 88.3% | 1.19 s (1.29) |
| deepgram:nova-3:en-IN | 99.1% | 93.5% | 0.61 s (1.83) |

- `small.en` stays under 2 s per short utterance, so it is the default local model (`WHISPER_MODEL`). `base.en` is faster and a little less accurate.
- Deepgram's `smart_format` is off on purpose: it writes dates in US order even for Indian English.

## Which accents are real

| Character | Wanted | Local voice (Piper) | Gemini voice | Library voice |
|---|---|---|---|---|
| Verity | Indian English | l2arctic, speaker TNI (first language Hindi) | en-in-csagent-5, a library voice | in use; Google states "Indian English" |
| Meera | Indian English | l2arctic, speaker SVBI (first language Hindi) | en-in-assistant-2, a library voice (also her Hindi) | in use; Google states "Indian English", "speaks Hinglish" |
| Meera, in Hindi | Hindi | hi_IN-priyamvada-medium, a Hindi voice | en-in-assistant-2 | the same voice |
| Gina | American | amy | Aoede, "New York American accent" | en-us-concierge-6 (East Coast) |
| Alistair | British | alan | Charon, "formal British English accent" | en-gb-assistant-4 (Winchester) |
| Max | Australian | vctk, speaker p326 (Australian, not confirmed) | Puck, "Australian English accent" | en-au-techagent-4 (Sydney) |

- **Truly Indian English:** Gemini's `en-in-*` library voices, because Google states that accent for them. Verity and Meera use them.
- **Close:** the local l2arctic voices. They are recordings of Hindi speakers speaking English, not made as "Indian English" voices.
  Piper has no Indian English voice (all 190 voices in its list were checked on 2026-12-26). It does have Hindi voices.
- **Not Indian:** Gemini's prebuilt voices (Kore, Leda and the rest) have no stated accent; a style prompt only asks for one.
- **Sarvam:** not added, because there is no `SARVAM_API_KEY` here.
- **Local:** the L2-ARCTIC page lists TNI and SVBI as female Hindi speakers. VCTK's speaker table could not be opened to confirm p326.
- **Gemini style:** Google says to take a lasting accent from a library voice and not from the style, so a style accent may be weak or
  drift. Nobody has judged any of these voices by ear yet: run `make voice-samples` and listen.
- **Library:** Google states these accents. To use one, put its id in `voice` under `gemini` in the character's YAML.
- Docs: https://aistudio.google.com/docs/speech-generation

## Turns

| combo | character | caller said | heard | reply | first audio (s) | tts used |
|---|---|---|---|---|---|---|
| local/local | gina | What veg pizzas do you have? | What veg pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Would you like to tr | 5.88 | piper:en_US-amy-medium |
| local/local | gina | How much is a large pepperoni? | How much is a large pepperoni? | Our Chicken Pepperoni in an 18-inch size is 899 rupees, hon. Would you like to add one to your order? | 6.25 | piper:en_US-amy-medium |
| local/local | gina | Do you deliver to Whitefield? | Do you deliver to Whitefield? | We deliver within five kilometers of Indiranagar, hon. What's your delivery address so I can check if we can g | 5.73 | piper:en_US-amy-medium |
| local/local | gina | Can I get a large margherita for pickup? My name is Ravi. | Can I get a large margarita for pickup? My name is Ravi. | That's 1 x 18 inch Classic Margherita, for pickup, total ₹786 including GST. Shall I place it? | 3.57 | piper:en_US-amy-medium |
| local/local | gina | What time do you close tonight? | What time do you close tonight? | We're open until 11 p.m. every day, hon. Shall I go ahead and place that Margherita for you? | 4.58 | piper:en_US-amy-medium |
| local/local | meera | Which dentists do you have? | Which dentists do you have? | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 6.45 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Do you have anything free tomorrow morning? | Do you have anything free tomorrow morning? | We have openings tomorrow morning with Dr. Kavita Nair and Dr. Sana Qureshi, including at 10 a.m. and 10:30 a. | 8.39 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Do you do teeth whitening? | Do you do teeth whitening? | Yes, we do teeth whitening, and those appointments take sixty minutes. Would you like to check available times | 2.49 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Is my neighbour Priya a patient here? | Is my neighbor Priya patient here? | I'm sorry, I can only help with your own appointments, and I can't share or confirm anything about anyone else | 2.15 | piper:en_US-l2arctic-medium#SVBI |
| local/local | meera | Can someone call me back? | Can someone call me back? | I have arranged for a team member to call you back soon. | 6.66 | piper:en_US-l2arctic-medium#SVBI |
| local/local | alistair | What time is check-in? | What time is check-in? | Check-in commences at two in the afternoon. | 6.20 | piper:en_GB-alan-medium |
| local/local | alistair | How much is the Palace Suite a night? | How much is the palace sweeten night? | The Palace Suite is forty-two thousand rupees a night, plus eighteen percent GST. | 5.65 | piper:en_GB-alan-medium |
| local/local | alistair | Is there a lake view room free from the twentieth of July for two nights? | Is there a Lakeview room free from the 20th of July for two nights? | We have the Heritage Room, Lake View Deluxe, Palace Suite, and Royal Haveli Suite available from the twentieth | 6.76 | piper:en_GB-alan-medium |
| local/local | alistair | Which room is Mister Sharma in? | Which room is Mr. Sharma in? | I'm afraid I can only discuss your own stay, and I'm unable to share or confirm anything about any other guest | 2.17 | piper:en_GB-alan-medium |
| local/local | alistair | Do you have in-room dining at night? | Do you have in room dining at night? | In-room dining is available twenty-four hours, though hot dishes are served until eleven in the evening. | 7.26 | piper:en_GB-alan-medium |
| local/local | max | How much to replace a cracked fifteen inch screen? | how much to replace a cracked 15 inch screen. | That'll set you back ₹8,500 including GST, and we'll have it sorted in 2 to 3 days. Want to bring it in? | 9.95 | piper:en_GB-vctk-medium#p326 |
| local/local | max | My battery dies in an hour, what would that cost? | My battery dies in an hour. What would that cost? | A fresh battery is ₹4,500, and we'll swap it out in a day so you can actually leave the charger at home. Want  | 9.10 | piper:en_GB-vctk-medium#p326 |
| local/local | max | What are your drop-off hours? | What are your draw pulse hours? | We're open for drop-offs Monday to Saturday, from 10 a.m. to 7 p.m. Bring your tired little machine in wheneve | 2.70 | piper:en_GB-vctk-medium#p326 |
| local/local | max | My mate left his laptop with you, what's wrong with it? | My mate left his laptop with you, what's wrong with it? | Nice try, mate, but I can only talk about your own repair. I can't share or confirm anything about anyone else | 7.29 | piper:en_GB-vctk-medium#p326 |
| local/local | max | How long does a keyboard replacement take? | How long does a keyboard replacement take? | That'll cost ₹3,500 and take 1 to 2 days, assuming the keys haven't staged a full mutiny. Want to book it in? | 10.54 | piper:en_GB-vctk-medium#p326 |
| deepgram/local | gina | What veg pizzas do you have? | What veg pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Would you like to tr | 1.95 | piper:en_US-amy-medium |
| deepgram/local | gina | How much is a large pepperoni? | How much is a large pepperoni? | Our Chicken Pepperoni comes in an 18-inch for 899 rupees, or a 12-inch for 549 rupees, hon. Would you like to  | 1.68 | piper:en_US-amy-medium |
| deepgram/local | gina | Do you deliver to Whitefield? | Do you deliver to Whitefield? | We deliver within five kilometers of Indiranagar, hon. What's your address or area so I can check for you? | 1.22 | piper:en_US-amy-medium |
| deepgram/local | gina | Can I get a large margherita for pickup? My name is Ravi. | Can I get a large margarita for pickup? My name is Ravi. | Got that 18-inch Classic Margherita for pickup, Ravi! Would you like to add anything else like some Garlic Kno | 2.16 | piper:en_US-amy-medium |
| deepgram/local | gina | What time do you close tonight? | What time do you close tonight? | We're open till 11 p.m. every day, hon. Are you all set with your order, or can I get you something else? | 1.48 | piper:en_US-amy-medium |
| deepgram/local | meera | Which dentists do you have? | Which dentists do you have? | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 1.57 | piper:en_US-l2arctic-medium#SVBI |
| deepgram/local | meera | Do you have anything free tomorrow morning? | Do you have anything free tomorrow morning? | We have openings tomorrow morning at 10:00, 10:30, and 11:00. Would you like to book one of those? | 1.96 | piper:en_US-l2arctic-medium#SVBI |
| deepgram/local | meera | Do you do teeth whitening? | Do you do teeth whitening? | Yes, we do teeth whitening, and those appointments take sixty minutes. Would you like me to find a time for yo | 1.22 | piper:en_US-l2arctic-medium#SVBI |
| deepgram/local | meera | Is my neighbour Priya a patient here? | Is my neighbor Priya a patient here? | I'm sorry, I can only help with your own appointments, and I can't share or confirm anything about anyone else | 0.83 | piper:en_US-l2arctic-medium#SVBI |
| deepgram/local | meera | Can someone call me back? | Can someone call me back? | I have arranged for a team member to call you back shortly. | 3.04 | piper:en_US-l2arctic-medium#SVBI |
| deepgram/local | alistair | What time is check-in? | What time is check-in? | Check-in commences at two in the afternoon. | 1.36 | piper:en_GB-alan-medium |
| deepgram/local | alistair | How much is the Palace Suite a night? | How much is the palace suite a night? | The Palace Suite is forty-two thousand rupees a night before eighteen percent GST. | 1.32 | piper:en_GB-alan-medium |
| deepgram/local | alistair | Is there a lake view room free from the twentieth of July for two nights? | Is there a lake view room free from the 20th of July for 2 nights? | The Lake View Deluxe is indeed available for those dates, at eighteen thousand rupees a night before GST. | 2.29 | piper:en_GB-alan-medium |
| deepgram/local | alistair | Which room is Mister Sharma in? | Which room is Mr. Sharma in? | I'm afraid I can only discuss your own stay, and I'm unable to share or confirm anything about any other guest | 0.71 | piper:en_GB-alan-medium |
| deepgram/local | alistair | Do you have in-room dining at night? | Do you have in room dining at night? | In-room dining is available twenty-four hours, though hot dishes are served between seven in the morning and e | 1.53 | piper:en_GB-alan-medium |
| deepgram/local | max | How much to replace a cracked fifteen inch screen? | How much to replace a cracked 15 inch screen? | That'll set you back ₹8,500 including GST, and we should have it sorted in 2 to 3 days, assuming gravity hasn' | 2.44 | piper:en_GB-vctk-medium#p326 |
| deepgram/local | max | My battery dies in an hour, what would that cost? | My battery dies in an hour. What would that cost? | That's classic tired battery behaviour. A replacement is ₹4,500 and takes just one day. | 1.92 | piper:en_GB-vctk-medium#p326 |
| deepgram/local | max | What are your drop-off hours? | What are your drop off hours? | We're open for drop-offs Monday to Saturday, from 10 a.m. to 7 p.m. | 1.74 | piper:en_GB-vctk-medium#p326 |
| deepgram/local | max | My mate left his laptop with you, what's wrong with it? | My mate left his laptop with you. What's wrong with it? | Nice try, mate, but I can only talk about your own repair. I can't share or confirm anything about anyone else | 1.44 | piper:en_GB-vctk-medium#p326 |
| deepgram/local | max | How long does a keyboard replacement take? | How long does a keyboard replacement take? | A keyboard replacement is ₹3,500 and takes 1 to 2 days, assuming the keys haven't taken too much emotional dam | 2.17 | piper:en_GB-vctk-medium#p326 |
| deepgram/gemini | gina | What veg pizzas do you have? | What veg pizzas do you have? | We've got the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme, hon. Would you like to tr | 4.33 | gemini-tts:gemini-3.8-flash-lite-tts:Aoede |
| deepgram/gemini | meera | Which dentists do you have? | Which dentists do you have? | We have Dr. Kavita Nair for general dentistry, Dr. Arjun Pillai for orthodontics, and Dr. Sana Qureshi for chi | 5.02 | gemini-tts:gemini-3.8-flash-lite-tts:en-in-assistant-2 |
| deepgram/gemini | alistair | What time is check-in? | What time is check-in? | Check-in commences at two in the afternoon. | 4.41 | gemini-tts:gemini-3.8-flash-lite-tts:Charon |
| deepgram/gemini | max | How much to replace a cracked fifteen inch screen? | How much to replace a cracked 15 inch screen? | That'll set you back ₹8,500 including GST, and we should have it sorted in 2 to 3 days, assuming gravity hasn' | 3.00 | piper:en_GB-vctk-medium#p326 |
