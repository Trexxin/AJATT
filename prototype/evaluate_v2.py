"""Runs the bigger question set (eval_questions_v2.json) and the original 12 questions.

Saves the ranks, answer and judge scores for every question, then prints a summary per set.

Usage (from the repo root):
    python prototype/evaluate_v2.py
"""
import json

from evaluate import judge, post_level_hit
from pipeline import ask
from retrieve import dense_only, retrieve, sparse_only

QUESTIONS_PATH = "prototype/eval_questions_v2.json"
OLD_QUESTIONS_PATH = "prototype/eval_questions.json"
RESULTS_PATH = "prototype/example_outputs/eval_v2_results.json"
DEPTH = 100  # how far down each ranking to look for the gold post
REFUSAL = "don't have enough information"


def first_gold_rank(search, question, gold_slugs):
    """Rank of the first result from a gold post, or None if it isn't in the top 100."""
    return post_level_hit(search(question, top_k=DEPTH), gold_slugs)


def load_questions():
    with open(QUESTIONS_PATH, encoding="utf-8") as f:
        items = json.load(f)
    # the original 12 go through the same run so the old numbers can be checked
    with open(OLD_QUESTIONS_PATH, encoding="utf-8") as f:
        for item in json.load(f):
            item["set"] = "prototype_refusal" if item["expected_refusal"] else "prototype"
            items.append(item)
    return items


def run_questions(items):
    results = []
    for n, item in enumerate(items, start=1):
        question = item["question"]
        gold = item["gold_slugs"]
        row = {"id": item["id"], "set": item["set"], "question": question, "gold_slugs": gold}

        if gold:
            row["dense_rank"] = first_gold_rank(dense_only, question, gold)
            row["sparse_rank"] = first_gold_rank(sparse_only, question, gold)
            row["hybrid_rank"] = first_gold_rank(retrieve, question, gold)
            # BM25 again without the "?" on the last word
            row["sparse_rank_no_qmark"] = first_gold_rank(sparse_only, question.rstrip("?"), gold)

        # keyword queries only test retrieval, so they don't get an answer
        if item["set"] != "keywords":
            answer, chunks = ask(question)
            row["answer"] = answer
            row["sources"] = [c["slug"] for c in chunks]
            row["refused"] = REFUSAL in answer.lower().replace("\u2019", "'")
            if gold:
                row["faithfulness"], row["relevance"] = judge(question, chunks, answer)

        results.append(row)
        # save after every question so a run that dies keeps what it finished
        with open(RESULTS_PATH, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
        print(f"{n}/{len(items)} {item['id']}")
    return results


def print_summary(results):
    print("\n--- Retrieval ---")
    for name in ("prototype", "core", "paraphrase", "keywords"):
        rows = [r for r in results if r["set"] == name]
        print(f"\n{name} (n={len(rows)})")
        for label, key in [("dense-only", "dense_rank"),
                           ("sparse-only", "sparse_rank"),
                           ("hybrid-RRF", "hybrid_rank")]:
            ranks = [r[key] for r in rows]
            line = f"{label:12s}"
            for k in (1, 3, 5, 10):
                hits = sum(1 for rank in ranks if rank is not None and rank <= k)
                line += f"  Hit@{k}={hits / len(rows):.2f}"
            mrr = sum(1 / rank for rank in ranks if rank is not None and rank <= 10) / len(rows)
            print(line + f"  MRR={mrr:.2f}")

    print("\n--- Generation ---")
    for name in ("prototype", "core", "paraphrase"):
        scored = [r for r in results if r["set"] == name and r.get("faithfulness") is not None]
        faithfulness = sum(r["faithfulness"] for r in scored) / len(scored)
        relevance = sum(r["relevance"] for r in scored) / len(scored)
        print(f"{name:12s}  Faithfulness={faithfulness:.2f}  Relevance={relevance:.2f}  (n={len(scored)})")

    print("\n--- Refusals ---")
    for name in ("prototype_refusal", "out_of_scope", "false_premise"):
        rows = [r for r in results if r["set"] == name]
        refused = sum(1 for r in rows if r["refused"])
        print(f"{name:18s} {refused} of {len(rows)} answers had the refusal sentence")


if __name__ == "__main__":
    results = run_questions(load_questions())
    print_summary(results)
