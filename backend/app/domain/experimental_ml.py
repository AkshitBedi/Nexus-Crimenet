"""Experimental synthetic ML evaluation pipeline (strictly separate from production scoring)."""

from dataclasses import dataclass
from typing import Any


class ExperimentalMLUnavailableError(RuntimeError):
    """Raised when optional numpy/scikit-learn ML dependencies are not installed."""


FEATURE_NAMES: tuple[str, ...] = (
    "relationship_strength",
    "evidence_diversity",
    "temporal_relevance",
    "hop_parsimony",
    "independent_source_count",
    "contradiction_penalty",
    "bridge_betweenness_max",
)


@dataclass(frozen=True)
class CalibrationBin:
    mean_predicted_probability: float
    fraction_of_positives: float


@dataclass(frozen=True)
class FeatureImportanceItem:
    feature: str
    standardized_coefficient: float


@dataclass(frozen=True)
class ExperimentalMLEvaluation:
    """Outputs of a reproducible synthetic Logistic Regression experiment."""

    status: str
    model_name: str
    random_seed: int
    total_samples: int
    train_samples: int
    test_samples: int
    positive_rate_test: float
    accuracy: float
    precision: float
    recall: float
    f1: float
    roc_auc: float
    brier_score: float
    calibration_bins: list[CalibrationBin]
    feature_importances: list[FeatureImportanceItem]
    label_assumptions: list[str]
    disclaimer: str


def generate_synthetic_path_dataset(
    *,
    n_samples: int = 600,
    seed: int = 42,
) -> tuple[Any, Any]:
    """Generate deterministic synthetic feature vectors and synthetic structural-corroboration labels.

    Synthetic Label Generation Assumptions:
    - Samples represent synthetic path feature vectors rather than real-world case records.
    - Binary target `y=1` denotes simulated 'structurally corroborated synthetic path' defined by a
      latent linear-plus-noise rule over synthetic strength, diversity, temporal alignment,
      hop parsimony, and contradiction penalty.
    """
    try:
        import numpy as np
    except ImportError as exc:
        raise ExperimentalMLUnavailableError(
            "Optional ML dependencies (numpy, scikit-learn) are not installed in this deployment."
        ) from exc

    rng = np.random.default_rng(seed)

    strength = rng.uniform(0.25, 0.98, size=n_samples)
    diversity = rng.uniform(0.15, 1.0, size=n_samples)
    temporal = rng.uniform(0.20, 1.0, size=n_samples)
    hops = rng.integers(1, 5, size=n_samples)
    hop_parsimony = 1.0 / hops
    ind_sources = rng.integers(1, 5, size=n_samples).astype(float)
    contradiction = rng.uniform(0.0, 0.45, size=n_samples)
    bridge_bc = rng.uniform(0.0, 0.85, size=n_samples)

    X = np.column_stack(
        [
            strength,
            diversity,
            temporal,
            hop_parsimony,
            ind_sources,
            contradiction,
            bridge_bc,
        ]
    )

    latent = (
        2.4 * strength
        + 1.9 * diversity
        + 1.4 * temporal
        + 1.6 * hop_parsimony
        + 0.45 * ind_sources
        - 3.2 * contradiction
        + 0.8 * bridge_bc
        - 4.8
        + rng.normal(0.0, 0.45, size=n_samples)
    )
    y = (latent > 0.0).astype(int)
    return X, y


def run_experimental_ml_evaluation(
    *,
    n_samples: int = 600,
    test_size: float = 0.30,
    seed: int = 42,
) -> ExperimentalMLEvaluation:
    """Train and evaluate a synthetic Logistic Regression baseline on held-out test data."""
    try:
        import numpy as np
        from sklearn.calibration import calibration_curve
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import (
            accuracy_score,
            brier_score_loss,
            f1_score,
            precision_score,
            recall_score,
            roc_auc_score,
        )
        from sklearn.model_selection import train_test_split
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except ImportError as exc:
        raise ExperimentalMLUnavailableError(
            "Optional ML dependencies (numpy, scikit-learn) are not installed in this deployment."
        ) from exc

    X, y = generate_synthetic_path_dataset(n_samples=n_samples, seed=seed)

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        stratify=y,
        random_state=seed,
    )

    pipeline = Pipeline(
        steps=[
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1000, random_state=seed)),
        ]
    )
    pipeline.fit(X_train, y_train)

    y_pred = pipeline.predict(X_test)
    y_prob = pipeline.predict_proba(X_test)[:, 1]

    prob_true, prob_pred = calibration_curve(y_test, y_prob, n_bins=5, strategy="uniform")
    calibration_bins = [
        CalibrationBin(
            mean_predicted_probability=round(float(mp), 4),
            fraction_of_positives=round(float(fp), 4),
        )
        for mp, fp in zip(prob_pred, prob_true, strict=True)
    ]

    clf: LogisticRegression = pipeline.named_steps["clf"]
    coefs = clf.coef_[0]
    importances = sorted(
        (
            FeatureImportanceItem(feature=name, standardized_coefficient=round(float(val), 4))
            for name, val in zip(FEATURE_NAMES, coefs, strict=True)
        ),
        key=lambda item: -abs(item.standardized_coefficient),
    )

    return ExperimentalMLEvaluation(
        status="EXPERIMENTAL_SYNTHETIC_EVALUATION_ONLY",
        model_name="StandardScaler + LogisticRegression",
        random_seed=seed,
        total_samples=n_samples,
        train_samples=len(X_train),
        test_samples=len(X_test),
        positive_rate_test=round(float(np.mean(y_test)), 4),
        accuracy=round(float(accuracy_score(y_test, y_pred)), 4),
        precision=round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
        recall=round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
        f1=round(float(f1_score(y_test, y_pred, zero_division=0)), 4),
        roc_auc=round(float(roc_auc_score(y_test, y_prob)), 4),
        brier_score=round(float(brier_score_loss(y_test, y_prob)), 4),
        calibration_bins=calibration_bins,
        feature_importances=importances,
        label_assumptions=[
            "Labels are synthetically generated from a latent linear-plus-Gaussian-noise threshold rule.",
            "Positive class models simulated structural corroboration in synthetic graphs, NOT criminal guilt or real-world prediction.",
            "This model is strictly isolated from production investigation scoring and restraint decisions.",
        ],
        disclaimer=(
            "SYNTHETIC EXPERIMENTAL EVALUATION ONLY: Metrics reflect held-out performance on synthetic "
            "generated features and must NOT be interpreted as real-world law-enforcement accuracy."
        ),
    )
