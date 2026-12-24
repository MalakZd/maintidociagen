import json
import math
import unittest
from pathlib import Path

from src.finetune.common import mrr_at, ndcg_at, normalize, recall_at, split_of

DATA = Path(__file__).resolve().parents[1] / "data" / "reranker"


def read(name):
    with (DATA / name).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


class MetricTests(unittest.TestCase):
    def test_metrics_on_a_known_ranking(self):
        ranking, relevant = [7, 3, 9, 1], {3, 1}
        self.assertAlmostEqual(mrr_at(ranking, relevant), 0.5)
        ideal = 1 + 1 / math.log2(3)
        self.assertAlmostEqual(ndcg_at(ranking, relevant), (1 / math.log2(3) + 1 / math.log2(5)) / ideal)
        self.assertEqual(recall_at(ranking, relevant), 1.0)
        self.assertEqual(mrr_at([5, 6], relevant), 0.0)
        self.assertEqual(ndcg_at([], relevant), 0.0)

    def test_normalize_ignores_markdown_and_apostrophes(self):
        self.assertEqual(normalize("|**Vidange** de l’huile|"), normalize("vidange de l'huile"))

    def test_split_is_none_when_pages_cross_partitions(self):
        self.assertEqual(split_of({("pacific_compresseur_plongee", 16)}), "train")
        self.assertEqual(split_of({("pacific_compresseur_plongee", 17)}), "test")
        self.assertEqual(split_of({("demo_upload_atelier_orion", 2)}), "test")
        self.assertIsNone(split_of({("pacific_compresseur_plongee", 16), ("pacific_compresseur_plongee", 17)}))


@unittest.skipUnless((DATA / "questions_annotated.jsonl").is_file(), "jeu de données non construit")
class DatasetTests(unittest.TestCase):
    def test_partitions_do_not_share_questions_or_relevant_pages(self):
        corpus = {r["id"]: (r["source"], r["page"]) for r in read("corpus.jsonl")}
        pages = {split: set() for split in ("train", "val", "test")}
        for question in read("questions_annotated.jsonl"):
            pages[question["split"]].update(corpus[node] for node in question["positives"])
        self.assertFalse(pages["train"] & pages["test"])
        self.assertFalse(pages["train"] & pages["val"])
        self.assertFalse(pages["val"] & pages["test"])
        ids = {split: {t["question_id"] for t in read(f"{split}.jsonl")} for split in ("train", "val", "test")}
        self.assertFalse(ids["train"] & ids["test"])
        self.assertFalse(ids["train"] & ids["val"])

    def test_training_negatives_never_come_from_test_or_validation_pages(self):
        corpus = {r["id"]: r for r in read("corpus.jsonl")}
        for triplet in read("train.jsonl"):
            negative = corpus[triplet["negative_id"]]
            self.assertEqual(split_of({(negative["source"], negative["page"])}), "train", triplet["question_id"])

    def test_negatives_do_not_contain_the_evidence(self):
        evidence = {q["id"]: normalize(q["evidence"]) for q in read("questions_annotated.jsonl")}
        for split in ("train", "val", "test"):
            for triplet in read(f"{split}.jsonl"):
                self.assertNotIn(evidence[triplet["question_id"]], normalize(triplet["negative"]))
                self.assertIn(evidence[triplet["question_id"]], normalize(triplet["positive"]))

    def test_dataset_size_matches_the_roadmap(self):
        total = sum(len(read(f"{split}.jsonl")) for split in ("train", "val", "test"))
        self.assertGreaterEqual(total, 800)
        self.assertLessEqual(total, 1500)
