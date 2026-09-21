"""요구사항과 관련된 코드 조각 고르기 (검색).

핵심 아이디어: 요구사항·체크리스트에서 나온 단어(특히 LLM 이 제안한 영문 식별자 keywords)가
어느 코드 조각에 많이 나오는지 TF-IDF 방식으로 점수를 매기고, 토큰 예산 안에서 높은 순으로 고른다.

지금은 키워드 검색만 있다. 정확도가 부족하면 다음 두 가지를 이 파일에 추가하면 된다.
- 임베딩 유사도 (의미가 비슷한 조각 찾기)
- 호출 관계 확장 (고른 함수가 호출하는 함수도 함께 넣기: Controller -> Service -> Mapper)
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from specpilot.code.chunker import CodeChunk

_STOPWORDS = {
    # 언어 키워드 / 흔한 단어
    "public", "private", "protected", "static", "final", "void", "return", "this", "self", "null", "none",
    "true", "false", "class", "def", "import", "from", "package", "new", "int", "long", "string", "str", "bool",
    "boolean", "list", "dict", "map", "set", "get", "val", "var", "let", "const", "function", "export", "default",
    "throws", "throw", "try", "catch", "except", "raise", "else", "elif", "for", "while", "with", "and", "not",
    "the", "that", "this", "with", "into", "from", "when", "then", "also", "must", "should", "user", "system",
    "데이터", "시스템", "사용자", "경우", "처리", "기능", "확인", "여부", "정보", "결과", "요청", "응답", "수행",
}
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[가-힣]{2,}|[ぁ-んァ-ン一-龯]{2,}")


def tokenize(text: str) -> list[str]:
    """식별자를 camelCase / snake_case 로 쪼개고 소문자로 만든다. 한글/일본어 단어도 남긴다."""
    tokens: list[str] = []
    for word in _WORD.findall(text):
        if re.match(r"[A-Za-z_]", word):
            parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", word).replace("_", " ").lower().split()
            tokens.append(word.lower())
            tokens.extend(p for p in parts if len(p) >= 3)
        else:
            tokens.append(word)
    return [t for t in tokens if t not in _STOPWORDS and len(t) >= 2]


def estimate_tokens(text: str) -> int:
    """대략적인 토큰 수. 예산 계산용이라 정확할 필요는 없고 과소평가만 피한다."""
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    other = len(text) - ascii_chars
    return int(ascii_chars / 3.2 + other / 1.3) + 1


@dataclass
class ChunkIndex:
    chunks: list[CodeChunk]
    tf: list[Counter]
    df: Counter
    symbols: list[set[str]]
    files: list[set[str]]

    @classmethod
    def build(cls, chunks: list[CodeChunk]) -> "ChunkIndex":
        tf = [Counter(tokenize(c.text)) for c in chunks]
        df: Counter = Counter()
        for counter in tf:
            df.update(counter.keys())
        symbols = [set(tokenize(c.symbol)) for c in chunks]
        files = [set(tokenize(c.file.rsplit("/", 1)[-1])) for c in chunks]
        return cls(chunks=chunks, tf=tf, df=df, symbols=symbols, files=files)

    def idf(self, term: str) -> float:
        return math.log(1 + len(self.chunks) / (1 + self.df.get(term, 0)))

    def score(self, i: int, query: Counter) -> float:
        s = 0.0
        for term, weight in query.items():
            idf = self.idf(term)
            tf = self.tf[i].get(term, 0)
            if tf:
                s += weight * (1 + math.log(tf)) * idf
            if term in self.symbols[i]:
                s += weight * 2.0 * idf
            if term in self.files[i]:
                s += weight * 1.0 * idf
        return s


def build_query(texts: list[str], keywords: list[str]) -> Counter:
    """검색어 가중치. LLM 이 제안한 keywords 는 일반 텍스트 단어보다 2배 비중."""
    query: Counter = Counter()
    for t in texts:
        query.update(tokenize(t))
    for kw in keywords:
        for tok in tokenize(kw):
            query[tok] += 2
    return query


def select_chunks(
    index: ChunkIndex,
    query: Counter,
    token_budget: int,
    *,
    include_headers: bool = True,
    max_chunks: int = 12,
) -> list[CodeChunk]:
    """점수 순으로 예산 안에서 조각을 고른다. 고른 파일의 header 조각(상수·import)도 함께 넣는다."""
    scored = [(index.score(i, query), i) for i in range(len(index.chunks))]
    scored = [(s, i) for s, i in scored if s > 0]
    scored.sort(key=lambda x: (-x[0], index.chunks[x[1]].file, index.chunks[x[1]].start_line))

    chosen: list[CodeChunk] = []
    used = 0
    for _, i in scored:
        c = index.chunks[i]
        cost = estimate_tokens(c.text) + 20 * c.line_count // 10  # 줄번호 접두사 오버헤드
        if used + cost > token_budget or len(chosen) >= max_chunks:
            continue
        chosen.append(c)
        used += cost

    if include_headers:
        chosen_files = {c.file for c in chosen}
        chosen_keys = {c.key for c in chosen}
        for c in index.chunks:
            if c.symbol == "(header)" and c.file in chosen_files and c.key not in chosen_keys:
                cost = estimate_tokens(c.text)
                if used + cost <= token_budget:
                    chosen.append(c)
                    used += cost

    chosen.sort(key=lambda c: (c.file, c.start_line))
    return chosen
