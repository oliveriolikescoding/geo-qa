"""问一句，答一句：检索 → 摘句 → 带出处。

不做生成式改写，答案是被检索段的原句（抽取式），因此每句都可回指到文件与标题；
问不到就明说「语料里没有」，不猜。两道拒绝闸：
  ① 问题里过半的词不在语料词表（问的是语料外的事）；
  ② 最高分低于 MIN_SCORE（语料里没有相关段落）。
"""
import argparse
import json
import re

import search

MIN_SCORE = 20.0


def strip_code(text):
    """去掉代码块；表格行转成「单元格用逗号连」的一行，保住清单类答案。

    表格整块丢掉会把「六类要素是哪六类」这类问题答不出来——那类答案本身就在表里。
    """
    text = re.sub(r"```.*?(```|$)", "", text, flags=re.S)
    keep = []
    for ln in text.split("\n"):
        s = ln.strip()
        if not s or s.startswith("---") or s.startswith("!["):
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|") if c.strip()]
            if len(cells) >= 2 and not all(set(c) <= set("-: ") for c in cells):
                keep.append("，".join(cells) + "。")
            continue
        cjk = len(re.findall(r"[\u4e00-\u9fff]", s))
        # 没有中文且带代码标点的行，判为代码残行
        if cjk == 0 and re.search(r"[(){}\[\]=;<>_$]", s):
            continue
        # 有中文但夹着赋值/比较/括号调用的行（如 nearest[...] <= radius），也是代码
        if re.search(r"[=<>]", s) and cjk < 15:
            continue
        if re.search(r"\.\w+\(", s) and cjk < 20:
            continue
        keep.append(s)
    return "\n".join(keep)


def pick_sentences(text, query, n=2):
    """按 idf 加权重合挑句，避免选到短句或只碰到一个泛词。"""
    qt = set(search.tokenize(query))
    bm = pick_sentences.bm
    weight = {t: bm.idf.get(t, 0.0) for t in qt}
    # 问题里带数字（量程、阈值、年限），优先挑含该数字的句子
    qnums = set(re.findall(r"\d+(?:\.\d+)?", query))
    sents = [s.strip() for s in re.split(r"(?<=[。；！？])|\n", strip_code(text)) if s.strip()]
    # 文档里的反问句多是导读小标题（「覆盖到哪儿？」），不是答案
    sents = [s for s in sents if "？" not in s]
    ranked = []
    for s in sents:
        st = set(search.tokenize(s))
        w = sum(weight[t] for t in (qt & st))
        if qnums and any(n in s for n in qnums):
            w += 1.0
        if w > 0:
            ranked.append((w / (1 + 0.15 * len(s)), s))
    ranked.sort(reverse=True)
    return [s for _, s in ranked[:n]]


def vocab_precheck(bm, query):
    qt = [t for t in search.tokenize(query) if len(t) >= 2]
    if not qt:
        return True
    seen = sum(1 for t in qt if t in bm.idf)
    return seen / len(qt) >= 0.5


def table_answer(text, query, max_rows=8):
    """命中段若整块是表格，直接回整张表（清单类问题就靠这张表）；否则返回 None。"""
    rows = [ln.strip() for ln in text.split("\n") if ln.strip().startswith("|")]
    if not rows or len(rows) < 3:
        return None
    body = [ln for ln in rows if not all(set(c) <= set("-: |") for c in ln)]
    cells = ["，".join([c.strip() for c in ln.strip("|").split("|") if c.strip()]) for ln in body]
    qt = set(search.tokenize(query))
    kept = cells
    return "\n".join("· " + c for c in kept[:max_rows])


def ask(query, k=3):
    bm = search.BM25(search.load())
    pick_sentences.bm = bm
    if not vocab_precheck(bm, query):
        return {"query": query, "answer": None,
                "note": "问题里过半的词不在语料词表，判为语料外问题，未作答（不猜）", "sources": []}
    docs = bm.search_docs(query, k=k)
    if not docs or docs[0]["score"] < MIN_SCORE:
        return {"query": query, "answer": None,
                "note": "语料里没有足够相关的段落，未作答（不猜）", "sources": []}
    # 首选文档摘不出句子时，往下顺延（同一问题常有多篇相关文档）
    for i, cand in enumerate(docs, 1):
        sents = pick_sentences(cand["text"], query)
        tbl = table_answer(cand["text"], query)
        if tbl:
            answer, sents_used = tbl, []
        elif sents:
            answer, sents_used = "\n".join(sents), sents
        else:
            continue
        return {
            "query": query,
            "answer": answer,
            "source": {"repo": cand["repo"], "file": cand["source"], "section": cand["title"]},
            "score": cand["score"],
            "alternatives": [{"repo": d["repo"], "file": d["source"], "section": d["title"],
                              "score": d["score"]} for d in docs if d is not cand],
        }
    return {"query": query, "answer": None,
            "note": "命中的几篇文档里都没有与问题重合的句子，未作答", "sources": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = ask(a.query, a.k)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return
    if not r["answer"]:
        print(r["note"])
        return
    print(r["answer"])
    print()
    s = r["source"]
    print(f"出处：{s['repo']} / {s['file']} §{s['section']}（score {r['score']}）")
    if r["alternatives"]:
        print("其他候选：" + "；".join(f"{d['file']} §{d['section']}" for d in r["alternatives"]))


if __name__ == "__main__":
    main()
