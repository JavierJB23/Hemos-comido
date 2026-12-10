"""Preserve visible Unicode; a separate conservative key flags decorative matches."""
import re
from .ingredient_parser import canonical_text


def valid_name(value, limit=20000):
    return isinstance(value, str) and len(value)<=limit and all(
        ch.isprintable() or ch in ('\u200d','\u200c') or 0xE0020<=ord(ch)<=0xE007F
        for ch in value)


def decorative_key(value):
    # Only for possible duplicate detection; never overwrite a stored name/key.
    value=re.sub(r'[0-9#*]\ufe0f?\u20e3', ' ', value)
    kept=[]
    for ch in value:
        n=ord(ch)
        if (0x1F000<=n<=0x1FAFF or 0x2600<=n<=0x27BF or n in (0x200D,0xFE0E,0xFE0F,0x20E3) or 0xE0020<=n<=0xE007F):
            continue
        kept.append(ch)
    return canonical_text(''.join(kept)) or canonical_text(value)
