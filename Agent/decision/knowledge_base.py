"""NeuroGrip 只读文献查询。示例：python -m decision.knowledge_base "腕管综合征" """

import argparse
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import unicodedata

DATABASE = (Path(__file__).resolve().parents[2] / "AI Rehabilitation Coach Agent"
            / "Knowledge Base" / "neurogrip.sqlite3")


def _connect(path):
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def search(query: str = "", *, owner=None, game=None, condition=None, db_path=DATABASE) -> list[dict]:
    """检索仅供研究的记录，附原表位置及书目。空格分隔的词需同时命中。"""
    tokens = unicodedata.normalize("NFKC", query).casefold().split()
    filters, params = [], []
    if owner is not None:
        filters.append("r.owner = ? COLLATE NOCASE")
        params.append(owner)
    if game is not None:
        filters.append("r.game_id = ?")
        params.append(game)
    if condition is not None:
        filters.append("r.condition_zh = ?")
        params.append(condition)
    for term in tokens:
        if len(term) < 3:
            # trigram 不索引短于三个字符的词，例如「卒中」。
            filters.append("instr(idx.body, ?) > 0")
            params.append(term)
        else:
            filters.append("idx.body MATCH ?")
            params.append('"' + term.replace('"','""') + '"')
    sql = "SELECT r.* FROM research r JOIN search_index idx ON r.record_id=idx.record_id"
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    with closing(_connect(db_path)) as db:
        records = [dict(row) for row in db.execute(sql+" ORDER BY r.record_id",params)]
        for item in records:
            refs = db.execute("SELECT * FROM bibliography WHERE record_id=? ORDER BY position",
                              (item["record_id"],))
            item["references"] = [dict(ref) for ref in refs]
    return records


def review_queue(*, db_path=DATABASE) -> list[dict]:
    """单独查看有冲突的来源与复核原因，不返回有冲突的训练参数。"""
    with closing(_connect(db_path)) as db:
        return [dict(r) for r in db.execute(
            "SELECT record_id,owner,source_row,topic_zh,review_note,original_url "
            "FROM review_queue ORDER BY record_id")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="文献检索，不生成康复方案")
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--owner", choices=["Kara","Kevin"])
    parser.add_argument("--game", choices=["balloon_flight","rhythm_training"])
    parser.add_argument("--review", action="store_true", help="查看冲突记录")
    parser.add_argument("--json", action="store_true", help="导出含来源的结构化结果")
    args = parser.parse_args()
    rows = review_queue() if args.review else search(args.query, owner=args.owner, game=args.game)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print(f"{len(rows)} 条{'待复核' if args.review else '研究'}记录")
        for item in rows:
            print(f"\n{item['record_id']}  {item['topic_zh']}  ({item['owner']} 第 {item['source_row']} 行)")
            if args.review:
                print(item["review_note"], item["original_url"])
            else:
                print(item["findings"])
                if item["review_note"]:
                    print("核对备注", item["review_note"])
                for ref in item["references"]:
                    print(ref["first_author"], ref["year"], ref["url"])
