"""geo-qa 三条冒烟测：拒答、检索命中、清单类回表。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ask
import search


def test_refuse_out_of_corpus():
    r = ask.ask("今天成都天气怎么样")
    assert r["answer"] is None
    assert "未作答" in r["note"]


def test_hit_known_question():
    r = ask.ask("窄比例尺为什么漏检")
    assert r["answer"] and "窄尺" in r["answer"]
    assert r["source"]["file"].endswith("W15-拟真图件留出集.md")


def test_table_answer_lists_all_six():
    r = ask.ask("图件六类要素是哪六类")
    assert r["answer"] and r["answer"].count("·") >= 5
    for cls in ("图例", "指北针", "比例尺", "图题", "图注", "色标"):
        assert cls in r["answer"]


def test_bm25_doc_dedup():
    bm = search.BM25(search.load())
    rows = bm.search_docs("缓冲区投影", k=3, repo="metro-coverage-analysis")
    assert rows and all(r["repo"] == "metro-coverage-analysis" for r in rows)
    assert len({r["source"] for r in rows}) == len(rows)
