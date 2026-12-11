import re

# regex patterns from checks.py
SEGMENT_RE = re.compile(r"^\s*(\d+)\s*[-–—]\s*(\d+)\s*s\b", re.IGNORECASE | re.MULTILINE)
TIMESTAMP_RE = re.compile(r"\b\d+\s*[-–—]\s*\d+\s*s(?:ec(?:onds?)?)?\b", re.IGNORECASE)

def tidy_text(text: str) -> str:
    """Consolidated normalization logic for text."""
    lines = [line.rstrip() for line in text.splitlines()]
    text = "\n".join(lines)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([,.;:!?])", r"\1", text)      # no gap left before punctuation
    return re.sub(r"\n{3,}", "\n\n", text).strip()
