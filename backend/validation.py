"""Data validation for incoming campaign performance data.

Every source (CSV, Excel, simulated retailer API) goes through `validate_performance`
before anything is written to the database. Rows are never silently "fixed":
they are either accepted (after safe normalization such as trimming and
case-folding retailer names) or rejected with an explicit reason.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from backend.security import looks_like_prompt_injection

ALLOWED_RETAILERS = {"amazon": "Amazon", "walmart": "Walmart", "target": "Target"}

REQUIRED_COLUMNS = [
    "campaign_id",
    "retailer",
    "product",
    "date",
    "impressions",
    "clicks",
    "ad_spend",
    "conversions",
    "attributed_revenue",
]
OPTIONAL_COLUMNS = ["campaign_name", "product_id", "category", "campaign_type"]
INT_COLUMNS = ["impressions", "clicks", "conversions"]
FLOAT_COLUMNS = ["ad_spend", "attributed_revenue"]
TEXT_COLUMNS = ["campaign_id", "retailer", "product", "campaign_name", "product_id", "category", "campaign_type"]
MAX_TEXT_LEN = 300

# Common header variants seen in retailer exports -> canonical names
COLUMN_ALIASES = {
    "campaign": "campaign_id",
    "campaignid": "campaign_id",
    "spend": "ad_spend",
    "cost": "ad_spend",
    "adspend": "ad_spend",
    "revenue": "attributed_revenue",
    "sales": "attributed_revenue",
    "attributed_sales": "attributed_revenue",
    "orders": "conversions",
    "day": "date",
    "report_date": "date",
}


class SchemaError(ValueError):
    """Raised when the file cannot be validated at all (e.g. required columns missing)."""


@dataclass
class ValidationResult:
    clean: pd.DataFrame
    rejected: pd.DataFrame
    issues: dict[str, int] = field(default_factory=dict)
    rows_received: int = 0

    @property
    def rows_loaded(self) -> int:
        return len(self.clean)

    @property
    def rows_rejected(self) -> int:
        return len(self.rejected)

    def summary(self) -> dict:
        return {
            "rows_received": self.rows_received,
            "rows_valid": self.rows_loaded,
            "rows_rejected": self.rows_rejected,
            "issues": self.issues,
        }


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    renamed = {}
    for col in df.columns:
        key = str(col).strip().lower().replace(" ", "_").replace("-", "_")
        renamed[col] = COLUMN_ALIASES.get(key.replace("_", ""), COLUMN_ALIASES.get(key, key))
    return df.rename(columns=renamed)


def validate_performance(raw: pd.DataFrame) -> ValidationResult:
    df = normalize_columns(raw.copy())
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise SchemaError(f"Missing required columns: {', '.join(missing)}")

    keep = REQUIRED_COLUMNS + [c for c in OPTIONAL_COLUMNS if c in df.columns]
    df = df[keep].copy()
    df["_row"] = range(len(df))
    reasons: dict[int, str] = {}
    issues: dict[str, int] = {}

    def reject(mask: pd.Series, reason: str) -> None:
        new = [i for i in df.loc[mask, "_row"] if i not in reasons]
        for i in new:
            reasons[i] = reason
        if new:
            issues[reason] = issues.get(reason, 0) + len(new)

    # 1. Text normalization + missing values (blank strings count as missing in every column)
    df = df.replace(r"^\s*$", pd.NA, regex=True)
    for col in [c for c in TEXT_COLUMNS if c in df.columns]:
        df[col] = df[col].astype("string").str.strip()
        df.loc[df[col] == "", col] = pd.NA
    reject(df[REQUIRED_COLUMNS].isna().any(axis=1), "missing_required_value")

    # 2. Type coercion: anything unparseable is rejected, not guessed
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    reject(df["date"].isna(), "invalid_date")
    for col in INT_COLUMNS + FLOAT_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        reject(df[col].isna(), f"invalid_number_{col}")
    for col in INT_COLUMNS:
        reject(df[col].notna() & (df[col] % 1 != 0), f"non_integer_{col}")

    # 3. Business-rule consistency
    numeric = INT_COLUMNS + FLOAT_COLUMNS
    reject((df[numeric] < 0).any(axis=1), "negative_value")
    reject(df["clicks"] > df["impressions"], "clicks_exceed_impressions")
    reject(df["conversions"] > df["clicks"], "conversions_exceed_clicks")
    reject((df["ad_spend"] == 0) & (df["clicks"] > 0), "clicks_without_spend")
    reject((df["attributed_revenue"] > 0) & (df["conversions"] == 0), "revenue_without_conversions")

    # 4. Reference data
    df["retailer"] = df["retailer"].str.lower().map(ALLOWED_RETAILERS)
    reject(df["retailer"].isna(), "unknown_retailer")

    # 5. Security: oversized text and prompt-injection-like content in free-text fields
    for col in [c for c in TEXT_COLUMNS if c in df.columns]:
        text = df[col].fillna("")
        reject(text.str.len() > MAX_TEXT_LEN, "text_too_long")
        reject(text.map(looks_like_prompt_injection).astype(bool), "suspicious_text")

    # 6. Duplicates: exact duplicates are dropped (keep first); conflicting
    #    duplicates for the same campaign/day are all rejected (ambiguous).
    valid = df[~df["_row"].isin(reasons)]
    exact_dupes = valid.duplicated(subset=[c for c in keep], keep="first")
    reject(df["_row"].isin(valid.loc[exact_dupes, "_row"]), "exact_duplicate")
    valid = df[~df["_row"].isin(reasons)]
    key_dupes = valid.duplicated(subset=["campaign_id", "date"], keep=False)
    reject(df["_row"].isin(valid.loc[key_dupes, "_row"]), "conflicting_duplicate_campaign_date")

    # 7. Inconsistent records: a campaign must map to exactly one retailer and product
    valid = df[~df["_row"].isin(reasons)]
    attr_counts = valid.groupby("campaign_id")[["retailer", "product"]].nunique()
    bad_campaigns = attr_counts[(attr_counts > 1).any(axis=1)].index
    reject(df["campaign_id"].isin(bad_campaigns) & ~df["_row"].isin(reasons), "inconsistent_campaign_attributes")

    rejected_mask = df["_row"].isin(reasons)
    rejected = raw.iloc[df.loc[rejected_mask, "_row"].tolist()].copy()
    rejected["rejection_reason"] = [reasons[i] for i in df.loc[rejected_mask, "_row"]]
    clean = df[~rejected_mask].drop(columns="_row").reset_index(drop=True)
    for col in INT_COLUMNS:
        clean[col] = clean[col].astype(int)
    for col in FLOAT_COLUMNS:
        clean[col] = clean[col].astype(float).round(2)
    return ValidationResult(clean=clean, rejected=rejected.reset_index(drop=True), issues=issues, rows_received=len(raw))
