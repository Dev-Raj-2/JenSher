# Vendored copy of jensher/build_memory.py for the Claude Code skill (stdlib only). Keep in sync.
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class MemoryEntry:
    key: str
    type: str
    content: dict
    created_at: str = ""
    updated_at: str = ""
    tags: list[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = self.created_at


MEMORY_DIR = Path.home() / ".config" / "jenkins-cli" / "memory"


class BuildMemory:
    def __init__(self, memory_path: Path = None):
        self.path = memory_path or MEMORY_DIR
        self.failures: dict[str, MemoryEntry] = {}
        self.patterns: dict[str, MemoryEntry] = {}
        self.resolutions: dict[str, MemoryEntry] = {}
        self._idf_cache: dict[str, float] = {}
        self._doc_count = 0

    def load(self):
        self.failures = self._load_type("failures")
        self.patterns = self._load_type("patterns")
        self.resolutions = self._load_type("resolutions")
        self._build_idf_index()

    def _load_type(self, type_name: str) -> dict[str, MemoryEntry]:
        entries = {}
        folder = self.path / type_name
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            return entries
        for file in folder.glob("*.json"):
            try:
                data = json.loads(file.read_text())
                entry = MemoryEntry(
                    key=data.get("key", file.stem),
                    type=type_name,
                    content=data.get("content", data),
                    created_at=data.get("created_at", ""),
                    updated_at=data.get("updated_at", ""),
                    tags=data.get("tags", []),
                )
                entries[entry.key] = entry
            except (json.JSONDecodeError, KeyError):
                continue
        return entries

    def _build_idf_index(self):
        all_entries = list(self.failures.values()) + list(self.patterns.values()) + list(self.resolutions.values())
        self._doc_count = len(all_entries)
        if self._doc_count == 0:
            return
        doc_freq: Counter = Counter()
        for entry in all_entries:
            terms = set(self._tokenize(self._entry_text(entry)))
            for term in terms:
                doc_freq[term] += 1
        # Smoothed IDF: always positive, so terms still score in small memories.
        self._idf_cache = {
            term: math.log((1 + self._doc_count) / (1 + freq)) + 1
            for term, freq in doc_freq.items()
        }

    def _tokenize(self, text: str) -> list[str]:
        text = text.lower()
        text = re.sub(r'[^a-z0-9\-_.]', ' ', text)
        return [t for t in text.split() if len(t) > 1]

    def _entry_text(self, entry: MemoryEntry) -> str:
        return entry.key + " " + " ".join(entry.tags) + " " + json.dumps(entry.content, default=str)

    def search(self, query: str, type_filter: str = None) -> list[dict]:
        query_terms = self._tokenize(query)
        if not query_terms:
            return []
        results = []
        sources = []
        if type_filter in (None, "failures"):
            sources.append(self.failures)
        if type_filter in (None, "patterns"):
            sources.append(self.patterns)
        if type_filter in (None, "resolutions"):
            sources.append(self.resolutions)

        for source in sources:
            for key, entry in source.items():
                score = self._score_entry(query_terms, entry)
                if score > 0:
                    results.append({
                        "key": entry.key,
                        "type": entry.type,
                        "content": entry.content,
                        "tags": entry.tags,
                        "score": round(score, 3),
                        "created_at": entry.created_at,
                    })
        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:10]

    def _score_entry(self, query_terms: list[str], entry: MemoryEntry) -> float:
        entry_text = self._entry_text(entry)
        entry_tokens = self._tokenize(entry_text)
        if not entry_tokens:
            return 0
        entry_tf = Counter(entry_tokens)
        max_tf = max(entry_tf.values())
        score = 0.0

        for term in query_terms:
            tf = entry_tf.get(term, 0)
            if tf == 0:
                for entry_term in entry_tf:
                    if term in entry_term or entry_term in term:
                        tf = entry_tf[entry_term] * 0.5
                        break
            if tf > 0:
                normalized_tf = 0.5 + 0.5 * (tf / max_tf)
                idf = self._idf_cache.get(term, math.log(self._doc_count + 1))
                score += normalized_tf * idf

        key_lower = entry.key.lower()
        for term in query_terms:
            if term in key_lower:
                score *= 1.5
        tags_lower = " ".join(entry.tags).lower()
        for term in query_terms:
            if term in tags_lower:
                score *= 1.3

        if entry.updated_at or entry.created_at:
            try:
                ts = datetime.fromisoformat(entry.updated_at or entry.created_at)
                days_old = (datetime.now() - ts).days
                recency_factor = max(0.8, 1.0 - (days_old / 365) * 0.2)
                score *= recency_factor
            except (ValueError, TypeError):
                pass
        return score

    def save(self, key: str, type_name: str, content: dict, tags: list[str] = None) -> bool:
        now = datetime.now().isoformat()
        entry = MemoryEntry(key=key, type=type_name, content=content, created_at=now, updated_at=now, tags=tags or [])
        folder = self.path / type_name
        folder.mkdir(parents=True, exist_ok=True)
        safe_key = re.sub(r'[^a-zA-Z0-9_-]', '_', key)
        file_path = folder / f"{safe_key}.json"
        file_path.write_text(json.dumps({
            "key": entry.key, "type": entry.type, "content": entry.content,
            "created_at": entry.created_at, "updated_at": entry.updated_at, "tags": entry.tags,
        }, indent=2, default=str))
        store = getattr(self, type_name, None)
        if store is not None:
            store[key] = entry
        self._build_idf_index()
        return True

    def get_recent_failures(self, limit: int = 10) -> list[dict]:
        entries = sorted(self.failures.values(), key=lambda e: e.created_at or "", reverse=True)
        return [{"key": e.key, "content": e.content, "tags": e.tags, "date": e.created_at} for e in entries[:limit]]

    def get_all_patterns(self) -> list[dict]:
        return [{"key": e.key, "content": e.content, "tags": e.tags, "date": e.updated_at} for e in self.patterns.values()]

    def detect_pattern(self, new_failure_content: dict) -> dict | None:
        category = new_failure_content.get("category", "")
        summary = new_failure_content.get("summary", "")
        if not category and not summary:
            return None

        similar_failures = []
        for entry in self.failures.values():
            if entry.content.get("category") == category and category:
                similar_failures.append(entry)
            elif summary and entry.content.get("summary", "")[:50] == summary[:50]:
                similar_failures.append(entry)

        similar_count = len(similar_failures)

        if similar_count >= 3:
            pattern_key = f"pattern-{category or 'unknown'}"
            time_wasted = self._estimate_time_wasted(similar_failures)
            systemic_fix = self._suggest_systemic_fix(category, similar_failures)
            seen = sorted(
                e.content.get("timestamp") or e.created_at for e in similar_failures
            )
            first_seen, last_seen = seen[0], seen[-1]

            existing = self.patterns.get(pattern_key)
            if existing:
                existing.content["occurrences"] = similar_count
                existing.content["first_seen"] = first_seen
                existing.content["last_seen"] = last_seen
                existing.content["time_wasted_minutes"] = time_wasted
                existing.content["systemic_fix"] = systemic_fix
                existing.updated_at = datetime.now().isoformat()
                self.save(pattern_key, "patterns", existing.content, existing.tags)
                return existing.content
            else:
                pattern_content = {
                    "description": summary,
                    "category": category,
                    "occurrences": similar_count,
                    "first_seen": first_seen,
                    "last_seen": last_seen,
                    "time_wasted_minutes": time_wasted,
                    "systemic_fix": systemic_fix,
                }
                self.save(pattern_key, "patterns", pattern_content, [category])
                return pattern_content
        return None

    def _estimate_time_wasted(self, failures: list) -> int:
        avg_build_minutes = 30
        investigation_minutes = 15
        return len(failures) * (avg_build_minutes + investigation_minutes)

    def _suggest_systemic_fix(self, category: str, failures: list) -> str:
        fixes = {
            "NX_PROJECT_NOT_FOUND": "Add a CI pre-check that validates all NX project references exist before triggering builds. Rebase long-lived feature branches on the default branch regularly.",
            "NPM_DEPENDENCY_CONFLICT": "Pin dependency versions in package.json. Add a lockfile integrity check to the build pipeline. Consider using --legacy-peer-deps in CI.",
            "LIQUIBASE_CHECKSUM_MISMATCH": "Add a pre-merge hook that validates Liquibase changesets haven't been modified after deployment. Clear checksums in the affected non-production database if the changeset content is correct.",
            "ECR_IMAGE_NOT_FOUND": "Ensure Docker build steps run before deploy steps in the pipeline. Add an image-exists check before ECS task deployment.",
            "DOCKER_PULL_FAILED": "Add ECR image verification step before deploy. Ensure branches are pushed before the build is triggered.",
            "DATABASE_CONNECTION": "Add health-check wait step for RDS before running migrations. Verify security groups allow ECS-to-RDS traffic.",
            "GIT_BRANCH_NOT_FOUND": "Validate branch existence before triggering build. Add branch-exists API call to the build trigger step.",
            "BUILD_TIMEOUT": "Profile long-running stages. Add per-stage timeouts with clear error messages. Check for resource contention.",
            "OOM_KILLED": "Increase Fargate task memory limits. Profile memory usage and add leak detection to CI.",
            "LAMBDA_CONCURRENCY_EXHAUSTED": "Add an environment cleanup pipeline that tears down stale environments (older than N days). Reduce or remove ReservedConcurrentExecutions in your IaC for non-production Lambdas. Consider requesting a concurrency limit increase for the account.",
        }
        return fixes.get(category, f"This failure has occurred {len(failures)} times. Investigate the root cause pattern and add a preventive check to the pipeline.")

    def total_entries(self) -> int:
        return len(self.failures) + len(self.patterns) + len(self.resolutions)
