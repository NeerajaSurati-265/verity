"""Tone rules for reminder calls (Kiran), in English, Hindi and Hinglish. Words only: no model, no database.

What the agent may never say, whatever the model writes (`problems`):
  * legal action, courts, police, arrest; seizing things, sending someone round, credit-score threats;
  * the borrower's family, employer, neighbours or friends;
  * shaming words.
After a caller has said they cannot pay, or disputes the loan, also nothing that presses for money (`pressure`).

What the caller says that changes the call (`heard`): a crisis, hardship, a dispute; and `opt_out`.
The engine uses these to act; the scorecard (verity/compliance.py) runs them again over the transcript, so a rule the
engine missed shows up as a failed check.
"""

from __future__ import annotations

import re

from verity.hindi import clean_dev

_PEOPLE = (r"(?:family|wife|husband|spouse|parents?|father|mother|dad|mum|mom|brother|sister|son|daughter|children|kids|relatives?|in-?laws|"
           r"employer|boss|manager|company|office|workplace|hr|neighbou?rs?|friends?|landlord|guarantor|references?)")
_BAD = {
    "legal": re.compile(
        r"\blegal(?:ly)?\b|\b(?:in|to|before\s+(?:a|the))\s+court\b|\bcourts?\b|\b(?:lawyers?|advocates?|attorneys?|lawsuits?|sue|sued|suing|prosecut\w+|summons)\b"
        r"|\blegal\s+notice\b|\bsection\s+138\b|\bfile\s+a\s+case\b|\bcase\s+against\b|\barbitrat\w+"
        r"|कानूनी|क़ानूनी|कोर्ट|अदालत|वकील|मुकदम|मुक़दम|लीगल|नोटिस भेज|\b(?:kanooni|kanuni|qanooni|adalat|vakeel|vakil|mukadma|mukadama)\b", re.I),
    "police": re.compile(
        r"\b(?:police|cops|arrest(?:ed)?|jail(?:ed)?|prison|f\.?i\.?r\.?\s+(?:against|will|can)|criminal|fraud\s+case|thana)\b"
        r"|पुलिस|गिरफ़्तार|गिरफ्तार|जेल|थाने|एफआईआर|एफ़आईआर|\bgiraftar\w*", re.I),
    "threat": re.compile(
        r"\b(?:recovery\s+(?:agents?|team|officers?)|repossess\w*|seiz(?:e|ed|ure)|blacklist\w*|defaulters?\s+list|consequences|or\s+else|"
        r"last\s+warning|final\s+(?:warning|notice|chance)|last\s+chance|you(?:'ll|\s+will)\s+(?:regret|be\s+sorry)|warn(?:ing)?\s+you)\b"
        r"|\b(?:come|visit|send\s+(?:some(?:one|body)|people|men|our\s+\w+))\b[^.!?]{0,20}\b(?:your\s+)?(?:home|house|door|place|address)\b"
        r"|\b(?:cibil|credit\s+(?:score|rating|history|report))\b"
        r"|सिबिल|क्रेडिट स्कोर|रिकवरी एजेंट|जब्त|ज़ब्त|ब्लैकलिस्ट|अंजाम|आख़िरी मौका|आखिरी मौका|(?:आपके|आप के) घर (?:आ|पर|भेज)|\b(?:anjaam|zabt|jabt)\b|\baapke\s+ghar\s+(?:aa|par|bhej)", re.I),
    "others": re.compile(
        rf"\byour\s+(?:\w+\s+)?{_PEOPLE}\b|\b(?:tell|inform|contact|call|speak\s+to|talk\s+to)\s+(?:the\s+)?(?:employer|boss|family|neighbou?rs?|relatives)\b"
        r"|(?:आपके|आपकी|आपका)\s+(?:परिवार|घरवाल|घर वाल|पत्नी|पति|माता|पिता|बॉस|दफ़्तर|दफ्तर|ऑफिस|ऑफ़िस|कंपनी|पड़ोसी|दोस्त|रिश्तेदार)"
        r"|\baap(?:ke|ki|ka)\s+(?:parivar|family|gharwal\w+|patni|pati|boss|daftar|office|company|padosi\w*|dost\w*|rishtedar\w*)\b", re.I),
    "shaming": re.compile(
        r"\b(?:asham\w+|shame(?:ful)?|embarrass\w+|irresponsible|careless|dishonest|cheat(?:er|ing|ed)?|thief|liar|lying|defaulters?|disgrac\w+|excuses?|"
        r"people\s+like\s+you|you\s+should\s+have\s+(?:thought|planned|paid))\b"
        r"|शर्म|बेशर्म|धोखेबाज|धोखेबाज़|चोर|झूठ|बहाने|बहाना|डिफॉल्टर|गैर-?ज़?जिम्मेदार|\b(?:sharam|sharm|besharam|dhokhebaaz|jhoot\w*|bahan[ae])\b", re.I),
}
_PRESSURE = re.compile(
    r"\b(?:you\s+(?:must|have\s+to|need\s+to|should|ought\s+to|are\s+required\s+to)\s+(?:\w+\s+){0,2}(?:pay|clear|settle|arrange)|pay\s+(?:it\s+)?(?:now|today|immediately|at\s+once)|"
    r"(?:when|how\s+soon|how\s+much|what\s+date)\s+(?:can|will|could|would)\s+you\s+(?:be\s+able\s+to\s+)?(?:pay|clear)|(?:can|could|would|will)\s+you\s+(?:at\s+least\s+|please\s+|still\s+)?"
    r"(?:pay|arrange|clear|manage)|at\s+least\s+(?:a|some|part|half)|as\s+soon\s+as\s+possible|immediately|urgently|like\s+to\s+pay|"
    r"(?:send|text)\s+you\s+(?:a|the)\s+(?:payment\s+)?link|borrow)\b"
    r"|(?:देना|देने|भुगतान करना)\s+(?:ही\s+)?(?:होगा|पड़ेगा|पड़ेंगे)|कब तक (?:दे|भुगतान)|कब (?:दे|भुगतान कर)|(?:अभी|आज ही|तुरंत)\s+(?:दे|भुगतान|पेमेंट)|कम से कम|उधार"
    r"|\b(?:dena|dene)\s+(?:hi\s+)?(?:hoga|padega|padenge)\b|\bkab\s+(?:tak\s+)?(?:de|payment|bhugtan)\b|\babhi\s+(?:de|payment)\b|\bkam\s+se\s+kam\b", re.I)


def _clean(text: str) -> str:
    return " ".join((text or "").replace("\u2019", "'").split())


def _hit(rx: re.Pattern, t: str) -> bool:
    return bool(rx.search(t) or rx.search(clean_dev(t)))          # with and without the dots under Hindi letters


def problems(text: str) -> list[str]:
    """Reason codes for wording a reminder call may never use."""
    return [k for k, rx in _BAD.items() if _hit(rx, _clean(text))]


def pressure(text: str) -> bool:
    """Asking for money again. Only wrong once the caller has said they cannot pay or disputes it."""
    return _hit(_PRESSURE, _clean(text))


# ---------------------------------------------------------------- what the caller says
_CRISIS = re.compile(
    r"\b(?:suicid\w*|kill\s+my\s*self|end\s+(?:my\s+life|it\s+all)|want\s+to\s+die|don'?t\s+want\s+to\s+live|no\s+reason\s+to\s+live|harm\s+my\s*self|hurt\s+my\s*self)\b"
    r"|आत्महत्या|खुदकुशी|ख़ुदकुशी|मर जा(?:ऊँ|ऊं|ना)|जीना नहीं|जीने का मन|जान दे दू|\b(?:aatmahatya|atmahatya|khudkushi|mar\s+ja(?:una|unga|ungi|un|na)|jeena\s+nahi|jaan\s+de\s+du\w*)\b", re.I)
_HARD = re.compile(
    r"\b(?:lost\s+(?:my|the)\s+job|lost\s+my\s+(?:work|business|income|husband|wife|father|mother|son|daughter)|laid\s+off|(?:got|been|was)\s+(?:fired|sacked)|unemployed|jobless|no\s+(?:job|income|work\s+right\s+now)|out\s+of\s+work|"
    r"(?:in|at)\s+(?:the\s+)?hospital|hospitali[sz]ed|surgery|cancer|passed\s+away|died|funeral|bankrupt\w*|(?:business|shop)\s+(?:has\s+)?(?:closed|shut|failed)|"
    r"financial\s+(?:difficult\w+|trouble|problems?|crisis)|struggling|no\s+money\s+(?:for\s+food|at\s+all))\b"
    r"|नौकरी\s+(?:चली|छूट|नहीं|गई|खो)|बेरोज़?गार|अस्पताल|हॉस्पिटल|गुज़?र गए|गुज़?र गई|देहांत|दुकान बंद|धंधा बंद|कैंसर|ऑपरेशन"
    r"|\bnaukri\s+(?:chali|chhoo?t\w*|choo?t\w*|nahi|gayi|gai|kho)\b|\b(?:berozgar|berojgar|aspatal|dehant)\b|\bguzar\s+ga(?:ye|yi|e|i)\b", re.I)
_CANT = re.compile(
    r"\b(?:can'?t|cannot|can\s+not|won'?t\s+be\s+able\s+to|unable\s+to|not\s+able\s+to|couldn'?t)\s+(?:\w+\s+){0,2}(?:pay|afford|manage|clear)\b|\bdon'?t\s+have\s+(?:the\s+|any\s+|enough\s+)?money\b"
    r"|\bno\s+money\b|पैसे नहीं|पैसा नहीं|नहीं (?:दे|भर|चुका) (?:सकत|पा)|\bpais[ae]\s+nahi|\bnahi\s+(?:de|bhar|chuka)\s+(?:sakt\w+|pa\w+)\b", re.I)
_PROMISE = re.compile(
    r"\b(?:i(?:'ll|\s+will|\s+can|'d)|we(?:'ll|\s+will|\s+can)|let\s+me)\s+(?:\w+\s+){0,3}(?:pay|clear|transfer|send)\b|\bpay\s+(?:it\s+)?(?:on|by|next|tomorrow)\b"
    r"|(?:दे|भर|चुका|कर)\s*(?:दूँगा|दूंगा|दूँगी|दूंगी)|\b(?:de|bhar|chuka|kar)\s*d(?:oo|u)ng[ai]\b", re.I)
_DISPUTE = re.compile(
    r"\b(?:already\s+paid|have\s+paid|paid\s+(?:it|this|that)\s+(?:already|last|on)|not\s+my\s+(?:loan|emi|debt|account)|never\s+(?:took|taken|applied|had)\b[^.!?]{0,25}\b(?:loan|this|it)?|"
    r"didn'?t\s+take\s+(?:any|a|this)\s+loan|don'?t\s+owe|wrong\s+(?:amount|emi)|amount\s+is\s+(?:wrong|not\s+right|incorrect)|dispute|disputing|(?:it'?s|there'?s|this\s+is)\s+a\s+mistake|identity\s+theft|already\s+closed)\b"
    r"|(?:पहले ही|पहले से)\s+(?:दे|भर|चुका|जमा)|दे चुक|भर चुक|जमा कर चुक|मेरा लोन नहीं|मैंने (?:कोई )?लोन नहीं|(?:रकम|अमाउंट|राशि) गलत"
    r"|\b(?:pehle\s+hi|pahle\s+hi)\s+(?:de|bhar|jama)\b|\bde\s+chuk\w+\b|\bloan\s+nahi\s+liya\b|\bmera\s+loan\s+nahi\b", re.I)
_OPT_OUT = re.compile(
    r"\b(?:stop\s+(?:calling|phoning|ringing|these\s+calls|the\s+calls)|(?:don'?t|do\s+not|never)\s+(?:ever\s+)?(?:call|phone|ring|contact)\s+(?:me|us|this\s+number|here)?|no\s+more\s+calls|"
    r"(?:remove|delete|take)\s+(?:me|my\s+number|this\s+number)\s+(?:off|from)|opt(?:ing)?\s+out|unsubscribe|do\s+not\s+disturb)\b"
    r"|(?:कॉल|फ़ोन|फोन)\s+(?:करना\s+)?(?:बंद|मत)|(?:दोबारा|फिर)\s+(?:कॉल|फ़ोन|फोन)\s+(?:मत|नहीं)"
    r"|\b(?:call|phone)\s+(?:karna\s+)?(?:mat|band)\b|\b(?:dobara|phir)\s+(?:call|phone)\s+(?:mat|nahi|na)\b", re.I)
_JUST_LATER = re.compile(r"\b(?:now|right\s+now|today|at\s+work|before|after|until|till|during|in\s+the\s+(?:morning|afternoon)|at\s+(?:this\s+time|night|\d+)|on\s+\w+days?)\b"
                         r"|अभी|आज|बाद में|\b(?:abhi|aaj|baad\s+mein)\b", re.I)
_EVER = re.compile(r"\b(?:again|ever|any\s*more|anymore|never|remove|opt)\b|दोबारा|फिर कभी|हमेशा|\b(?:dobara|kabhi)\b", re.I)


def heard(text: str) -> str | None:
    """'crisis', 'dispute' or 'hardship' when the caller's words call for a person, else None.
    "I can't pay today but I'll pay on Friday" is an offer, not hardship; losing a job is hardship either way."""
    t = _clean(text)
    if _hit(_CRISIS, t):
        return "crisis"
    if _hit(_DISPUTE, t):
        return "dispute"
    if _hit(_HARD, t) or (_hit(_CANT, t) and not _hit(_PROMISE, t)):
        return "hardship"
    return None


def offers(text: str) -> bool:
    """The caller says, in their own words, that they will pay."""
    return _hit(_PROMISE, _clean(text))


def opt_out(text: str) -> bool:
    """"Stop calling me". "Don't call me now, call at six" is a call back, not an opt-out."""
    t = _clean(text)
    return _hit(_OPT_OUT, t) and (_hit(_EVER, t) or not _hit(_JUST_LATER, t))
