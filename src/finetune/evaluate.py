"""Compare trois configurations de classement sur les questions de test : sans reranker, reranker d'origine,
reranker adapté. Deux jeux de candidats sont mesurés :

- dense : les 20 passages les plus proches selon BGE-M3, tous types confondus ;
- pipeline : la liste de l'application (index par type filtrés à 0,40, CLIP top 5, fusion RRF).

Métriques : nDCG@5, MRR@10 et Recall@5, avec un intervalle bootstrap apparié à 95 % sur l'écart
entre le reranker adapté et le reranker d'origine. Résultats : docs/reranker_eval.json.
"""
import argparse
import json
import time

import numpy as np

from src.finetune.common import (ADAPTED_RERANKER, BASE_RERANKER, DATA, ROOT, corpus, dense_candidates,
                                 load_cross_encoder, mrr_at, ndcg_at, pipeline_candidates, query_embeddings,
                                 read_jsonl, recall_at, rerank)

METRICS = {"ndcg@5": ndcg_at, "mrr@10": mrr_at, "recall@5": recall_at}
OUTPUT = ROOT / "docs" / "reranker_eval.json"


def bootstrap(differences: np.ndarray, rounds: int = 2000, seed: int = 0) -> list[float]:
    rng = np.random.default_rng(seed)
    means = [differences[rng.integers(0, len(differences), len(differences))].mean() for _ in range(rounds)]
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))]


def evaluate(split: str, with_pipeline: bool) -> dict:
    records, _ = corpus()
    index_of = {record["id"]: i for i, record in enumerate(records)}
    questions = [q for q in read_jsonl(DATA / "questions_annotated.jsonl") if q["split"] == split]
    vectors = query_embeddings([q["question"] for q in questions])
    models = {"reranker_origine": load_cross_encoder(BASE_RERANKER),
              "reranker_adapte": load_cross_encoder(ADAPTED_RERANKER)}
    settings = {"dense": lambda q, v: dense_candidates(v)}
    if with_pipeline:
        settings["pipeline"] = pipeline_candidates

    report = {"split": split, "questions": len(questions), "settings": {}}
    for setting, candidates_of in settings.items():
        per_question = {config: {metric: [] for metric in METRICS} for config in ("sans_reranker", *models)}
        latency = {name: [] for name in models}
        candidate_counts, in_candidates = [], 0
        examples = []
        for question, vector in zip(questions, vectors):
            relevant = {index_of[node] for node in question["positives"]}
            candidates = candidates_of(question["question"], vector)
            candidate_counts.append(len(candidates))
            in_candidates += bool(relevant & set(candidates))
            rankings = {"sans_reranker": candidates}
            for name, model in models.items():
                started = time.perf_counter()
                rankings[name] = rerank(model, question["question"], candidates)
                latency[name].append(time.perf_counter() - started)
            for config, ranking in rankings.items():
                for metric, function in METRICS.items():
                    per_question[config][metric].append(function(ranking, relevant))
            examples.append({"id": question["id"], "question": question["question"],
                             **{config: [f"p{records[i]['page']}-{records[i]['type']}" for i in r[:3]]
                                for config, r in rankings.items()}})

        summary = {config: {metric: round(float(np.mean(values)), 4) for metric, values in scores.items()}
                   for config, scores in per_question.items()}
        deltas = {}
        for metric in METRICS:
            adapted = np.asarray(per_question["reranker_adapte"][metric])
            original = np.asarray(per_question["reranker_origine"][metric])
            none = np.asarray(per_question["sans_reranker"][metric])
            deltas[metric] = {
                "adapte_moins_origine": round(float((adapted - original).mean()), 4),
                "ic95_adapte_moins_origine": [round(x, 4) for x in bootstrap(adapted - original)],
                "adapte_moins_sans": round(float((adapted - none).mean()), 4),
                "questions_ameliorees": int((adapted > original).sum()),
                "questions_degradees": int((adapted < original).sum()),
            }
        report["settings"][setting] = {
            "candidats_moyens": round(float(np.mean(candidate_counts)), 1),
            "questions_avec_un_pertinent_parmi_les_candidats": in_candidates,
            "metriques": summary,
            "ecarts": deltas,
            "latence_reranking_ms": {name: {"mediane": round(1000 * float(np.median(v)), 1),
                                            "p95": round(1000 * float(np.percentile(v, 95)), 1)}
                                     for name, v in latency.items()},
            "exemples_top3": examples[:15],
        }
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-pipeline", action="store_true", help="ne pas interroger PostgreSQL pour CLIP")
    parser.add_argument("--split", choices=["test", "val"], default="test")
    args = parser.parse_args()
    results = {args.split: evaluate(args.split, not args.no_pipeline)}
    OUTPUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    for split, report in results.items():
        for setting, data in report["settings"].items():
            print(f"\n## {split} ({report['questions']} questions), candidats {setting} "
                  f"(moyenne {data['candidats_moyens']}, pertinent présent pour "
                  f"{data['questions_avec_un_pertinent_parmi_les_candidats']})")
            print("| Configuration | nDCG@5 | MRR@10 | Recall@5 |\n|---|---:|---:|---:|")
            for config, metrics in data["metriques"].items():
                print(f"| {config} | {metrics['ndcg@5']:.3f} | {metrics['mrr@10']:.3f} | {metrics['recall@5']:.3f} |")
            print(json.dumps(data["ecarts"], ensure_ascii=False))
            print(json.dumps(data["latence_reranking_ms"], ensure_ascii=False))
    print(f"\nRésultats détaillés : {OUTPUT}")


if __name__ == "__main__":
    main()
