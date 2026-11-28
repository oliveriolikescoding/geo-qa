"""geo-qa 评测：20 条问题，三项指标（Hit@k / MRR / 答得出率），并给段级 vs 文档级对照。

gold 口径：问题对应「哪份文档」（仓 + 文件路径）。文档内关键词是否出现另算一列
「答得出」——找对了文件但答不上，不算分。

    python eval_qa.py
    python eval_qa.py --md build/eval_geo_qa.md
"""
import argparse
import os

import search

# (问题, 期望仓库, 期望文件, 关键词)
QUESTIONS = [
    ("图件六类要素分别是哪六类", "map-layout-qc", "map-layout-qc/README.md", "六类"),
    ("真实图件上单图推理召回低，分块之后变成多少", "map-layout-qc", "map-layout-qc/README.md", "分块"),
    ("版面闸门阈值是多少，负样本有没有被放行", "map-layout-qc", "map-layout-qc/README.md", "0.25"),
    ("为什么不用纯几何方法判断一张图是不是地图", "map-layout-qc", "map-layout-qc/docs/W14-域适配记录.md", "axis_density"),
    ("窄比例尺漏检怎么绕过去", "map-layout-qc", "map-layout-qc/docs/W15-拟真图件留出集.md", "窄尺"),
    ("图注检测原来按页面宽度比例判定为什么失效", "map-layout-qc", "map-layout-qc/docs/W15-拟真图件留出集.md", "左缘"),
    ("指北针误报用什么形状约束压掉", "map-layout-qc", "map-layout-qc/docs/W15-拟真图件留出集.md", "高/宽"),
    ("体检 CLI 哪几类要素缺了就不通过", "map-layout-qc", "map-layout-qc/README.md", "不通过"),
    ("成都 NDVI 两期对比结果怎么样", "ndvi-chengdu", "ndvi-chengdu/README.md", "NDVI"),
    ("地块分类用的是哪个数据集，分几类", "landuse-cnn", "landuse-cnn/README.md", "EuroSAT"),
    ("15 分钟生活圈按几类设施算完备度", "life-circle-accessibility", "life-circle-accessibility/README.md", "设施"),
    ("地铁站覆盖为什么必须在米制投影下算缓冲", "metro-coverage-analysis", "metro-coverage-analysis/README.md", "缓冲区"),
    ("GCJ-02 和 WGS84 怎么互转", "coord-transform", "coord-transform/README.md", "GCJ"),
    ("30 米 DEM 数据从哪来，许可怎么约束", "dem-30m-pack", "dem-30m-pack/README.md", "Copernicus"),
    ("住宅单价的空间交叉验证怎么做的", "spatial-price-model", "spatial-price-model/README.md", "交叉验证"),
    ("生活设施 ETL 里的去重和清洗做了什么", "geo-etl-pipeline", "geo-etl-pipeline/README.md", "去重"),
    ("批量算 NDVI 重复跑同一个文件夹会不会重算", "batch-ndvi", "batch-ndvi/README.md", "幂等"),
    ("GIS 工具箱里有裁剪和重投影命令吗", "GIS工具箱", "GIS工具箱/README.md", "裁剪"),
    ("地形海报图下那几行小字写的是什么", "地形海报工具包", "地形海报工具包/README.md", "四行"),
    ("交互地图怎么打开和部署", "gis-interactive-map", "gis-interactive-map/README.md", "部署"),
]


def norm(p):
    return p.replace("\\", "/")


def run(mode="chunk", k=10):
    bm = search.BM25(search.load())
    docs = {}
    for r in search.load():
        docs.setdefault(norm(r["source"]), []).append(r["text"])
    rows, hit1, hit3, rr, kw = [], 0, 0, 0.0, 0
    for q, repo, src, kwd in QUESTIONS:
        res = bm.search_docs(q, k, repo) if mode == "doc" else bm.search(q, k, repo)
        rank = next((i for i, r in enumerate(res, 1) if norm(r["source"]) == src), None)
        ok1 = rank == 1
        ok3 = rank is not None and rank <= 3
        kw_hit = kwd in "".join(docs.get(src, []))
        rows.append({"q": q, "gold": src, "rank": rank or 0,
                     "top1": norm(res[0]["source"]) if res else "—",
                     "ok1": ok1, "kw": kw_hit})
        hit1 += ok1
        hit3 += ok3
        rr += 1.0 / rank if rank else 0.0
        kw += kw_hit
    n = len(QUESTIONS)
    return rows, {"hit@1": hit1 / n, "hit@3": hit3 / n, "mrr@10": rr / n, "答得出率": kw / n}


def table(rows):
    lines = ["| # | 问题 | 期望文档 | 名次 | 答得出 |", "|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        lines.append(f"| {i} | {r['q']} | `{r['gold'].split('/')[-1]}` | {r['rank'] or '—'} | {'✓' if r['kw'] else '✗'} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", default=None)
    a = ap.parse_args()
    rows_c, m_c = run("chunk")
    rows_d, m_d = run("doc")
    print("段级（同一文档多段会互相挤占名额）")
    print(table(rows_c))
    print("Hit@1 = {hit@1:.3f}，Hit@3 = {hit@3:.3f}，MRR@10 = {mrr@10:.3f}，答得出率 = {答得出率:.3f}（n=20）".format(**m_c))
    print()
    print("文档级（同文档聚合后排序）")
    print(table(rows_d))
    print("Hit@1 = {hit@1:.3f}，Hit@3 = {hit@3:.3f}，MRR@10 = {mrr@10:.3f}，答得出率 = {答得出率:.3f}（n=20）".format(**m_d))
    if a.md:
        os.makedirs(os.path.dirname(a.md) or ".", exist_ok=True)
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write("# geo-qa 检索评测（20 条）\n\n")
            fh.write(f"语料 {len(search.load())} 段 / 14 仓；检索为自实现 BM25（中文按字二元组 + 停用词 + 标题仓名加权）。\n\n")
            fh.write("## 段级\n\n" + table(rows_c) + "\n\n"
                     "Hit@1 = {hit@1:.3f}，Hit@3 = {hit@3:.3f}，MRR@10 = {mrr@10:.3f}，答得出率 = {答得出率:.3f}\n\n".format(**m_c))
            fh.write("## 文档级\n\n" + table(rows_d) + "\n\n"
                     "Hit@1 = {hit@1:.3f}，Hit@3 = {hit@3:.3f}，MRR@10 = {mrr@10:.3f}，答得出率 = {答得出率:.3f}\n".format(**m_d))
        print(f"\n→ {a.md}")


if __name__ == "__main__":
    main()
