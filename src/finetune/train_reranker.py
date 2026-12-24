"""Adapte le reranker multilingue mMiniLMv2 aux triplets du manuel.

Perte par paire (RankNet) : pour chaque triplet, le passage pertinent doit obtenir un score supérieur
au négatif difficile. La meilleure époque est choisie sur le MRR@10 de validation (candidats BGE-M3 top 20),
jamais sur le test. Le modèle est enregistré sous .runtime/models/maintidoc-reranker-v1 et sa fiche
(hyperparamètres, empreintes des données et des poids, métriques de validation) dans models/reranker/.
"""
import argparse
import hashlib
import json
import os
import random
import time
from datetime import datetime, timezone

import numpy as np
import torch

from src.finetune.common import (ADAPTED_NAME, ADAPTED_RERANKER, BASE_RERANKER, BASE_RERANKER_REVISION, DATA,
                                 ROOT, corpus, dense_candidates, load_cross_encoder, mrr_at, ndcg_at,
                                 passage_text, query_embeddings, read_jsonl, rerank)

CARD = ROOT / "models" / "reranker" / f"{ADAPTED_NAME}.json"


def sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def validation_scores(model, questions) -> dict:
    records, _ = corpus()
    index_of = {record["id"]: i for i, record in enumerate(records)}
    vectors = query_embeddings([q["question"] for q in questions])
    mrr, ndcg = [], []
    for question, vector in zip(questions, vectors):
        relevant = {index_of[node] for node in question["positives"]}
        ranking = rerank(model, question["question"], dense_candidates(vector))
        mrr.append(mrr_at(ranking, relevant))
        ndcg.append(ndcg_at(ranking, relevant))
    return {"mrr@10": float(np.mean(mrr)), "ndcg@5": float(np.mean(ndcg))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--trainable-layers", type=int, default=6,
                        help="couches hautes de l'encodeur entraînées ; embeddings et couches basses gelés")
    parser.add_argument("--batch-size", type=int, default=8, help="triplets par pas")
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(os.cpu_count() or 4)

    triplets = read_jsonl(DATA / "train.jsonl")
    val_questions = [q for q in read_jsonl(DATA / "questions_annotated.jsonl") if q["split"] == "val"]
    model = load_cross_encoder(BASE_RERANKER)
    network, tokenizer = model.model, model.tokenizer
    # Sur CPU, la matrice d'embeddings (250 000 tokens) domine le coût de l'optimiseur ; avec un millier
    # de triplets, la geler avec les couches basses limite aussi le surapprentissage.
    layers = network.base_model.encoder.layer
    for parameter in network.base_model.embeddings.parameters():
        parameter.requires_grad = False
    for layer in layers[:len(layers) - args.trainable_layers]:
        for parameter in layer.parameters():
            parameter.requires_grad = False
    trainable = [parameter for parameter in network.parameters() if parameter.requires_grad]
    print(f"Paramètres entraînés : {sum(p.numel() for p in trainable):,} / "
          f"{sum(p.numel() for p in network.parameters()):,}", flush=True)

    initial = validation_scores(model, val_questions)
    print(f"Validation avant adaptation : {initial}", flush=True)

    steps = args.epochs * ((len(triplets) + args.batch_size - 1) // args.batch_size)
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.01)
    warmup = max(1, steps // 10)
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda step: (step + 1) / warmup if step < warmup else max(0.0, (steps - step) / max(1, steps - warmup)))

    best = {"epoch": 0, **initial}
    history = [{"epoch": 0, **initial}]
    started = time.time()
    ADAPTED_RERANKER.parent.mkdir(parents=True, exist_ok=True)
    for epoch in range(1, args.epochs + 1):
        network.train()
        random.shuffle(triplets)
        losses = []
        for start in range(0, len(triplets), args.batch_size):
            batch = triplets[start:start + args.batch_size]
            texts = [(t["question"], passage_text({"text": t["positive"]})) for t in batch]
            texts += [(t["question"], passage_text({"text": t["negative"]})) for t in batch]
            encoded = tokenizer([q for q, _ in texts], [p for _, p in texts], padding=True, truncation=True,
                                max_length=256, return_tensors="pt")
            logits = network(**encoded).logits.view(-1)
            positive, negative = logits[:len(batch)], logits[len(batch):]
            loss = torch.nn.functional.softplus(negative - positive).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(trainable, 1.0)
            optimizer.step()
            scheduler.step()
            optimizer.zero_grad()
            losses.append(loss.item())
            if len(losses) % 20 == 0:
                print(f"  époque {epoch}, pas {len(losses)} : perte {np.mean(losses[-20:]):.3f} "
                      f"({time.time() - started:.0f} s)", flush=True)
        network.eval()
        with torch.no_grad():
            scores = validation_scores(model, val_questions)
        entry = {"epoch": epoch, "train_loss": float(np.mean(losses)), **scores}
        history.append(entry)
        print(f"Époque {epoch} : {entry} ({time.time() - started:.0f} s)", flush=True)
        if scores["mrr@10"] > best["mrr@10"]:
            best = {"epoch": epoch, **scores}
            model.save(str(ADAPTED_RERANKER))

    if best["epoch"] == 0:
        raise SystemExit("Aucune époque n'améliore la validation : le modèle d'origine est conservé, rien n'est publié.")

    CARD.parent.mkdir(parents=True, exist_ok=True)
    card = {
        "name": ADAPTED_NAME,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_model": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
        "base_revision": BASE_RERANKER_REVISION,
        "weights_path": str(ADAPTED_RERANKER.relative_to(ROOT)).replace("\\", "/"),
        "weights_sha256": sha256(ADAPTED_RERANKER / "model.safetensors"),
        "train_data": {"file": "data/reranker/train.jsonl", "triplets": len(triplets),
                       "sha256": sha256(DATA / "train.jsonl")},
        "validation": {"file": "data/reranker/questions_annotated.jsonl (split=val)",
                       "questions": len(val_questions), "candidates": "BGE-M3 top 20"},
        "hyperparameters": {"loss": "RankNet (softplus(s_neg - s_pos))", "epochs": args.epochs,
                            "batch_triplets": args.batch_size, "lr": args.lr, "weight_decay": 0.01,
                            "warmup": "10 % linéaire puis décroissance linéaire", "max_length": 256,
                            "grad_clip": 1.0, "seed": args.seed, "device": "cpu",
                            "trainable_layers": f"{args.trainable_layers} couches hautes + tête (embeddings gelés)"},
        "selected_epoch": best["epoch"],
        "history": history,
        "training_seconds": round(time.time() - started),
        "torch": torch.__version__,
    }
    CARD.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Modèle adapté enregistré dans {ADAPTED_RERANKER} (époque {best['epoch']}), fiche : {CARD}")


if __name__ == "__main__":
    main()
