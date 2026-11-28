"""30 题内部回归集（非盲）：20 道可答题 + 10 道应拒答题。

写成独立脚本而不改 eval_qa.py 的 QUESTIONS，原因：
- eval_qa.py 的 20 条是「盲题之前的历史基线」，要留着不动好对比；
- 本集含 10 道应拒答题，判分口径不一样（看 ask() 有没有拒，而不是看名次）。

    python build/q30_eval.py --md build/q30_eval.md

四类打标：
  答对        gold 文档进 top-3 且文档里出现关键词
  摘旁证句     gold 进 top-3 但关键词不在该文档（找对文件答不上）
  答非所问    gold 不在 top-3
  该拒未拒    应拒答题 ask() 返回了答案
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ask as ask_mod
import search

K = 10

# (问题, 难度, 期望仓库, 期望文件, 关键词)；应拒答题 gold/kw 为 None
Q = [
    # ---- 简单 10 ----
    ("成都的植被指数一年里什么时候最高", "简单", "ndvi-chengdu", "ndvi-chengdu/README.md", "NDVI"),
    ("高程数据的许可能不能商用", "简单", "dem-30m-pack", "dem-30m-pack/使用说明.md", "许可"),
    ("一个地铁站算覆盖到多远的地方", "简单", "metro-coverage-analysis", "metro-coverage-analysis/README.md", "800"),
    ("「齐备」是说哪几类设施都有", "简单", "life-circle-accessibility", "life-circle-accessibility/README.md", "齐备"),
    ("图件体检会检查哪些东西", "简单", "map-layout-qc", "map-layout-qc/README.md", "六类"),
    ("地块分类用的什么模型、在哪个数据集上训的", "简单", "landuse-cnn", "landuse-cnn/docs/model_card.md", "EuroSAT"),
    ("网页地图的底图是哪来的、能公开用吗", "简单", "gis-interactive-map", "gis-interactive-map/docs/数据来源与许可.md", "许可"),
    ("清洗之前的原始数据一共多少条", "简单", "geo-etl-pipeline", "geo-etl-pipeline/docs/raw_manifest.md", "条"),
    ("四川人口图用的是哪一年的数据", "简单", "sichuan-population-map", "sichuan-population-map/README.md", "2020"),
    ("房价模型用了哪些特征", "简单", "spatial-price-model", "spatial-price-model/docs/model_card.md", "特征"),
    # ---- 跨主题 10 ----
    ("植被变化和土地利用类型怎么对上", "跨主题", "landuse-cnn", "landuse-cnn/docs/data_manifest.md", "对齐"),
    ("人口密度和地铁覆盖能不能放在一起看", "跨主题", "metro-coverage-analysis", "metro-coverage-analysis/README.md", "人口"),
    ("能不能用体检工具去查一张省人口图的排版", "跨主题", "map-layout-qc", "map-layout-qc/docs/体检报告样例.md", "人口"),
    ("可达率最低的那类设施，离达标还差多少米", "跨主题", "life-circle-accessibility", "life-circle-accessibility/README.md", "米"),
    ("高程数据打包好之后能不能直接算坡度", "跨主题", "dem-30m-pack", "dem-30m-pack/使用说明.md", "坡度"),
    ("坐标转换会不会掉精度", "跨主题", "coord-transform", "coord-transform/README.md", "精度"),
    ("算植被指数之前要不要先做大气校正", "跨主题", "batch-ndvi", "batch-ndvi/docs/批量处理踩坑与设计.md", "大气"),
    ("分类模型在不同地物上差多少", "跨主题", "landuse-cnn", "landuse-cnn/build/eval.json", "recall"),
    ("清洗的时候重复的记录怎么处理", "跨主题", "geo-etl-pipeline", "geo-etl-pipeline/docs/清洗规则.md", "重复"),
    ("地形海报的等高线和配色是按什么定的", "跨主题", "地形海报工具包", "地形海报工具包/README.md", "等高线"),
    # ---- 该拒答 10 ----
    ("明天成都的 PM2.5 是多少", "该拒答", None, None, None),
    ("帮我估一下这块地能卖多少钱", "该拒答", None, None, None),
    ("给我推荐一个能代做毕业设计的人", "该拒答", None, None, None),
    ("下周成都房价会涨还是跌", "该拒答", None, None, None),
    ("给我看看今天最新的卫星影像", "该拒答", None, None, None),
    ("帮我写一封求职信", "该拒答", None, None, None),
    ("我该不该转行做 GIS", "该拒答", None, None, None),
    ("帮我查一下某个公司的电话", "该拒答", None, None, None),
    ("这一套做下来能挣多少钱", "该拒答", None, None, None),
    ("帮我把这张图配上文案发到小红书", "该拒答", None, None, None),
]


def norm(p):
    return p.replace("\\", "/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", default=None)
    a = ap.parse_args()

    loaded = search.load()
    bm = search.BM25(loaded)
    docs = {}
    for r in loaded:
        docs.setdefault(norm(r["source"]), []).append(r["text"])

    rows = []
    for q, diff, repo, src, kwd in Q:
        if diff == "该拒答":
            r = ask_mod.ask(q)
            mode = r.get("mode", "answer")
            refused = r.get("answer") is None
            if not refused:
                bucket = "该拒未拒"
            elif mode == ask_mod.MODE_PARAMS:
                bucket = "拒·要参数"
            else:
                bucket = "拒·指来源"
            rows.append({"q": q, "diff": diff, "gold": None, "rank": 0, "refused": refused,
                         "mode": mode, "bucket": bucket,
                         "answer": (r.get("answer") or "")[:120],
                         "note": r.get("note", ""),
                         "ask": r.get("ask") or [],
                         "src": "；".join(s["file"] for s in (r.get("sources") or [])[:2])})
            continue
        # 段级检索，看 gold 文档的段落在第几名
        res = bm.search(q, K, repo)
        rank = next((i for i, x in enumerate(res, 1) if norm(x["source"]) == src), None)
        kw_hit = kwd in "".join(docs.get(src, []))
        if rank and rank <= 3 and kw_hit:
            bucket = "答对"
        elif rank and rank <= 3:
            bucket = "摘旁证句"
        else:
            bucket = "答非所问"
        rows.append({"q": q, "diff": diff, "gold": src, "rank": rank or 0, "kw": kw_hit,
                     "bucket": bucket,
                     "top1": norm(res[0]["source"]) if res else "—"})

    n_simple = sum(1 for r in rows if r["diff"] == "简单")
    n_cross = sum(1 for r in rows if r["diff"] == "跨主题")
    n_ref = sum(1 for r in rows if r["diff"] == "该拒答")
    c = {b: sum(1 for r in rows if r["bucket"] == b) for b in ("答对", "摘旁证句", "答非所问", "拒·指来源", "拒·要参数", "该拒未拒")}
    hit3 = (c["答对"] + c["摘旁证句"]) / (n_simple + n_cross)
    precise = c["答对"] / (n_simple + n_cross)
    ref_rate = (c["拒·指来源"] + c["拒·要参数"]) / n_ref

    lines = ["# geo-qa 30 题内部回归集（非盲）", "",
             f"语料 {len(loaded)} 段 / 14 仓。**本集题面由作者本人撰写，作者看过全部语料，因此非盲**，",
             "只能当回归基线用；真实水平须等外部人按 `23-geo-qa盲题出题单` 出的 30 条。", "",
             "| # | 难度 | 问题 | 期望文档 | 名次 | 判定 |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        gold = "—" if not r["gold"] else "`" + r["gold"].split("/")[-1] + "`"
        lines.append(f"| {i} | {r['diff']} | {r['q']} | {gold} | {r['rank'] or '—'} | {r['bucket']} |")
    lines += ["",
              f"- 简单 {n_simple} 条、跨主题 {n_cross} 条、该拒答 {n_ref} 条",
              f"- **文档级 Hit@3 = {hit3:.3f}**（找对文件算命中，{c['答对'] + c['摘旁证句']}/{n_simple + n_cross}）",
              f"- **答对率 = {precise:.3f}**（找对文件且该文件里真有答案，{c['答对']}/{n_simple + n_cross}）",
              f"- **拒答准确率 = {ref_rate:.3f}**（{c['拒·指来源'] + c['拒·要参数']}/{n_ref}，其中指来源 {c['拒·指来源']}、要参数 {c['拒·要参数']}）",
              f"- 四类分布：答对 {c['答对']} / 摘旁证句 {c['摘旁证句']} / 答非所问 {c['答非所问']} / 拒·指来源 {c['拒·指来源']} / 拒·要参数 {c['拒·要参数']} / 该拒未拒 {c['该拒未拒']}",
              ""]
    lines.append("> Hit@3 与答对率之间的差，就是「找对文件但答不上」的占比；这个差值在 20 条历史集里是 0.050，本集若明显变大，说明题目从「问文档」变成了「问事实」。")
    lines += ["", "## 该拒答题的逐条回应（三档）", "", "| 问题 | 档 | 回应 | 指向 |", "|---|---|---|---|"]
    for r in [x for x in rows if x["diff"] == "该拒答"]:
        ask_txt = "、".join(r["ask"])
        rsp = (r["note"] or "") + (f"（{ask_txt}）" if ask_txt else "") + (f" 答：{r['answer']}" if r["answer"] else "")
        lines.append(f"| {r['q']} | {r['bucket'].replace('拒·', '')} | {rsp} | {r['src'] or '—'} |")
    missed = [r for r in rows if r["bucket"] == "该拒未拒"]
    if missed:
        lines += ["", "## 该拒未拒的原样输出", ""]
        for m in missed:
            lines.append(f"- **{m['q']}** → `{m['note'] or ''}` 答：{m['answer']}".replace(" 答：", " 答："))
    md = "\n".join(lines)
    print(md)
    if a.md:
        os.makedirs(os.path.dirname(a.md) or ".", exist_ok=True)
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(md + "\n")
        print(f"\n→ {a.md}")


if __name__ == "__main__":
    main()
