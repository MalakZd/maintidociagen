from io import BytesIO
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from src.agent import photo


class PhotoQuestionTests(unittest.TestCase):
    def test_unreadable_photo_requests_clarification_without_loading_agent(self):
        image = BytesIO()
        Image.new("RGB", (320, 200), "gray").save(image, format="PNG")
        load_agent = Mock()

        reply, steps, images = photo.answer_photo("Où est le schéma du panneau ?", image.getvalue(), load_agent)

        self.assertEqual(reply.clarification, photo.BETTER_PHOTO)
        self.assertFalse(reply.citations or steps or images)
        load_agent.assert_not_called()

    def test_readable_panel_without_model_number_still_searches_for_diagram(self):
        observation = photo.PhotoObservation(
            description="Panneau de commande avec écran et boutons.",
            uncertainties=["Référence du panneau illisible."],
            clarification="Peux-tu préciser la référence du panneau ?",
        )

        def search(question, *, verbose, image_results, document_sources, visual_context):
            self.assertEqual(visual_context, observation.description)
            document_sources.append(("pacific_compresseur_plongee", 23, "image", 0.6))
            return "La figure du panneau se trouve à la page 23.", [], []

        agent = Mock()
        agent.run_agent.side_effect = search
        with patch.object(photo, "analyze_photo", return_value=observation):
            reply, _, _ = photo.answer_photo("Où est le schéma du panneau ?", b"photo", lambda: agent)

            self.assertEqual([citation.page for citation in reply.citations], [23])
            self.assertIsNone(reply.clarification)

            agent.run_agent.side_effect = None
            agent.run_agent.return_value = ("", [], [])
            reply, _, _ = photo.answer_photo("Où est le schéma du panneau ?", b"photo", lambda: agent)
            self.assertEqual(reply.clarification, observation.clarification)
            self.assertFalse(reply.citations)
