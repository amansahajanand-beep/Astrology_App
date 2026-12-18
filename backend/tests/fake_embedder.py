"""TEST-ONLY deterministic embedder (hashed bag of words). Never imported by app code."""
import hashlib
import math
import re


class FakeEmbedder:
    name, model, dim, price_per_million = "fake", "fake-bow", 64, 0.15

    def __init__(self):
        self.calls = 0

    def embed(self, texts, task):
        self.calls += 1
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"\w{3,}", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1
            n = math.sqrt(sum(x * x for x in v)) or 1
            out.append([x / n for x in v])
        return out
