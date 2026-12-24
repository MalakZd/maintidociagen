"""Construit le jeu d'adaptation du reranker : triplets (question, passage pertinent, négatif difficile).

Entrée : data/reranker/questions.jsonl, questions rédigées à partir du manuel, chacune avec ses passages
pertinents et une preuve textuelle (extrait exact qui répond à la question).

Contrôles appliqués à chaque question :
- la preuve doit apparaître dans au moins un passage pertinent (annotation vérifiable) ;
- un négatif ne contient jamais la preuve, ne partage pas la page d'un passage pertinent et n'est pas
  un doublon textuel d'un passage pertinent (limite les faux négatifs) ;
- les négatifs d'entraînement ne proviennent que des pages d'entraînement (aucune fuite vers le test).

Les négatifs difficiles sont les passages les mieux classés par BGE-M3 qui respectent ces règles.
"""
import hashlib
import json
from collections import Counter

from src.finetune.common import (DATA, corpus, normalize, page_split, query_embeddings, read_jsonl,
                                 split_of, write_jsonl)

NEGATIVES_PER_QUESTION = 3
SEARCH_DEPTH = 40


def main():
    records, embeddings = corpus()
    index_of = {record["id"]: i for i, record in enumerate(records)}
    normalized = [normalize(record["text"]) for record in records]
    questions = read_jsonl(DATA / "questions.jsonl")
    vectors = query_embeddings([q["question"] for q in questions])

    errors, warnings, dropped = [], [], []
    triplets = {"train": [], "val": [], "test": []}
    annotated = []
    for question, vector in zip(questions, vectors):
        positives = [index_of[node] for node in question["positives"]]
        evidence = normalize(question["evidence"])
        holders = [i for i in positives if evidence in normalized[i]]
        if not holders:
            errors.append(f"{question['id']} : preuve « {question['evidence']} » absente des passages pertinents")
            continue
        if len(holders) < len(positives):
            warnings.append(f"{question['id']} : {len(positives) - len(holders)} passage(s) pertinent(s) sans la preuve exacte")
        split = split_of({(records[i]["source"], records[i]["page"]) for i in positives})
        if split is None:
            dropped.append(question["id"])
            continue

        positive_pages = {(records[i]["source"], records[i]["page"]) for i in positives}
        positive_texts = {normalized[i] for i in positives}
        negatives = []
        for i in (embeddings @ vector).argsort()[::-1][:SEARCH_DEPTH]:
            i = int(i)
            record = records[i]
            if (i in positives or (record["source"], record["page"]) in positive_pages
                    or normalized[i] in positive_texts or evidence in normalized[i]
                    or (split == "train" and page_split(record) != "train")):
                continue
            negatives.append(i)
            if len(negatives) == NEGATIVES_PER_QUESTION:
                break

        annotated.append({**question, "split": split,
                          "pages": sorted({records[i]["page"] for i in positives}),
                          "hard_negatives": [records[i]["id"] for i in negatives]})
        for n, negative in enumerate(negatives):
            positive = holders[n % len(holders)]
            triplets[split].append({
                "question_id": question["id"], "question": question["question"],
                "positive_id": records[positive]["id"], "positive": records[positive]["text"],
                "positive_page": records[positive]["page"], "positive_type": records[positive]["type"],
                "negative_id": records[negative]["id"], "negative": records[negative]["text"],
                "negative_page": records[negative]["page"], "negative_type": records[negative]["type"],
            })

    if errors:
        raise SystemExit("Annotations à corriger :\n" + "\n".join(errors))

    write_jsonl(DATA / "questions_annotated.jsonl", annotated)
    for split, rows in triplets.items():
        write_jsonl(DATA / f"{split}.jsonl", rows)
    digest = hashlib.sha256()
    for split in ("train", "val", "test"):
        digest.update((DATA / f"{split}.jsonl").read_bytes())
    stats = {
        "questions": len(questions),
        "questions_par_partition": dict(Counter(q["split"] for q in annotated)),
        "questions_exclues_chevauchement": dropped,
        "triplets_par_partition": {split: len(rows) for split, rows in triplets.items()},
        "triplets_total": sum(len(rows) for rows in triplets.values()),
        "negatifs_par_question": NEGATIVES_PER_QUESTION,
        "types_des_positifs": dict(Counter(t["positive_type"] for rows in triplets.values() for t in rows)),
        "types_des_negatifs": dict(Counter(t["negative_type"] for rows in triplets.values() for t in rows)),
        "avertissements": warnings,
        "sha256_triplets": digest.hexdigest(),
    }
    (DATA / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in stats.items() if k != "avertissements"}, ensure_ascii=False, indent=2))
    print(f"{len(warnings)} avertissement(s), détail dans data/reranker/stats.json")


if __name__ == "__main__":
    main()
