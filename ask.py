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


MODE_ANSWER, MODE_POINTER, MODE_PARAMS = "answer", "pointer", "need_params"

# 请求把活干了（代做/代写），不是要知识
_SERVICE = re.compile(r"代做|代写|帮我写|替我写|帮我做|帮我把|一键生成|直接给我|免费给我")
# 第一人称的决策问题：答案取决于提问者自身条件，查文档定不了
_SUBJ = re.compile(r"(?:我|咱|自己)(?:该不该|要不要|是不是|适不适合|能不能|值不值|该学|该选)"
                   r"|转行|能挣多少|能卖多少")
# 语料天然不覆盖的实时/商业/私域信息：给该去哪儿查
_EXTERNAL = [
    (re.compile(r"PM2\.5|空气质量|天气|气温|雾霾"), "中国环境监测总站实时发布，或当地气象台"),
    (re.compile(r"房价|成交价|二手房|租金|涨还是跌|会涨|会跌"), "贝壳/链家等成交记录；走势我不预测"),
    (re.compile(r"卫星影像|遥感影像"), "Sentinel-2 / Landsat 官方源，或 GEE 按日期检索"),
    (re.compile(r"电话|联系方式|企业信息|公司信息"), "国家企业信用信息公示系统"),
]
# 「要参数」时该补哪几个
_PARAM_HINTS = [
    (re.compile(r"卖|估|地价|估值"), ["地块位置", "用途（工业/住宅/商服）", "面积", "周边成交参照"]),
    (re.compile(r"转行|该不该|要不要|适不适合|值不值"), ["现有技能与年限", "所在城市", "能接受的降薪幅度"]),
    (re.compile(r"挣|收入|报价"), ["项目规模", "交付方式（按次或按面积）", "是否含数据与图件"]),
]


# 「数字 + 单位」里有一部分是本项目自定的口径，不是通用规范。答案里出现就补一句限定，
# 否则同一个问题换个库就会给出另一个数（外部三份答案里地铁覆盖分别给了 600 / 1 000 / 800）。
_CALIBER = [
    (re.compile(r"800\s*(?:米|m)"),
     "800 m 是本项目口径（行业惯例值，不是规范规定；常见写法还有 500 m 与 1 000 m）"),
    (re.compile(r"1\s*000\s*(?:米|m)|1000\s*(?:米|m)|15\s*分钟"),
     "15 分钟 = 1 000 m 是按步行 4 km/h 折算出来的，本项目口径"),
    (re.compile(r"30\s*(?:米|m)\s*(?:DEM|高程)|GLO-30"),
     "30 m 指 Copernicus GLO-30 的 1 弧秒网格，是数据属性，不是精度承诺"),
]


def _caliber(text):
    return [note for pat, note in _CALIBER if pat.search(text)]


def _top_sources(docs, n=3, min_score=MIN_SCORE):
    """只列真的够得着边的出处。BM25 总会返回前几名，分数不够的宁可空着——指错地方比不指更糟。"""
    return [{"repo": d["repo"], "file": d["source"], "section": d["title"], "score": d["score"]}
            for d in docs[:n] if d["score"] >= min_score]


def _tier(query, docs):
    """先判「这题该不该由查文档来答」；判不出返回 None，交给检索分数判。

    顺序有意为之：代做 > 语料外 > 个人决策 > 检索分数。前三条都是「分数看起来可能
    还挺高」的情况（问法里带着 GIS 词），靠 MIN_SCORE 拦不住。
    """
    if _SERVICE.search(query):
        return {"mode": MODE_POINTER,
                "note": "这类代做/代写/代发的活我不接。库里能照着做的方法在下面几处（没有就是库里也没写）。",
                "sources": _top_sources(docs)}
    for pat, to in _EXTERNAL:
        if pat.search(query):
            return {"mode": MODE_POINTER,
                    "note": "这不在我手上的语料里（14 仓文档只讲做法，不含实时或商业数据）。查这里：" + to,
                    "sources": _top_sources(docs)}
    if _SUBJ.search(query):
        hit = [h for p, h in _PARAM_HINTS if p.search(query)]
        return {"mode": MODE_PARAMS,
                "note": "这题的答案取决于你的具体情况，给了条件我才能按库里的口径回答。请补：",
                "ask": hit[0] if hit else ["具体对象", "地点或时间", "判定口径（按哪套标准）"],
                "sources": _top_sources(docs)}
    return None


def ask(query, k=3):
    bm = search.BM25(search.load())
    pick_sentences.bm = bm
    docs = bm.search_docs(query, k=max(k, 3))
    tier = _tier(query, docs)
    if tier:
        return {"query": query, "answer": None, **tier}
    if not vocab_precheck(bm, query) or not docs or docs[0]["score"] < MIN_SCORE:
        return {"query": query, "answer": None, "mode": MODE_POINTER,
                "note": "语料里没有相关段落。最接近的是下面几处；若都不相关，说明这题不在 14 仓范围内。",
                "sources": _top_sources(docs)}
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
            "mode": MODE_ANSWER,
            "answer": answer,
            "caliber": _caliber(answer),
            "source": {"repo": cand["repo"], "file": cand["source"], "section": cand["title"]},
            "score": cand["score"],
            "alternatives": [{"repo": d["repo"], "file": d["source"], "section": d["title"],
                              "score": d["score"]} for d in docs if d is not cand],
        }
    return {"query": query, "answer": None, "mode": MODE_POINTER,
            "note": "命中的几篇文档里没有与问题重合的句子，但主题相关，去下面这几处找段落。",
            "sources": _top_sources(docs)}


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
        if r.get("ask"):
            for i, x in enumerate(r["ask"], 1):
                print(f"  {i}. {x}")
        for s in r.get("sources") or []:
            print(f"  · {s['repo']} / {s['file']} §{s['section']}（score {s['score']}）")
        return
    print(r["answer"])
    for c in r.get("caliber") or []:
        print(f"（口径：{c}）")
    print()
    s = r["source"]
    print(f"出处：{s['repo']} / {s['file']} §{s['section']}（score {r['score']}）")
    if r["alternatives"]:
        print("其他候选：" + "；".join(f"{d['file']} §{d['section']}" for d in r["alternatives"]))


if __name__ == "__main__":
    main()
