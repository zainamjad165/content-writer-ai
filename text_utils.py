import re

# regex patterns from checks.py
SEGMENT_RE = re.compile(r"^\s*(\d+)\s*[-–—]\s*(\d+)\s*s\b", re.IGNORECASE | re.MULTILINE)
TIMESTAMP_RE = re.compile(r"\b\d+\s*[-–—]\s*\d+\s*s(?:ec(?:onds?)?)?\b", re.IGNORECASE)
