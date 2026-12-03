"""从登记在册的人工合成文字提取短词。只处理已登记稿，绝不读取项目外文本。"""
from __future__ import annotations

import re
from collections import Counter

# 人工合成文本由“词块”（模拟白名单短语）与少量重复符号组成
_TOKEN_RE = re.compile(r"\S+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def extract_counts(text: str, ngram_sizes=(2, 3), min_count: int = 2) -> Counter:
    """统计词块内连续字 n-gram 的出现次数。

    重复度高的片段（艺名、重复符号特别多的课程）自然获得高频；只保留出现
    达到 min_count 的片段，一次性短语不会进压缩字典。
    """
    counts: Counter = Counter()
    for token in tokenize(text):
        for n in ngram_sizes:
            if len(token) < n:
                continue
            for i in range(len(token) - n + 1):
                counts[token[i:i + n]] += 1
    return Counter({text: count for text, count in counts.items() if count >= min_count})


def corpus_counts(manuscripts, ngram_sizes=(2, 3), min_count: int = 2) -> tuple[Counter, dict]:
    """汇总多份合法样本。返回总计数和每份稿各自的计数（用于来源台账）。"""
    total: Counter = Counter()
    per_manuscript: dict = {}
    for ms in manuscripts:
        counts = extract_counts(ms["content"], ngram_sizes, min_count)
        per_manuscript[ms["id"]] = counts
        total.update(counts)
    return Counter({t: c for t, c in total.items() if c >= min_count}), per_manuscript
