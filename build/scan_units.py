"""扫语料里「数字 + 单位」的句子，按仓库分组，供人工判「这是口径还是事实」。
只做列举，不做判断：哪些该标「（本项目口径）」由人定，脚本不代判。
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

PAT = re.compile(r"\d+(?:\.\d+)?\s*(?:米|m|km|公里|分钟|小时|天|年|类|档|个|条|%|μg|摄氏度|℃)")
LIMIT = re.compile(r"口径|按|本项目|自定|设定|本仓|取整|约")


def main():
    rows = []
    with open(os.path.join(os.path.dirname(HERE), "corpus.jsonl"), encoding="utf-8") as fh:
        for ln in fh:
            r = json.loads(ln)
            text = r["text"]
            for s in re.split(r"(?<=[。；！？])|\n", text):
                s = s.strip()
                if not PAT.search(s) or len(s) < 6:
                    continue
                rows.append({"repo": r["repo"], "file": r["source"], "title": r["title"],
                             "sent": s[:160], "limited": bool(LIMIT.search(s))})
    rows.sort(key=lambda x: (x["repo"], x["file"]))
    print(f"共 {len(rows)} 句带数字+单位；其中已带限定词 {sum(1 for r in rows if r['limited'])} 句")
    for r in rows:
        flag = "已限" if r["limited"] else "待判"
        print(f"[{flag}] {r['file']} §{r['title']} | {r['sent']}")


if __name__ == "__main__":
    main()
