"""语料检索：自实现 BM25，中文按字二元组切词，不依赖 jieba / rank_bm25。

相对朴素 BM25 的三处改动：
  1. 停用疑问/虚词（「为什么」「怎么」「吗」等），否则问题句式本身参与打分；
  2. 字段加权：标题 ×2、仓名 ×2、正文 ×1（BM25F 的简化版）；
  3. 检索返回的是「段」，但同一文档多段重复命中时按文档去重汇总（--doc 模式）。

用法
    python search.py "为什么窄比例尺会漏检" --k 3
    python search.py "比例尺" --k 3 --repo map-layout-qc --doc
"""
import argparse
import json
import math
import os
import re
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = os.path.join(HERE, "corpus.jsonl")

K1, B = 1.5, 0.75
FIELD_W = {"repo": 2.0, "title": 2.0, "text": 1.0}
STOP = set("的 了 吗 呢 吧 是 在 有 和 与 及 或 怎么 为什么 什么 哪些 哪几 如何 多少 怎样 "
           "可以 是否 请问 一下 一个 这个 那个 我 你 他 她 它 们 会 要 能 就 都 也 很".split())


def tokenize(text, drop_stop=True):
    """CJK 连续字串 → 二元组 + 单字；英文/数字 → 小写词。"""
    text = text.lower()
    toks = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9_.+#-]+", text):
        if re.match(r"[\u4e00-\u9fff]", run):
            if len(run) == 1:
                toks.append(run)
            else:
                toks.extend(run[i:i + 2] for i in range(len(run) - 1))
                toks.extend(run)
        else:
            toks.append(run)
    if drop_stop:
        toks = [t for t in toks if t not in STOP and t not in ("", "-")]
    return toks


class BM25:
    def __init__(self, records):
        self.recs = records
        self.tfs, self.lens = [], []
        for r in records:
            tf = Counter()
            for field, w in FIELD_W.items():
                for t in tokenize(r[field]):
                    tf[t] += w
            self.tfs.append(tf)
            self.lens.append(sum(tf.values()))
        self.avg = sum(self.lens) / max(1, len(self.lens))
        df = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        n = len(records)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def _score(self, qtoks, i):
        tf = self.tfs[i]
        s = 0.0
        for t in qtoks:
            f = tf.get(t)
            if not f:
                continue
            s += self.idf.get(t, 0.0) * (f * (K1 + 1)) / (f + K1 * (1 - B + B * self.lens[i] / self.avg))
        return s

    def search(self, query, k=5, repo=None):
        qtoks = tokenize(query)
        scores = [(self._score(qtoks, i), i) for i in range(len(self.recs))
                  if not repo or self.recs[i]["repo"] == repo]
        scores.sort(reverse=True)
        return [dict(self.recs[i], score=round(s, 3)) for s, i in scores[:k] if s > 0]

    def search_docs(self, query, k=5, repo=None):
        """按文档聚合：同文档各段得分取最大值，另加一点「多段命中」奖励。"""
        qtoks = tokenize(query)
        best, hits = {}, {}
        for i, r in enumerate(self.recs):
            if repo and r["repo"] != repo:
                continue
            s = self._score(qtoks, i)
            if s <= 0:
                continue
            src = r["source"]
            h = hits.setdefault(src, {"n": 0, "top": r, "s": 0.0})
            h["n"] += 1
            if s > h["s"]:
                h["s"], h["top"] = s, r
        rows = sorted(((h["s"] * PRIOR.get(_kind(h["top"]["source"]), 1.0) + 0.15 * (h["n"] - 1), idx, h)
                        for idx, h in enumerate(hits.values())),
                      key=lambda x: (-x[0], x[1]))
        out = []
        for s, _, h in rows[:k]:
            out.append(dict(h["top"], score=round(s, 3), n_chunks=h["n"]))
        return out


# 文档类型先验：README 是「人写的正文」，docs/*.md 是记录，build/*.json 是机器摘要。
# 只设三档粗粒度权重，不给单篇文档打分，避免按评测集挑文档。
PRIOR = {"readme": 1.15, "docs": 1.05, "build": 0.85, "other": 1.0}


def _kind(source):
    s = source.replace("\\", "/").lower()
    if s.endswith("readme.md"):
        return "readme"
    if "/docs/" in s:
        return "docs"
    if "/build/" in s:
        return "build"
    return "other"


def load():
    return [json.loads(l) for l in open(CORPUS, encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--repo", default=None)
    ap.add_argument("--doc", action="store_true", help="按文档聚合后返回")
    a = ap.parse_args()
    bm = BM25(load())
    rows = bm.search_docs(a.query, a.k, a.repo) if a.doc else bm.search(a.query, a.k, a.repo)
    for r in rows:
        print(f"[{r['score']:6.2f}] {r['repo']}/{r['source']} §{r['title']}")
        print("        " + r["text"].replace("\n", " ")[:160])
        print()


if __name__ == "__main__":
    main()
