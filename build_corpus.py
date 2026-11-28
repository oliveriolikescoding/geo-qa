"""扫 GIS专题 下各仓库的 Markdown 与 build/*.json，切段成语料。

切法：先按标题切成节，再按句号/分号/换行切成 ≤400 字的段；段落不跨节，
保证「一段话只讲一件事」，检索命中时上下文不会串台。

输出：geo-qa/corpus.jsonl，每行一条：
    {"id","repo","source","title","text","chars"}
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # GIS专题
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus.jsonl")
MAX_CHARS = 400
MIN_CHARS = 40

# 不进语料的目录：数据、权重、缓存、环境
SKIP_DIRS = {"data", "data_cross", "data_real", "data_mix", "data_chart", "data_comp",
             "data_realmap", "data_fakereal", "model", "model_mix", "model_gate",
             "model_gpu_w2", "node_modules", ".git", "__pycache__", ".pytest_cache",
             "core", "geo-qa", "_业务文档", "_archive", "oliveriolikescoding"}
SKIP_FILES = {"LICENSE", "CHANGELOG.md"}


def split_sections(md_text, rel):
    """按 Markdown 标题切节。返回 [(title, body)]。"""
    lines = md_text.split("\n")
    sections, title, buf = [], "（无标题）", []
    for line in lines:
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            body = "\n".join(buf).strip()
            if body:
                sections.append((title, body))
            title, buf = m.group(2).strip(), []
        else:
            buf.append(line)
    body = "\n".join(buf).strip()
    if body:
        sections.append((title, body))
    return sections


def window(u, limit):
    """超长单元定长开窗，不丢字（避免截尾把句首吞掉）。"""
    return [u[i:i + limit] for i in range(0, len(u), limit)]


def chunk(text, limit=MAX_CHARS):
    """按句切段并贪心拼到 limit 以内；保留行分隔符，超长单句定长开窗。

    用「带分隔符的 lookbehind 切分」而不是 join 空串，否则 Markdown 代码块与
    表格行会被粘成一行（实测会把 `buffer(800)` 代码粘成句子，污染摘句）。
    """
    units = []
    for u in re.split(r"(?<=[。！？；\n])", text):
        if not u or not u.strip():
            continue
        units.append(u.rstrip() + ("\n" if u.endswith("\n") else ""))
    out, cur = [], ""
    for u in units:
        pieces = window(u, limit) if len(u) > limit else [u]
        for piece in pieces:
            if len(cur) + len(piece) <= limit:
                cur += piece
            else:
                if cur.strip():
                    out.append(cur)
                cur = piece
    if cur.strip():
        out.append(cur)
    return [c.strip() for c in out if len(c.strip()) >= MIN_CHARS]


def json_to_text(obj, prefix=""):
    """把 build/*.json 的摘要压成可检索文本：只取标量字段，两层以内。"""
    parts = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (str, int, float, bool)):
                parts.append(f"{k}={v}")
            elif isinstance(v, dict) and len(v) < 30:
                parts.append(json_to_text(v, k + "."))
            elif isinstance(v, list) and len(v) <= 8 and all(isinstance(x, (str, int, float)) for x in v):
                parts.append(f"{k}={','.join(str(x) for x in v)}")
    return "；".join(p for p in parts if p)


def main():
    recs = []
    repos = sorted(d for d in os.listdir(ROOT)
                   if os.path.isdir(os.path.join(ROOT, d)) and d not in SKIP_DIRS)
    for repo in repos:
        base = os.path.join(ROOT, repo)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, ROOT).replace("\\", "/")
                if fn.endswith(".md") and fn not in SKIP_FILES:
                    try:
                        txt = open(full, encoding="utf-8").read()
                    except (UnicodeDecodeError, OSError):
                        continue
                    for title, body in split_sections(txt, rel):
                        for k, c in enumerate(chunk(body)):
                            recs.append({"repo": repo, "source": rel, "title": title,
                                         "text": c, "chars": len(c)})
                elif fn.endswith(".json") and "build" in rel.split("/"):
                    if os.path.getsize(full) > 400_000:
                        continue
                    try:
                        obj = json.load(open(full, encoding="utf-8"))
                    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                        continue
                    flat = json_to_text(obj)
                    if flat:
                        for c in chunk(flat):
                            recs.append({"repo": repo, "source": rel, "title": os.path.splitext(fn)[0],
                                         "text": c, "chars": len(c)})

    for i, r in enumerate(recs, 1):
        r["id"] = f"C{i:05d}"
    with open(OUT, "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps({"id": r["id"], "repo": r["repo"], "source": r["source"],
                                 "title": r["title"], "text": r["text"], "chars": r["chars"]},
                                ensure_ascii=False) + "\n")

    per_repo = {}
    for r in recs:
        per_repo[r["repo"]] = per_repo.get(r["repo"], 0) + 1
    print(f"仓库 {len(repos)} 个，语料 {len(recs)} 段，平均 {sum(r['chars'] for r in recs) / max(1, len(recs)):.0f} 字")
    for k in sorted(per_repo, key=lambda x: -per_repo[x]):
        print(f"  {k:<24} {per_repo[k]:>4} 段")
    print(f"→ {OUT}")


if __name__ == "__main__":
    main()
