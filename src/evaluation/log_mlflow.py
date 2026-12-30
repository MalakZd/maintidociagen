"""Enregistre dans MLflow les mesures déjà produites (reranker et étape 4).

    pip install mlflow-skinny
    python -m src.evaluation.log_mlflow
"""
import json

from src.config import ROOT, RUNTIME


def flatten(value, prefix=""):
    """Mesures numériques d'un dictionnaire imbriqué, avec des noms acceptés par MLflow."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from flatten(item, f"{prefix}{key}/".replace("@", "_at_"))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield prefix.rstrip("/"), float(value)


def main():
    import mlflow

    mlflow.set_tracking_uri(f"sqlite:///{(RUNTIME / 'mlflow.sqlite3').as_posix()}")
    mlflow.set_experiment("maintidoc")
    card = json.loads((ROOT / "models" / "reranker" / "maintidoc-reranker-v1.json").read_text(encoding="utf-8"))
    evaluation = json.loads((ROOT / "docs" / "evaluation_etape4.json").read_text(encoding="utf-8"))
    for name, values in [("reranker-v1", card), ("etape4-evaluation", evaluation["summary"])]:
        with mlflow.start_run(run_name=name):
            metrics = dict(flatten(values))
            mlflow.log_metrics(metrics)
            mlflow.log_params({key: str(value)[:250] for key, value in values.items() if isinstance(value, str)})
            print(f"{name} : {len(metrics)} mesures")


if __name__ == "__main__":
    main()
