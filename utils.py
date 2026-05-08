import pdfplumber
import shutil
import re
import os
import requests
import json
import random


# ── PDF Extraction ─────────────────────────────────────────────
def extract_text_from_pdf(pdf_file):
    text = ""
    with pdfplumber.open(pdf_file) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"

    if len(text.strip()) > 100:
        return text.strip()

    if not shutil.which("tesseract"):
        raise Exception(
            "Scanned PDF detected. OCR engine (Tesseract) is not installed. "
            "Please upload a text-based PDF."
        )

    import pytesseract
    from PIL import Image
    import io

    with pdfplumber.open(pdf_file) as pdf:
        for page in pdf.pages:
            for img in page.images:
                img_data = img['stream'].get_data()
                image = Image.open(io.BytesIO(img_data))
                ocr_text = pytesseract.image_to_string(image)
                text += ocr_text + "\n"

    return text.strip()


# ── Groq API call ──────────────────────────────────────────────
def call_groq(prompt, max_tokens=1024):
    api_key = os.environ.get('GROQ_API_KEY')
    if not api_key:
        raise Exception("GROQ_API_KEY environment variable not set.")

    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type":  "application/json"
        },
        json={
            "model":       "llama-3.1-8b-instant",
            "messages":    [{"role": "user", "content": prompt}],
            "max_tokens":  max_tokens,
            "temperature": 0.3
        },
        timeout=60
    )

    if response.status_code != 200:
        raise Exception(f"Groq API error {response.status_code}: {response.text}")

    return response.json()['choices'][0]['message']['content']


# ── Summarization ──────────────────────────────────────────────
def summarize_text(text):
    text = text[:8000]

    prompt = f"""You are an expert academic summarizer helping students study.

Read the following text from a student's PDF notes and write a clear, well-structured summary.

The summary should:
- Be 3-5 paragraphs long
- Cover all key concepts and main points
- Use simple, clear language suitable for students
- Preserve important technical terms
- Be written in flowing prose, not bullet points

TEXT:
{text}

Write the summary now:"""

    return call_groq(prompt, max_tokens=800)


# ── MCQ Generation ─────────────────────────────────────────────
def generate_mcqs(text, num_questions=5):
    text = text[:6000]

    prompt = f"""You are an expert educator creating multiple choice questions for students.

Read the following text and generate exactly {num_questions} high-quality multiple choice questions.

Rules:
- Each question must test understanding of a key concept from the text
- Each question must have exactly 4 options
- Only one option must be correct
- Wrong options must be plausible but clearly incorrect
- Questions should vary in difficulty

Return ONLY a valid JSON array with no extra text, no markdown, no code blocks. Just the raw JSON like this:
[
  {{
    "question": "What is...?",
    "options": ["correct answer", "wrong option 1", "wrong option 2", "wrong option 3"],
    "correct_answer": "correct answer"
  }}
]

The correct_answer must exactly match one of the options.

TEXT:
{text}

JSON:"""

    raw = call_groq(prompt, max_tokens=2000)

    try:
        raw = raw.strip()
        # Strip markdown code blocks if Gemini wraps in them
        if raw.startswith("```"):
            raw = re.sub(r'^```[a-z]*\n?', '', raw)
            raw = re.sub(r'\n?```$', '', raw.strip())
        raw = raw.strip()

        mcqs = json.loads(raw)

        validated = []
        for q in mcqs:
            if ('question' in q and 'options' in q and
                    'correct_answer' in q and
                    isinstance(q['options'], list) and
                    len(q['options']) == 4 and
                    q['correct_answer'] in q['options']):
                random.shuffle(q['options'])
                validated.append(q)

        if validated:
            return validated[:num_questions]

    except Exception as e:
        print("MCQ parse error:", e, "\nRaw:", raw[:200])

    # Fallback to rule-based if Gemini fails
    return generate_mcqs_fallback(text, num_questions)


# ── Fallback MCQ (rule-based) ──────────────────────────────────
def generate_mcqs_fallback(text, num_questions=5):
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text)
                 if len(s.strip()) > 40]

    scored = []
    for s in sentences:
        score = 0
        if re.search(r'\b(is|are|was|were|refers to|means|defined as|consists of|includes)\b', s, re.I):
            score += 3
        if re.search(r'[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+', s):
            score += 2
        if len(s.split()) > 10:
            score += 1
        scored.append((score, s))

    scored.sort(key=lambda x: x[0], reverse=True)
    candidates = [s for _, s in scored[:num_questions * 3]]

    questions = []
    used_answers = set()

    for sentence in candidates:
        if len(questions) >= num_questions:
            break
        mcq = sentence_to_mcq(sentence, sentences, used_answers)
        if mcq:
            used_answers.add(mcq['correct_answer'].lower())
            questions.append(mcq)

    if not questions:
        return [{
            "question": "What is the main topic of the document?",
            "options": ["Option A", "Option B", "Option C", "Option D"],
            "correct_answer": "Option A"
        }]
    return questions


def sentence_to_mcq(sentence, all_sentences, used_answers=set()):
    words = sentence.split()
    if len(words) < 7:
        return None

    match = re.match(
        r'^(.{5,50}?)\s+(is|are|was|were|refers to|means|is defined as)\s+(.{8,})',
        sentence, re.IGNORECASE
    )
    if match:
        subject = match.group(1).strip().strip(".,;:()")
        verb    = match.group(2).strip()
        answer  = clean_answer(match.group(3))
        if answer and len(answer) > 4 and answer.lower() not in used_answers:
            return make_mcq(f"What {verb} {subject}?", answer, build_options(answer, sentence, all_sentences))

    key_term = extract_key_term(sentence)
    if key_term and len(key_term) > 4 and key_term.lower() not in used_answers:
        blanked = sentence.replace(key_term, "___", 1)
        return make_mcq(f"Fill in the blank: {blanked[:150]}", key_term, build_options(key_term, sentence, all_sentences))

    return None


def extract_key_term(sentence):
    words = sentence.split()
    stop = {'the','a','an','of','in','on','at','to','for','and','or','but','with',
            'this','that','is','are','was','were','not','it','its','by','from','as'}
    for length in [4, 3, 2]:
        for i in range(1, len(words) - length + 1):
            chunk = words[i:i + length]
            if (chunk[0][0].isupper()
                    and all(re.search(r'[a-zA-Z]', w) for w in chunk)
                    and not all(w.lower() in stop for w in chunk)):
                phrase = " ".join(chunk).strip(".,;:()")
                if len(phrase) > 4:
                    return phrase
    candidates = [w.strip(".,;:()") for w in words
                  if len(w) > 6 and w.lower().strip(".,;:()") not in stop]
    return max(candidates, key=len) if candidates else None


def clean_answer(text):
    text = re.split(r'[,;]', text)[0]
    text = re.split(r'\s+and\s+', text)[0]
    text = text.strip(" .,;:()")
    if len(text) > 70:
        text = text[:70].rsplit(' ', 1)[0]
    return text if len(text) > 3 else None


def build_options(correct, sentence, all_sentences):
    distractors = []
    ans_lower   = correct.lower().strip()
    ans_words   = correct.split()
    ans_len     = max(1, len(ans_words))

    shuffled = list(all_sentences)
    random.shuffle(shuffled)
    for other in shuffled:
        if len(distractors) >= 3: break
        if other.strip() == sentence.strip(): continue
        other_words = other.split()
        for i in range(len(other_words) - ans_len + 1):
            span = " ".join(other_words[i:i+ans_len]).strip(".,;:()")
            if (span.lower() != ans_lower
                    and len(re.sub(r'[^a-zA-Z0-9 ]', '', span).strip()) > 3
                    and span not in distractors):
                distractors.append(span)
                break

    fallbacks = ["Not " + correct, "None of the above", "Cannot be determined", "All of the above"]
    for fb in fallbacks:
        if len(distractors) >= 3: break
        if fb not in distractors: distractors.append(fb)

    return distractors[:3]


def make_mcq(question, answer, distractors):
    options = [answer] + distractors
    random.shuffle(options)
    return {"question": question, "options": options, "correct_answer": answer}