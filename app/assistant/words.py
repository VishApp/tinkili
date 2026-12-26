"""Match whole catalogue labels, including the combining marks in Indic words."""

import unicodedata


def _attached(char):
    return char.isalnum() or char in "_\u200c\u200d" or unicodedata.category(char).startswith("M")


def remove_label(text, label):
    if not label or label not in text:
        return text, 0
    start = pos = count = 0
    fragments = []
    while (pos := text.find(label, pos)) != -1:
        end = pos + len(label)
        if (pos and _attached(text[pos - 1])) or (end < len(text) and _attached(text[end])):
            pos += 1
            continue
        fragments.append(text[start:pos])
        count += 1
        start = pos = end
    fragments.append(text[start:])
    return " ".join(fragments), count
