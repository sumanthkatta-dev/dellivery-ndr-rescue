"""Which language a message is in, so we can answer in it. Our own code, no AI.

Returns None when a message does not say: "ok", a pincode or an English address must not
switch a chat that was in Hindi.
"""

import re

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TAMIL = re.compile(r"[\u0B80-\u0BFF]")
# Hindi words typed in English letters that are not also English words.
HINGLISH = set("""haan han haanji nahi nahin nhi mat hai hain tha thi kya kyu kyun kyon kab kahan
kaha kaun kal parso parson aaj subah subha savere dopahar shaam bhej bhejo bhejna bhejiye chahiye
chaiye karo karna kardo kijiye theek thik sahi galat pata paisa paise wapas wapis mera meri
mujhe aap tum apna bhai bhaiya yaar abhi pehle baar kitna kitne ghar milega aayega lunga sakta
sakte hoon hun batao bataiye raha rahi nakad dunga dungi doonga karunga karungi
ji bilkul pakka zaroor kar kardo bhejdo dijiye sham savera sawere dophar dopaher dupahar somvar
somwar mangalvar mangalwar budhvar budhwar guruvar guruwar shukravar shukrawar shanivar shaniwar
raviwar ravivar itvar itwar tarikh tareekh rehne""".split())
# Enough to tell that someone has moved to English. "yes", "ok" and address words are not here.
ENGLISH = set("""the i you my is are was will can come deliver delivery tomorrow today morning
afternoon evening please why who what how when where return pay don't not it want need send
me this that order parcel""".split())


def detect(text: str) -> str | None:
    if TAMIL.search(text):
        return "ta"
    if DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-z']+", text.lower())
    if any(word in HINGLISH for word in words):
        return "hinglish"
    if sum(word in ENGLISH for word in words) >= 2 or (words and words[0] in ("why", "who")):
        return "en"
    return None


def from_tms(preferred: str | None) -> str:
    """The language for the opening message, from the order. English if it does not say."""
    value = (preferred or "").strip().lower()
    for start, language in (("hinglish", "hinglish"), ("hi", "hi"), ("ta", "ta")):
        if value.startswith(start):
            return language
    return "en"
