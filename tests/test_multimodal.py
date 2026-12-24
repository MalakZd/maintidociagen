import unittest
from unittest.mock import Mock, patch

from src.retrieval.multimodal import Candidate, fuse_rankings, indexed_candidate, rerank, visual_candidates


class MultimodalRankingTests(unittest.TestCase):
    @patch("src.retrieval.multimodal._image_descriptions", return_value={})
    def test_fusion_merges_the_same_figure_and_keeps_distinct_passages(self, _):
        figure = indexed_candidate(Mock(
            metadata={"source": "pacific", "page": 23, "type": "image", "image_path": "figures/p023.png"},
            text="Panneau électronique",
        ))
        visual = visual_candidates([("pacific", 23, "figures\\p023.png", 0.3)])[0]
        text = Candidate("pacific", 23, "text", "passage-1", "Panneau de commande")
        another = Candidate("pacific", 23, "text", "passage-2", "Commandes électroniques")
        table = Candidate("pacific", 23, "table", "table-1", "Bouton et fonction")

        fused = fuse_rankings([[text, another], [table], [figure], [visual]])

        self.assertEqual([candidate.key for candidate in fused], [figure.key, text.key, table.key, another.key])
        self.assertEqual(fused[0].passage, figure.passage)
        self.assertEqual(fused[0].clip_score, 0.3)

    def test_reranker_changes_order_without_changing_candidates(self):
        other = Candidate("pacific", 34, "image", "carter.png", "Vue éclatée du carter")
        target = Candidate("pacific", 23, "image", "panneau.png", "Panneau de commande électronique")
        model = Mock()
        model.predict.return_value = [-5.1, 2.2]
        fused = [other, target]
        with patch("src.retrieval.multimodal._load_reranker", return_value=model), \
                patch("src.retrieval.multimodal.reranker_name", return_value="test-reranker"):
            ranked, model_name = rerank("Où est le schéma du panneau ?", fused)

        self.assertEqual(ranked, [target, other])
        self.assertEqual(fused, [other, target])
        self.assertTrue(model_name)

    def test_reranker_missing_weights_keeps_fusion_order(self):
        candidate = Candidate("pacific", 23, "image", "panneau.png", "Panneau électronique")
        with patch("src.retrieval.multimodal._load_reranker", side_effect=FileNotFoundError):
            self.assertEqual(rerank("Où est le panneau ?", [candidate]), ([candidate], None))


class RerankerChoiceTests(unittest.TestCase):
    def test_adapted_reranker_is_used_only_when_its_weights_exist(self):
        import tempfile
        from pathlib import Path
        from src.retrieval import multimodal

        with tempfile.TemporaryDirectory() as folder, patch.object(multimodal, "MODELS", Path(folder)):
            with patch.dict("os.environ", {}, clear=False):
                self.assertEqual(multimodal.reranker_name(), multimodal.ORIGINAL_RERANKER)
                weights = Path(folder) / multimodal.ADAPTED_RERANKER
                weights.mkdir()
                (weights / "model.safetensors").write_bytes(b"")
                self.assertEqual(multimodal.reranker_name(), multimodal.ADAPTED_RERANKER)
            with patch.dict("os.environ", {"MAINTIDOC_RERANKER": "origine"}):
                self.assertEqual(multimodal.reranker_name(), multimodal.ORIGINAL_RERANKER)
