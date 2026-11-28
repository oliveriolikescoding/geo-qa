"""生成 examples/qa_demo.md：跑固定问题集，把真实答句、出处、候选原样落盘。

用法：python make_demo.py
全部走 ask.ask()，不联网、不调模型，答句即语料原文。
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ask as A  # noqa: E402

QUESTIONS = [
    ("窄比例尺为什么漏检", "为什么类"),
    ("图件六类要素是哪六类", "清单类（命中表格直接回表）"),
    ("坐标转换为什么不能直接套公式", "为什么类"),
    ("NDVI 两期为什么做偏移校正", "为什么类"),
    ("拼图页怎么分面板", "怎么类"),
    ("今天成都天气怎么样", "语料外——用来看拒答闸"),
]

HEAD = """# geo-qa 真实问答样例

本文件由 `make_demo.py` 生成，答句全部是 `ask.py` 的真实输出，没有手工润色。
生成方式：`python make_demo.py`（纯标准库，不联网、不调模型）。

每题依次给出：**问句 → 答句（原文摘句或整表）→ 出处（仓 / 文件 / 小节 / 分数）→ 其他候选**。
最后一条故意问语料外的事，用来看两道拒答闸是否真的会拒。
"""


def esc(s):
    return (s or "").replace("\r", "").strip()


def main():
    out = [HEAD]
    n_answered = 0
    for q, kind in QUESTIONS:
        doc = A.ask(q)
        out.append("## 问：%s\n" % q)
        out.append("*%s*\n" % kind)
        if not doc.get("answer"):
            out.append("> **%s**：%s\n" % ("拒·要参数" if doc.get("mode") == "need_params" else "拒·指来源",
                                          doc.get("note") or "语料里没有相关内容"))
            for i, x in enumerate(doc.get("ask") or [], 1):
                out.append("%d. %s" % (i, x))
            for s in (doc.get("sources") or [])[:3]:
                out.append("- 库里可参考：`%s` §%s（score %.1f）" % (s["file"], s["section"], s["score"]))
            out.append("\n（不拼一个像答案的东西；给的是下一步该去哪儿。）\n")
            continue
        n_answered += 1
        ans = esc(doc["answer"])
        if ans.startswith("·") or "|" in ans:                 # 表格类答案原样保留
            out.append("```text\n%s\n```\n" % ans)
        else:
            out.append("> %s\n" % ans.replace("\n", "\n> "))
        src = doc.get("source") or {}
        out.append("**出处**：`%s` §%s（score %.3f）\n"
                   % (src.get("file", "?"), src.get("section", "?"), float(doc.get("score") or 0)))
        alts = doc.get("alternatives") or []
        if alts:
            out.append("**其他候选**：" + "；".join(
                "`%s` §%s" % (a.get("file", "?"), a.get("section", "?")) for a in alts[:3]) + "\n")
        out.append("")

    out.append("---\n\n共 %d 问，%d 问给出带出处的答句，%d 问按拒答闸拒答。"
               % (len(QUESTIONS), n_answered, len(QUESTIONS) - n_answered))
    path = os.path.join(HERE, "examples", "qa_demo.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    io.open(path, "w", encoding="utf-8", newline="\n").write("\n".join(out).rstrip() + "\n")
    print("→", path)


if __name__ == "__main__":
    main()
