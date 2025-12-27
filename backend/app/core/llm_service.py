from __future__ import annotations

from typing import Dict, List, Any, Tuple, Optional, Callable
import asyncio
import json
import logging
from datetime import datetime
from difflib import SequenceMatcher

from pydantic import BaseModel, Field

from app.config import settings

logger = logging.getLogger(__name__)


class RecommendationItem(BaseModel):
    id: str
    summary: Optional[str] = ""
    why: Optional[str] = ""
    genres: List[str] = Field(default_factory=list)


class RecommendationSelection(BaseModel):
    items: List[RecommendationItem] = Field(min_length=3, max_length=3)


class ToolQuery(BaseModel):
    query: str
    query_type: Optional[str] = "all"


class ToolPlan(BaseModel):
    google_queries: List[ToolQuery] = Field(default_factory=list)
    anilist_queries: List[ToolQuery] = Field(default_factory=list)
    novgo_queries: List[ToolQuery] = Field(default_factory=list)


class SeedRecommendation(BaseModel):
    title: str
    author: str = ""
    summary: str = ""
    why: str = ""


class TasteProfile(BaseModel):
    summary: str = ""
    search_queries: List[str] = Field(default_factory=list)
    avoid_keywords: List[str] = Field(default_factory=list)
    preferred_medium: Optional[str] = "mixed"
    seed_recommendations: List[SeedRecommendation] = Field(default_factory=list)


class LLMService:
    """
    LangChain-backed recommendation service.
    Returns book cards with short summaries.
    """

    _gemini_retry_patched = False

    def __init__(self) -> None:
        self.provider = settings.LLM_PROVIDER.lower().strip()
        self.result_count = settings.RECOMMENDER_RESULT_COUNT
        if self.provider == "gemini":
            self._patch_gemini_retry()

    async def get_recommendations(self, db, user_id: str) -> List[Dict[str, Any]]:
        user_books = await db.user_books.find({
            "user_id": user_id,
            "status": {"$in": ["Reading", "Completed", "To Read"]}
        }).to_list(length=None)

        if not user_books:
            return []

        profile, owned_ids = await self._build_profile(db, user_books)
        library_details = await self._build_library_details(db, user_books)

        taste_profile = await self._summarize_user_taste(profile, library_details)
        seed_results = await self._resolve_seed_recommendations(library_details, taste_profile, owned_ids)
        candidates = await self._build_candidates_with_tools(db, profile, library_details, owned_ids, taste_profile)
        if not candidates:
            return []

        candidate_docs, candidate_map = self._build_candidate_docs(candidates)
        if not candidate_docs:
            return []

        query = self._profile_to_query(profile)
        top_candidates = []

        try:
            embeddings = self._get_embeddings()
            vector_store = await asyncio.to_thread(
                self._build_vector_store,
                candidate_docs,
                embeddings
            )
            scored = await asyncio.to_thread(
                vector_store.similarity_search_with_relevance_scores,
                query,
                k=settings.RECOMMENDER_RETRIEVAL_K
            )
            top_candidates = [doc.metadata for doc, _score in scored]
        except Exception as exc:
            logger.warning("Recommender retrieval failed, using heuristic fallback: %s", exc)

        if not top_candidates:
            top_candidates = list(candidate_map.values())

        ranked_candidates = self._rank_candidates(profile, top_candidates)
        ranked_candidates = self._filter_by_category_affinity(ranked_candidates, profile)
        ranked_candidates = self._prefer_candidates_with_covers(ranked_candidates)
        selection_pool = ranked_candidates[: settings.RECOMMENDER_LLM_CANDIDATE_LIMIT]

        selected_ids, summary_map = await self._select_ids(profile, selection_pool, library_details, taste_profile)
        selected_ids = [book_id for book_id in selected_ids if book_id in candidate_map]

        if len(selected_ids) < self.result_count:
            selected_ids = self._heuristic_ids(profile, selection_pool)
            summary_map = {}

        fallback_results = self._hydrate_recommendations(
            selected_ids,
            candidate_map,
            profile,
            selection_pool,
            summary_map
        )
        await self._ensure_recommendation_covers(db, fallback_results)
        if seed_results:
            await self._ensure_recommendation_covers(db, seed_results)
            return self._merge_recommendations(seed_results, fallback_results)
        return fallback_results

    async def _build_profile(
        self,
        db,
        user_books: List[Dict[str, Any]]
    ) -> Tuple[Dict[str, Any], List[str]]:
        weights = {
            "Completed": 1.0,
            "Reading": 0.8,
            "To Read": 0.5
        }
        author_scores: Dict[str, float] = {}
        category_scores: Dict[str, float] = {}
        medium_scores: Dict[str, float] = {"book": 0.0, "webnovel": 0.0}
        owned_ids: List[str] = []

        for book in user_books:
            owned_ids.append(book["book_ref_id"])
            metadata = await db.global_book_metadata.find_one({"_id": book["book_ref_id"]})
            if not metadata:
                continue

            weight = weights.get(book.get("status"), 0.4)
            author = metadata.get("author")
            if author:
                author_scores[author] = author_scores.get(author, 0.0) + weight

            for category in metadata.get("categories", []):
                category_scores[category] = category_scores.get(category, 0.0) + weight

            medium_key = "webnovel" if metadata.get("is_webnovel") else "book"
            medium_scores[medium_key] = medium_scores.get(medium_key, 0.0) + weight

        profile = {
            "top_authors": self._top_keys(author_scores, 5),
            "top_categories": self._top_keys(category_scores, 8),
            "top_mediums": self._top_keys(medium_scores, 2),
            "counts": {
                "completed": sum(1 for b in user_books if b.get("status") == "Completed"),
                "reading": sum(1 for b in user_books if b.get("status") == "Reading"),
                "want": sum(1 for b in user_books if b.get("status") == "To Read")
            }
        }

        return profile, owned_ids

    async def _build_library_details(
        self,
        db,
        user_books: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        details: List[Dict[str, Any]] = []

        for book in user_books:
            metadata = await db.global_book_metadata.find_one({"_id": book["book_ref_id"]})
            if not metadata:
                continue

            details.append({
                "title": metadata.get("title"),
                "author": metadata.get("author"),
                "categories": metadata.get("categories") or [],
                "description": metadata.get("description"),
                "status": book.get("status"),
                "is_webnovel": metadata.get("is_webnovel", False),
                "source": metadata.get("source")
            })

        return details

    def _format_library_context(self, library_details: List[Dict[str, Any]]) -> str:
        if not library_details:
            return "[]"

        payload = []
        for item in library_details:
            payload.append({
                "title": item.get("title") or "Unknown Title",
                "author": item.get("author") or "Unknown Author",
                "categories": item.get("categories") or [],
                "description": self._truncate_words(item.get("description") or "", 60),
                "status": item.get("status") or "Unknown",
                "medium": "webnovel" if item.get("is_webnovel") else "book",
                "source": item.get("source")
            })

        return json.dumps(payload, ensure_ascii=True)

    async def _build_candidates_with_tools(
        self,
        db,
        profile: Dict[str, Any],
        library_details: List[Dict[str, Any]],
        owned_ids: List[str],
        taste_profile: Optional[TasteProfile] = None
    ) -> List[Dict[str, Any]]:
        candidates = await self._load_candidates(db, owned_ids)

        if settings.RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT and taste_profile and taste_profile.seed_recommendations:
            seed_candidates = await self._fetch_candidates_from_seeds(library_details, taste_profile)
            if seed_candidates:
                await self._cache_external_candidates(db, seed_candidates)
                candidates = self._merge_candidates(candidates, seed_candidates, owned_ids)

        should_fetch = (
            settings.RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT
            and (
                len(candidates) < settings.RECOMMENDER_MIN_CANDIDATE_POOL
                or (taste_profile and taste_profile.search_queries)
            )
        )
        if should_fetch:
            plan = await self._build_tool_plan(profile, library_details, taste_profile)
            external_candidates = await self._fetch_external_candidates_from_plan(plan, library_details, taste_profile)
            if not external_candidates:
                external_candidates = await self._fetch_external_candidates(profile)

            if external_candidates:
                await self._cache_external_candidates(db, external_candidates)
                candidates = self._merge_candidates(candidates, external_candidates, owned_ids)

        library_pairs = {
            (item.get("title", "").lower(), item.get("author", "").lower())
            for item in library_details
            if item.get("title") and item.get("author")
        }

        filtered = self._filter_library_candidates(candidates, library_pairs)
        filtered = self._filter_by_avoid_keywords(filtered, taste_profile)
        filtered = self._filter_by_medium_preference(filtered, library_details, taste_profile)
        filtered = self._filter_manga_candidates(filtered, library_details)
        return self._filter_by_source_preference(filtered, library_details, taste_profile)

    async def _fetch_candidates_from_seeds(
        self,
        library_details: List[Dict[str, Any]],
        taste_profile: TasteProfile
    ) -> List[Dict[str, Any]]:
        tasks = []
        include_anilist = self._should_include_anilist(library_details, taste_profile)
        preferred_medium = self._resolve_preferred_medium(library_details, taste_profile)

        for seed in taste_profile.seed_recommendations:
            title = seed.title
            author = seed.author
            if not title:
                continue
            query = f"{title} {author}".strip() if author else title
            if preferred_medium in {"book", "mixed"}:
                tasks.append(
                    self._safe_external_call(
                        self._fetch_google_candidates(query, "all", 4),
                        "google:seed"
                    )
                )
            if include_anilist:
                tasks.append(
                    self._safe_external_call(
                        self._fetch_anilist_candidates(title, 4),
                        "anilist:seed"
                    )
                )
            if settings.RECOMMENDER_ENABLE_NOVGO_FETCH and preferred_medium in {"webnovel", "mixed"}:
                tasks.append(
                    self._safe_external_call(
                        self._fetch_novgo_candidates(title, 4),
                        "novgo:seed"
                    )
                )

        if not tasks:
            return []

        results = await asyncio.gather(*tasks, return_exceptions=True)
        merged: Dict[str, Dict[str, Any]] = {}
        for result in results:
            if isinstance(result, list):
                for item in result:
                    item_id = item.get("_id")
                    if item_id and item_id not in merged:
                        merged[item_id] = item

        return list(merged.values())[: settings.RECOMMENDER_EXTERNAL_FETCH_LIMIT]

    def _filter_by_medium_preference(
        self,
        candidates: List[Dict[str, Any]],
        library_details: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile] = None
    ) -> List[Dict[str, Any]]:
        preferred_medium = self._resolve_preferred_medium(library_details, taste_profile)
        if preferred_medium == "book":
            return [item for item in candidates if not item.get("is_webnovel")]
        if preferred_medium == "webnovel":
            return [item for item in candidates if item.get("is_webnovel")]
        return candidates

    def _resolve_preferred_medium(
        self,
        library_details: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile]
    ) -> str:
        if taste_profile and taste_profile.preferred_medium in {"book", "webnovel"}:
            return taste_profile.preferred_medium

        if not library_details:
            return "mixed"

        book_count = sum(1 for item in library_details if not item.get("is_webnovel"))
        webnovel_count = sum(1 for item in library_details if item.get("is_webnovel"))

        if book_count > 0 and webnovel_count == 0:
            return "book"
        if webnovel_count > 0 and book_count == 0:
            return "webnovel"

        return "mixed"

    def _filter_manga_candidates(
        self,
        candidates: List[Dict[str, Any]],
        library_details: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        if not candidates:
            return candidates

        if self._has_manga_preference(library_details):
            return candidates

        return [item for item in candidates if not self._is_manga_candidate(item)]

    def _has_manga_preference(self, library_details: List[Dict[str, Any]]) -> bool:
        keywords = {"manga", "comic", "comics", "graphic novel", "graphic novels", "manhwa", "manhua"}
        for item in library_details:
            title = (item.get("title") or "").lower()
            if any(keyword in title for keyword in keywords):
                return True
            for category in item.get("categories") or []:
                if any(keyword in category.lower() for keyword in keywords):
                    return True
        return False

    def _is_manga_candidate(self, candidate: Dict[str, Any]) -> bool:
        keywords = {"manga", "comic", "comics", "graphic novel", "graphic novels", "manhwa", "manhua"}
        title = (candidate.get("title") or "").lower()
        if any(keyword in title for keyword in keywords):
            return True
        for category in candidate.get("categories") or []:
            if any(keyword in category.lower() for keyword in keywords):
                return True
        return False

    def _should_include_anilist(
        self,
        library_details: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile]
    ) -> bool:
        if taste_profile and taste_profile.preferred_medium == "book":
            return False

        for item in library_details:
            source = (item.get("source") or "").lower()
            if source == "anilist":
                return True
            for category in item.get("categories") or []:
                category_lower = category.lower()
                if "light novel" in category_lower or "manga" in category_lower:
                    return True
        return False

    def _filter_by_source_preference(
        self,
        candidates: List[Dict[str, Any]],
        library_details: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile] = None
    ) -> List[Dict[str, Any]]:
        if self._should_include_anilist(library_details, taste_profile):
            return candidates

        filtered = [item for item in candidates if item.get("source") != "anilist"]
        if filtered:
            return filtered
        return candidates

    def _prefer_candidates_with_covers(
        self,
        candidates: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        if not candidates:
            return candidates

        with_covers: List[Dict[str, Any]] = []
        without_covers: List[Dict[str, Any]] = []
        for item in candidates:
            if item.get("cover_image_url"):
                with_covers.append(item)
            else:
                without_covers.append(item)

        if not with_covers:
            return candidates
        return with_covers + without_covers

    async def _build_tool_plan(
        self,
        profile: Dict[str, Any],
        library_details: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile] = None
    ) -> ToolPlan:
        if taste_profile and taste_profile.search_queries:
            return self._build_tool_plan_from_taste(taste_profile)
        try:
            from langchain_core.prompts import ChatPromptTemplate
            from langchain_core.output_parsers import PydanticOutputParser

            parser = PydanticOutputParser(pydantic_object=ToolPlan)
            library_context = self._format_library_context(library_details)

            prompt = ChatPromptTemplate.from_messages([
                (
                    "system",
                    "You are a search planner for book recommendations. "
                    "Propose diverse search queries based on the user's profile and library metadata. "
                    "Use up to 2 queries per source. Avoid titles already in the library list. "
                    "Avoid manga/comic queries unless the library includes manga/comic titles. "
                    "For Google queries, choose query_type from: all, author, title. "
                    "Return only JSON that matches the format instructions."
                ),
                (
                    "human",
                    "User profile:\n{profile}\n\n"
                    "Library (JSON):\n{library}\n\n"
                    "{format_instructions}"
                ),
            ])

            def build_chain(llm):
                return prompt | llm | parser

            result = await self._ainvoke_with_fallback(build_chain, {
                "profile": profile,
                "library": library_context,
                "format_instructions": parser.get_format_instructions()
            }, "taste_summary")

            sanitized = self._sanitize_tool_plan(result)
            if sanitized.google_queries or sanitized.anilist_queries or sanitized.novgo_queries:
                return sanitized
            return self._fallback_tool_plan(profile)
        except Exception as exc:
            logger.warning("Tool plan generation failed, using profile queries: %s", exc)
            return self._fallback_tool_plan(profile)

    def _build_tool_plan_from_taste(self, taste_profile: TasteProfile) -> ToolPlan:
        queries = [q for q in taste_profile.search_queries if q.strip()]
        if not queries:
            return ToolPlan()

        google_queries = [
            ToolQuery(query=q.strip(), query_type="all")
            for q in queries[: settings.RECOMMENDER_TOOL_QUERY_LIMIT]
        ]
        anilist_queries = [
            ToolQuery(query=q.strip(), query_type="all")
            for q in queries[: settings.RECOMMENDER_TOOL_QUERY_LIMIT]
        ]
        novgo_queries = [
            ToolQuery(query=q.strip(), query_type="all")
            for q in queries[: settings.RECOMMENDER_TOOL_QUERY_LIMIT]
        ]

        return ToolPlan(
            google_queries=google_queries,
            anilist_queries=anilist_queries,
            novgo_queries=novgo_queries
        )

    def _filter_by_avoid_keywords(
        self,
        candidates: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile]
    ) -> List[Dict[str, Any]]:
        if not taste_profile or not taste_profile.avoid_keywords:
            return candidates

        keywords = {kw.strip().lower() for kw in taste_profile.avoid_keywords if kw.strip()}
        if not keywords:
            return candidates

        def matches(candidate: Dict[str, Any]) -> bool:
            title = (candidate.get("title") or "").lower()
            if any(keyword in title for keyword in keywords):
                return True
            for category in candidate.get("categories") or []:
                category_lower = category.lower()
                if any(keyword in category_lower for keyword in keywords):
                    return True
            return False

        return [candidate for candidate in candidates if not matches(candidate)]

    def _fallback_tool_plan(self, profile: Dict[str, Any]) -> ToolPlan:
        fallback_queries = self._build_external_queries(profile)
        google = [ToolQuery(query=q, query_type=q_type) for q_type, q in fallback_queries[: settings.RECOMMENDER_TOOL_QUERY_LIMIT]]
        return ToolPlan(google_queries=google, anilist_queries=[], novgo_queries=[])

    def _sanitize_tool_plan(self, plan: ToolPlan) -> ToolPlan:
        def clean_queries(items: List[ToolQuery], allow_type: bool) -> List[ToolQuery]:
            cleaned: List[ToolQuery] = []
            seen = set()
            allowed_types = {"all", "author", "title"}
            for item in items:
                query = (item.query or "").strip()
                if not query:
                    continue
                query_key = query.lower()
                if query_key in seen:
                    continue
                seen.add(query_key)
                query_type = item.query_type if allow_type else "all"
                if allow_type and query_type not in allowed_types:
                    query_type = "all"
                cleaned.append(ToolQuery(query=query, query_type=query_type))
                if len(cleaned) >= settings.RECOMMENDER_TOOL_QUERY_LIMIT:
                    break
            return cleaned

        google = clean_queries(plan.google_queries, True)
        anilist = clean_queries(plan.anilist_queries, False)
        novgo = clean_queries(plan.novgo_queries, False)

        return ToolPlan(
            google_queries=google,
            anilist_queries=anilist,
            novgo_queries=novgo
        )

    async def _fetch_external_candidates_from_plan(
        self,
        plan: ToolPlan,
        library_details: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile] = None
    ) -> List[Dict[str, Any]]:
        tasks = []
        per_query_limit = max(6, int(settings.RECOMMENDER_EXTERNAL_FETCH_LIMIT / 3))
        preferred_medium = self._resolve_preferred_medium(library_details, taste_profile)
        include_anilist = self._should_include_anilist(library_details, taste_profile)

        if preferred_medium in {"book", "mixed"}:
            for item in plan.google_queries:
                tasks.append(
                    self._safe_external_call(
                        self._fetch_google_candidates(item.query, item.query_type or "all", per_query_limit),
                        f"google:{item.query_type}"
                    )
                )

        if include_anilist:
            for item in plan.anilist_queries:
                tasks.append(
                    self._safe_external_call(
                        self._fetch_anilist_candidates(item.query, per_query_limit),
                        "anilist"
                    )
                )

        if settings.RECOMMENDER_ENABLE_NOVGO_FETCH and preferred_medium in {"webnovel", "mixed"}:
            for item in plan.novgo_queries:
                tasks.append(
                    self._safe_external_call(
                        self._fetch_novgo_candidates(item.query, per_query_limit),
                        "novgo"
                    )
                )

        if not tasks:
            return []

        results = await asyncio.gather(*tasks, return_exceptions=True)

        merged: Dict[str, Dict[str, Any]] = {}
        for result in results:
            if isinstance(result, list):
                for item in result:
                    item_id = item.get("_id")
                    if item_id and item_id not in merged:
                        merged[item_id] = item

        return list(merged.values())[: settings.RECOMMENDER_EXTERNAL_FETCH_LIMIT]

    def _filter_library_candidates(
        self,
        candidates: List[Dict[str, Any]],
        library_pairs: set
    ) -> List[Dict[str, Any]]:
        if not library_pairs:
            return candidates

        filtered = []
        for item in candidates:
            title = item.get("title")
            author = item.get("author")
            if title and author and (title.lower(), author.lower()) in library_pairs:
                continue
            filtered.append(item)
        return filtered

    def _rank_candidates(
        self,
        profile: Dict[str, Any],
        candidates: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        top_authors = set(profile.get("top_authors", []))
        top_categories = set(profile.get("top_categories", []))
        top_mediums = set(profile.get("top_mediums", []))

        def score(candidate: Dict[str, Any]) -> float:
            score_value = 0.0
            if candidate.get("author") in top_authors:
                score_value += 2.0
            if ("webnovel" if candidate.get("is_webnovel") else "book") in top_mediums:
                score_value += 0.6
            for category in candidate.get("categories") or []:
                if category in top_categories:
                    score_value += 1.0
            if candidate.get("description"):
                score_value += 0.2
            if candidate.get("cover_image_url"):
                score_value += 0.1
            return score_value

        return sorted(candidates, key=score, reverse=True)

    def _filter_by_category_affinity(
        self,
        candidates: List[Dict[str, Any]],
        profile: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        top_categories = {
            category.lower()
            for category in profile.get("top_categories", [])
            if category
        }
        if not top_categories:
            return candidates

        def has_overlap(candidate: Dict[str, Any]) -> bool:
            categories = [c.lower() for c in candidate.get("categories") or [] if c]
            return any(category in top_categories for category in categories)

        overlapped = [candidate for candidate in candidates if has_overlap(candidate)]
        if len(overlapped) >= settings.RECOMMENDER_LLM_CANDIDATE_LIMIT:
            return overlapped

        return candidates

    async def _summarize_user_taste(
        self,
        profile: Dict[str, Any],
        library_details: List[Dict[str, Any]]
    ) -> TasteProfile:
        try:
            from langchain_core.prompts import ChatPromptTemplate
            from langchain_core.output_parsers import PydanticOutputParser

            parser = PydanticOutputParser(pydantic_object=TasteProfile)
            library_context = self._format_library_context(library_details)

            prompt = ChatPromptTemplate.from_messages([
                (
                    "system",
                    "You are a reading taste analyst. "
                    "Summarize the reader's tastes based on their library metadata. "
                    "Provide 1-3 sentences in summary, plus 3-6 concise search queries. "
                    "Also provide 2-5 seed recommendations with title, author, summary, and why. "
                    "Avoid listing library titles as queries or seeds. "
                    "If needed, include avoid_keywords (0-5) to filter unwanted topics. "
                    "Set preferred_medium to one of: book, webnovel, mixed. "
                    "Return only JSON that matches the format instructions."
                ),
                (
                    "human",
                    "User profile:\n{profile}\n\n"
                    "Library (JSON):\n{library}\n\n"
                    "{format_instructions}"
                ),
            ])

            def build_chain(llm):
                return prompt | llm | parser

            result = await self._ainvoke_with_fallback(build_chain, {
                "profile": profile,
                "library": library_context,
                "format_instructions": parser.get_format_instructions()
            }, "tool_plan")

            return self._sanitize_taste_profile(result, library_details)
        except Exception as exc:
            logger.warning("Taste summary generation failed: %s", exc)
            return TasteProfile()

    def _sanitize_taste_profile(
        self,
        taste_profile: TasteProfile,
        library_details: List[Dict[str, Any]]
    ) -> TasteProfile:
        library_titles = {
            (item.get("title") or "").lower()
            for item in library_details
            if item.get("title")
        }

        queries: List[str] = []
        seen = set()
        for query in taste_profile.search_queries:
            cleaned = query.strip()
            if not cleaned:
                continue
            cleaned_lower = cleaned.lower()
            if cleaned_lower in library_titles:
                continue
            if cleaned_lower in seen:
                continue
            seen.add(cleaned_lower)
            queries.append(cleaned)
            if len(queries) >= 6:
                break

        avoid = []
        seen_avoid = set()
        for keyword in taste_profile.avoid_keywords:
            cleaned = keyword.strip().lower()
            if not cleaned or cleaned in seen_avoid:
                continue
            seen_avoid.add(cleaned)
            avoid.append(cleaned)
            if len(avoid) >= 5:
                break

        preferred_medium = (taste_profile.preferred_medium or "mixed").lower()
        if preferred_medium not in {"book", "webnovel", "mixed"}:
            preferred_medium = "mixed"

        summary = (taste_profile.summary or "").strip()
        if summary:
            summary = " ".join(summary.split())[:420]

        seeds = []
        seen_seeds = set()
        for seed in taste_profile.seed_recommendations:
            title = (seed.title or "").strip()
            author = (seed.author or "").strip()
            if not title:
                continue
            title_lower = title.lower()
            if title_lower in library_titles:
                continue
            key = f"{title_lower}::{author.lower()}"
            if key in seen_seeds:
                continue
            seen_seeds.add(key)
            summary_text = self._truncate_words(seed.summary or "", 120)
            why_text = self._truncate_words(seed.why or "", 120)
            seeds.append(SeedRecommendation(
                title=title,
                author=author,
                summary=summary_text,
                why=why_text
            ))
            if len(seeds) >= 5:
                break

        return TasteProfile(
            summary=summary,
            search_queries=queries,
            avoid_keywords=avoid,
            preferred_medium=preferred_medium,
            seed_recommendations=seeds
        )

    async def _resolve_seed_recommendations(
        self,
        library_details: List[Dict[str, Any]],
        taste_profile: TasteProfile,
        owned_ids: List[str]
    ) -> List[Dict[str, Any]]:
        if not taste_profile.seed_recommendations:
            return []

        resolved: List[Dict[str, Any]] = []
        seen = set()
        for seed in taste_profile.seed_recommendations:
            candidate = await self._search_seed_candidate(seed, library_details, taste_profile)
            if not candidate:
                continue
            candidate_id = candidate.get("_id")
            if candidate_id and candidate_id in owned_ids:
                continue
            key = candidate_id or candidate.get("title")
            if not key or key in seen:
                continue
            seen.add(key)
            summary_text, why_text = self._normalize_summary_why(seed.summary, seed.why)
            description = summary_text
            if not description and candidate.get("description"):
                description = self._truncate_words(candidate.get("description") or "", 400)
            if not description and why_text:
                description = f"Why: {why_text}"
            resolved.append({
                "id": candidate_id or candidate.get("id") or key,
                "title": candidate.get("title") or seed.title,
                "author": candidate.get("author") or seed.author or "Unknown Author",
                "cover_image_url": candidate.get("cover_image_url"),
                "summary": summary_text,
                "why": why_text,
                "description": description,
                "is_webnovel": candidate.get("is_webnovel", False),
                "categories": candidate.get("categories") or []
            })
            if len(resolved) >= self.result_count:
                break

        return resolved

    async def _ensure_recommendation_covers(
        self,
        db,
        recommendations: List[Dict[str, Any]]
    ) -> None:
        if not recommendations:
            return

        tasks = []
        for item in recommendations:
            if item.get("cover_image_url"):
                continue
            tasks.append(self._fill_cover_for_recommendation(db, item))

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _fill_cover_for_recommendation(
        self,
        db,
        item: Dict[str, Any]
    ) -> None:
        title = (item.get("title") or "").strip()
        if not title:
            return

        author = (item.get("author") or "").strip()
        source = (item.get("source") or "").lower()
        candidate = None

        if source == "anilist":
            candidate = self._pick_best_cover_candidate(
                title,
                author,
                await self._fetch_anilist_candidates(title, 5)
            )

        if not candidate and item.get("is_webnovel") and settings.RECOMMENDER_ENABLE_NOVGO_FETCH:
            candidate = self._pick_best_cover_candidate(
                title,
                author,
                await self._fetch_novgo_candidates(title, 5)
            )

        if not candidate:
            candidate = self._pick_best_cover_candidate(
                title,
                author,
                await self._fetch_google_cover_candidates(title, author)
            )

        if candidate and candidate.get("cover_image_url"):
            item["cover_image_url"] = candidate["cover_image_url"]
            await self._cache_cover_for_item(db, item, candidate)

    async def _fetch_google_cover_candidates(
        self,
        title: str,
        author: str
    ) -> List[Dict[str, Any]]:
        from app.core.external_apis import GoogleBooksAPI

        query = f"{title} {author}".strip()
        results = await GoogleBooksAPI.search_book(query, "all")
        if not results or "items" not in results:
            return []

        candidates: List[Dict[str, Any]] = []
        for item in results["items"][:8]:
            volume = item.get("volumeInfo", {})
            cover = GoogleBooksAPI._select_cover_url(volume.get("imageLinks"))
            if not cover:
                continue
            identifiers = volume.get("industryIdentifiers", [])
            isbn = None
            for identifier in identifiers:
                if identifier.get("type") in ["ISBN_13", "ISBN_10"]:
                    isbn = identifier.get("identifier")
                    break
            candidates.append({
                "_id": isbn,
                "title": volume.get("title") or "",
                "author": ", ".join(volume.get("authors", [])) or "",
                "cover_image_url": cover
            })

        return candidates

    def _pick_best_cover_candidate(
        self,
        title: str,
        author: str,
        candidates: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        if not candidates:
            return None
        best = self._pick_best_seed_candidate(title, author, candidates)
        return best or candidates[0]

    async def _cache_cover_for_item(
        self,
        db,
        item: Dict[str, Any],
        candidate: Dict[str, Any]
    ) -> None:
        item_id = item.get("id") or item.get("_id")
        candidate_id = candidate.get("_id")
        cover_url = candidate.get("cover_image_url")
        if not item_id or not cover_url:
            return
        if candidate_id and candidate_id != item_id:
            return

        await db.global_book_metadata.update_one(
            {"_id": item_id},
            {
                "$set": {
                    "cover_image_url": cover_url,
                    "last_api_update": datetime.utcnow()
                }
            },
            upsert=False
        )

    async def _search_seed_candidate(
        self,
        seed: SeedRecommendation,
        library_details: List[Dict[str, Any]],
        taste_profile: TasteProfile
    ) -> Optional[Dict[str, Any]]:
        title = seed.title
        author = seed.author
        if not title:
            return None

        candidates = await self._fetch_seed_candidates(title, author, library_details, taste_profile)
        if not candidates:
            return None

        best = self._pick_best_seed_candidate(title, author, candidates)
        if best:
            return best
        return candidates[0]

    async def _fetch_seed_candidates(
        self,
        title: str,
        author: str,
        library_details: List[Dict[str, Any]],
        taste_profile: TasteProfile
    ) -> List[Dict[str, Any]]:
        tasks = []
        query = f"{title} {author}".strip() if author else title
        include_anilist = self._should_include_anilist(library_details, taste_profile)
        preferred_medium = self._resolve_preferred_medium(library_details, taste_profile)

        if preferred_medium in {"book", "mixed"}:
            tasks.append(
                self._safe_external_call(
                    self._fetch_google_candidates(query, "all", 6),
                    "google:seed"
                )
            )

        if include_anilist:
            tasks.append(
                self._safe_external_call(
                    self._fetch_anilist_candidates(title, 6),
                    "anilist:seed"
                )
            )

        if settings.RECOMMENDER_ENABLE_NOVGO_FETCH and preferred_medium in {"webnovel", "mixed"}:
            tasks.append(
                self._safe_external_call(
                    self._fetch_novgo_candidates(title, 6),
                    "novgo:seed"
                )
            )

        if not tasks:
            return []

        results = await asyncio.gather(*tasks, return_exceptions=True)
        merged: Dict[str, Dict[str, Any]] = {}
        for result in results:
            if isinstance(result, list):
                for item in result:
                    item_id = item.get("_id")
                    if item_id and item_id not in merged:
                        merged[item_id] = item
        return list(merged.values())

    def _pick_best_seed_candidate(
        self,
        title: str,
        author: str,
        candidates: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        def similarity(a: str, b: str) -> float:
            if not a or not b:
                return 0.0
            return SequenceMatcher(None, a.lower(), b.lower()).ratio()

        best = None
        best_score = 0.0
        for candidate in candidates:
            candidate_title = candidate.get("title") or ""
            candidate_author = candidate.get("author") or ""
            score = similarity(title, candidate_title) * 2.0
            score += similarity(author, candidate_author)
            if score > best_score:
                best = candidate
                best_score = score
        return best

    async def _load_candidates(self, db, owned_ids: List[str]) -> List[Dict[str, Any]]:
        cursor = db.global_book_metadata.find({
            "_id": {"$nin": owned_ids}
        }).limit(settings.RECOMMENDER_CANDIDATE_LIMIT)
        return await cursor.to_list(length=None)

    def _merge_candidates(
        self,
        existing: List[Dict[str, Any]],
        external: List[Dict[str, Any]],
        owned_ids: List[str]
    ) -> List[Dict[str, Any]]:
        merged = list(existing)
        seen = {item.get("_id") for item in existing if item.get("_id")}

        for item in external:
            item_id = item.get("_id")
            if not item_id or item_id in seen or item_id in owned_ids:
                continue
            merged.append(item)
            seen.add(item_id)
            if len(merged) >= settings.RECOMMENDER_CANDIDATE_LIMIT:
                break

        return merged

    async def _fetch_external_candidates(self, profile: Dict[str, Any]) -> List[Dict[str, Any]]:
        queries = self._build_external_queries(profile)
        if not queries:
            return []

        per_source_limit = max(6, int(settings.RECOMMENDER_EXTERNAL_FETCH_LIMIT / 3))

        google_tasks = [
            self._safe_external_call(
                self._fetch_google_candidates(query, query_type, per_source_limit),
                f"google:{query_type}"
            )
            for query_type, query in queries
        ]
        anilist_tasks = [
            self._safe_external_call(
                self._fetch_anilist_candidates(query, per_source_limit),
                "anilist"
            )
            for _query_type, query in queries
        ]

        novgo_tasks = []
        if settings.RECOMMENDER_ENABLE_NOVGO_FETCH:
            novgo_query = queries[0][1]
            novgo_tasks.append(
                self._safe_external_call(
                    self._fetch_novgo_candidates(novgo_query, per_source_limit),
                    "novgo"
                )
            )

        results = await asyncio.gather(
            *(google_tasks + anilist_tasks + novgo_tasks),
            return_exceptions=True
        )

        merged: Dict[str, Dict[str, Any]] = {}
        for result in results:
            if isinstance(result, list):
                for item in result:
                    item_id = item.get("_id")
                    if item_id and item_id not in merged:
                        merged[item_id] = item

        limited = list(merged.values())[: settings.RECOMMENDER_EXTERNAL_FETCH_LIMIT]
        return limited

    def _build_external_queries(self, profile: Dict[str, Any]) -> List[Tuple[str, str]]:
        queries: List[Tuple[str, str]] = []
        for author in profile.get("top_authors", [])[:2]:
            if author:
                queries.append(("author", author))
        for category in profile.get("top_categories", [])[:2]:
            if category:
                queries.append(("all", category))

        if not queries:
            queries.append(("all", "popular fiction"))

        return queries

    async def _safe_external_call(self, coroutine, label: str) -> List[Dict[str, Any]]:
        try:
            return await asyncio.wait_for(
                coroutine,
                timeout=settings.RECOMMENDER_EXTERNAL_TIMEOUT_SEC
            )
        except Exception as exc:
            logger.warning("External fetch failed (%s): %s", label, exc)
            return []

    async def _fetch_google_candidates(
        self,
        query: str,
        query_type: str,
        limit: int
    ) -> List[Dict[str, Any]]:
        from app.core.external_apis import GoogleBooksAPI

        results = await GoogleBooksAPI.search_book(query, query_type)
        if not results or "items" not in results:
            return []

        candidates = []
        for item in results["items"]:
            parsed = GoogleBooksAPI.parse_book_data(item)
            if not parsed:
                continue
            parsed["source"] = "google"
            normalized = self._normalize_external_candidate(parsed)
            if normalized:
                candidates.append(normalized)
            if len(candidates) >= limit:
                break

        return candidates

    async def _fetch_anilist_candidates(self, query: str, limit: int) -> List[Dict[str, Any]]:
        from app.core.external_apis import anilist_api

        results = await anilist_api.search_light_novels(query, limit=limit)
        if not results:
            return []

        candidates = []
        for novel in results:
            parsed = anilist_api.parse_novel_data(novel)
            if not parsed:
                continue
            normalized = self._normalize_external_candidate(parsed)
            if normalized:
                candidates.append(normalized)
            if len(candidates) >= limit:
                break

        return candidates

    async def _fetch_novgo_candidates(self, query: str, limit: int) -> List[Dict[str, Any]]:
        from app.core.external_apis import novgo_scraper

        results = await novgo_scraper.search_novels(query, limit=limit)
        if not results:
            return []

        candidates = []
        for novel in results:
            normalized = self._normalize_external_candidate(novel)
            if normalized:
                candidates.append(normalized)
            if len(candidates) >= limit:
                break

        return candidates

    def _normalize_external_candidate(self, item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        item_id = item.get("isbn") or item.get("_id") or item.get("id")
        if not item_id:
            return None

        return {
            "_id": item_id,
            "title": item.get("title"),
            "author": item.get("author"),
            "total_pages": item.get("total_pages", 0),
            "cover_image_url": item.get("cover_image_url"),
            "description": item.get("description"),
            "published_date": item.get("published_date"),
            "publisher": item.get("publisher"),
            "categories": item.get("categories") or [],
            "is_webnovel": item.get("is_webnovel", False),
            "rating": item.get("rating"),
            "status": item.get("status"),
            "source": item.get("source")
        }

    async def _cache_external_candidates(self, db, candidates: List[Dict[str, Any]]) -> None:
        now = datetime.utcnow()
        tasks = []

        for item in candidates:
            item_id = item.get("_id")
            if not item_id:
                continue

            doc = {
                "_id": item_id,
                "title": item.get("title"),
                "author": item.get("author"),
                "total_pages": item.get("total_pages", 0),
                "cover_image_url": item.get("cover_image_url"),
                "description": item.get("description"),
                "published_date": item.get("published_date"),
                "publisher": item.get("publisher"),
                "categories": item.get("categories") or [],
                "last_api_update": now,
                "is_webnovel": item.get("is_webnovel", False),
                "rating": item.get("rating"),
                "status": item.get("status"),
                "source": item.get("source"),
                "ttl_days": settings.CACHE_TTL_DAYS
            }
            tasks.append(
                db.global_book_metadata.update_one(
                    {"_id": item_id},
                    {"$set": doc},
                    upsert=True
                )
            )

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _normalize_summary_why(
        self,
        summary: Optional[str],
        why: Optional[str]
    ) -> Tuple[str, str]:
        summary_text = self._truncate_words((summary or "").strip(), 400)
        why_text = self._truncate_words((why or "").strip(), 120)
        return summary_text, why_text

    def _format_description(self, summary: str, why: str) -> str:
        if summary and why:
            return f"{summary}\n\nWhy: {why}"
        if summary:
            return summary
        if why:
            return f"Why: {why}"
        return ""

    def _compose_description(
        self,
        summary: Optional[str],
        why: Optional[str]
    ) -> str:
        summary_text, why_text = self._normalize_summary_why(summary, why)
        return self._format_description(summary_text, why_text)

    def _build_candidate_docs(self, candidates: List[Dict[str, Any]]):
        from langchain_core.documents import Document

        docs: List[Document] = []
        candidate_map: Dict[str, Dict[str, Any]] = {}

        for item in candidates:
            book_id = item.get("_id")
            if not book_id:
                continue

            categories = item.get("categories") or []
            description = item.get("description") or ""
            text = (
                f"Title: {item.get('title', '')}\n"
                f"Author: {item.get('author', '')}\n"
                f"Categories: {', '.join(categories)}\n"
                f"Medium: {'webnovel' if item.get('is_webnovel') else 'book'}\n"
                f"Description: {description[:800]}"
            )

            metadata = {
                "id": book_id,
                "title": item.get("title"),
                "author": item.get("author"),
                "categories": categories,
                "cover_image_url": item.get("cover_image_url"),
                "description": description,
                "is_webnovel": item.get("is_webnovel", False),
                "source": item.get("source")
            }

            candidate_map[book_id] = metadata
            docs.append(Document(page_content=text, metadata=metadata))

        return docs, candidate_map

    def _profile_to_query(self, profile: Dict[str, Any]) -> str:
        return (
            "Recommend books based on: "
            f"authors {', '.join(profile['top_authors'])}; "
            f"genres {', '.join(profile['top_categories'])}; "
            f"mediums {', '.join(profile['top_mediums'])}."
        )

    def _build_vector_store(self, docs, embeddings):
        from langchain_community.vectorstores import FAISS

        return FAISS.from_documents(docs, embeddings)

    def _get_embeddings(self):
        if self.provider == "openai":
            if not settings.OPENAI_API_KEY:
                raise RuntimeError("OPENAI_API_KEY is not set")
            from langchain_openai import OpenAIEmbeddings
            return OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY)

        from langchain_community.embeddings import OllamaEmbeddings
        return OllamaEmbeddings(
            model=settings.OLLAMA_EMBED_MODEL,
            base_url=settings.OLLAMA_BASE_URL
        )

    def _normalize_gemini_model_name(self, model_name: str) -> str:
        cleaned = (model_name or "").strip()
        if not cleaned:
            return cleaned
        if cleaned.startswith("models/"):
            return cleaned
        return f"models/{cleaned}"

    def _gemini_model_candidates(self) -> List[str]:
        primary = self._normalize_gemini_model_name(settings.GEMINI_MODEL)
        fallback_raw = settings.GEMINI_FALLBACK_MODELS or ""
        fallback_models = [
            self._normalize_gemini_model_name(item)
            for item in fallback_raw.split(",")
            if item.strip()
        ]
        ordered = [primary] + [m for m in fallback_models if m and m != primary]
        return ordered

    async def _ainvoke_with_fallback(
        self,
        build_chain,
        payload: Dict[str, Any],
        label: str
    ):
        if self.provider != "gemini":
            chain = build_chain(self._get_llm())
            return await chain.ainvoke(payload)

        timeout = settings.GEMINI_REQUEST_TIMEOUT_SEC
        last_exc = None
        for model_name in self._gemini_model_candidates():
            try:
                chain = build_chain(self._get_llm(model_name))
                if timeout and timeout > 0:
                    return await asyncio.wait_for(chain.ainvoke(payload), timeout=timeout)
                return await chain.ainvoke(payload)
            except asyncio.TimeoutError as exc:
                last_exc = exc
                logger.warning(
                    "Gemini model timed out (%s) for %s after %.1fs",
                    model_name,
                    label,
                    timeout
                )
            except Exception as exc:
                last_exc = exc
                logger.warning("Gemini model failed (%s) for %s: %s", model_name, label, exc)
                continue

        if last_exc:
            raise last_exc
        raise RuntimeError("No Gemini models available for fallback")

    def _patch_gemini_retry(self) -> None:
        if LLMService._gemini_retry_patched:
            return
        try:
            import langchain_google_genai.chat_models as chat_models
            from tenacity import (
                retry,
                stop_after_attempt,
                wait_exponential,
                retry_if_exception_type,
                before_sleep_log
            )
            import google.api_core.exceptions
        except Exception as exc:
            logger.warning("Gemini retry patch skipped: %s", exc)
            return

        max_attempts = max(1, int(settings.GEMINI_MAX_RETRIES) + 1)

        def _create_retry_decorator() -> Callable[[Any], Any]:
            return retry(
                reraise=True,
                stop=stop_after_attempt(max_attempts),
                wait=wait_exponential(multiplier=2, min=1, max=8),
                retry=(
                    retry_if_exception_type(google.api_core.exceptions.ResourceExhausted)
                    | retry_if_exception_type(google.api_core.exceptions.ServiceUnavailable)
                    | retry_if_exception_type(google.api_core.exceptions.GoogleAPIError)
                ),
                before_sleep=before_sleep_log(chat_models.logger, logging.WARNING),
            )

        chat_models._create_retry_decorator = _create_retry_decorator
        LLMService._gemini_retry_patched = True

    def _get_llm(self, model_override: Optional[str] = None):
        if self.provider == "openai":
            if not settings.OPENAI_API_KEY:
                raise RuntimeError("OPENAI_API_KEY is not set")
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                api_key=settings.OPENAI_API_KEY,
                model=settings.OPENAI_MODEL,
                temperature=0.2
            )
        if self.provider == "gemini":
            if not settings.GEMINI_API_KEY:
                raise RuntimeError("GEMINI_API_KEY is not set")
            from langchain_google_genai import ChatGoogleGenerativeAI
            model_name = self._normalize_gemini_model_name(model_override or settings.GEMINI_MODEL)
            kwargs = {
                "google_api_key": settings.GEMINI_API_KEY,
                "model": model_name,
                "temperature": 0.2,
                "timeout": settings.GEMINI_REQUEST_TIMEOUT_SEC
            }
            try:
                return ChatGoogleGenerativeAI(
                    **kwargs,
                    max_retries=settings.GEMINI_MAX_RETRIES
                )
            except TypeError:
                return ChatGoogleGenerativeAI(**kwargs)

        from langchain_community.chat_models import ChatOllama
        return ChatOllama(
            model=settings.OLLAMA_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.2
        )

    async def _select_ids(
        self,
        profile: Dict[str, Any],
        candidates: List[Dict[str, Any]],
        library_details: List[Dict[str, Any]],
        taste_profile: Optional[TasteProfile] = None
    ) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
        if len(candidates) <= self.result_count:
            return [c["id"] for c in candidates if c.get("id")][:self.result_count], {}

        try:
            from langchain_core.prompts import ChatPromptTemplate
            from langchain_core.output_parsers import PydanticOutputParser

            parser = PydanticOutputParser(pydantic_object=RecommendationSelection)
            library_context = self._format_library_context(library_details)
            taste_summary = taste_profile.summary if taste_profile else ""

            def format_candidate(candidate: Dict[str, Any]) -> str:
                categories = candidate.get("categories") or []
                description = (candidate.get("description") or "").replace("\n", " ").strip()
                if len(description) > 240:
                    description = f"{description[:237]}..."
                return (
                    f"- id: {candidate.get('id')} | {candidate.get('title')} | "
                    f"{candidate.get('author')} | {', '.join(categories)} | "
                    f"{'webnovel' if candidate.get('is_webnovel') else 'book'} | "
                    f"desc: {description}"
                )

            candidates_text = "\n".join(format_candidate(c) for c in candidates[:12])

            prompt = ChatPromptTemplate.from_messages([
                (
                    "system",
                    "You are BookVe's recommendation selector. "
                    "Pick exactly 3 unique ids from the candidate list. "
                    "Use the library metadata to match genre, author style, tone, and pacing. "
                    "Completed books are the strongest signal, Reading is medium, To Read is lighter. "
                    "Do not pick any title already in the user's library. "
                    "Avoid manga/comic picks unless the library includes manga/comic titles. "
                    "For each pick, provide a concise summary and a short why. "
                    "Summary must be under 400 words. Why must be 1-2 sentences (<=120 words). "
                    "Provide up to 5 genres in the genres list, preferring candidate categories. "
                    "Use candidate descriptions when available; if none, keep it high-level and avoid specific plot claims. "
                    "Do not include the literal text 'Why:' in the summary or why fields. "
                    "Do not use markdown or bullet lists. "
                    "Return only valid JSON that matches the format instructions."
                ),
                (
                    "human",
                    "User profile:\n{profile}\n\n"
                    "Library metadata (JSON):\n{library}\n\n"
                    "Reader taste summary:\n{taste_summary}\n\n"
                    "Candidates:\n{candidates}\n\n"
                    "{format_instructions}"
                ),
            ])

            def build_chain(llm):
                return prompt | llm | parser

            result = await self._ainvoke_with_fallback(build_chain, {
                "profile": profile,
                "library": library_context,
                "taste_summary": taste_summary or "No taste summary.",
                "candidates": candidates_text,
                "format_instructions": parser.get_format_instructions()
            }, "selection")

            ids: List[str] = []
            summary_map: Dict[str, Dict[str, Any]] = {}
            for item in result.items:
                if item.id and item.id not in summary_map:
                    summary_text, why_text = self._normalize_summary_why(item.summary, item.why)
                    genres = [g.strip() for g in (item.genres or []) if g and g.strip()]
                    if len(genres) > 5:
                        genres = genres[:5]
                    ids.append(item.id)
                    summary_map[item.id] = {
                        "summary": summary_text,
                        "why": why_text,
                        "genres": genres
                    }
            if len(ids) >= self.result_count:
                ids = ids[:self.result_count]
                summary_map = {book_id: summary_map[book_id] for book_id in ids if book_id in summary_map}
                return ids, summary_map
        except Exception as exc:
            logger.warning("LLM selection failed, falling back to heuristic: %s", exc)

        return self._heuristic_ids(profile, candidates), {}

    def _heuristic_ids(self, profile: Dict[str, Any], candidates: List[Dict[str, Any]]) -> List[str]:
        top_authors = set(profile.get("top_authors", []))
        top_categories = set(profile.get("top_categories", []))
        top_mediums = set(profile.get("top_mediums", []))

        def score(candidate: Dict[str, Any]) -> float:
            score_value = 0.0
            if candidate.get("author") in top_authors:
                score_value += 2.0
            if ("webnovel" if candidate.get("is_webnovel") else "book") in top_mediums:
                score_value += 0.6
            for category in candidate.get("categories") or []:
                if category in top_categories:
                    score_value += 1.0
            return score_value

        ranked = sorted(candidates, key=score, reverse=True)
        return [c["id"] for c in ranked if c.get("id")][:self.result_count]

    def _hydrate_recommendations(
        self,
        ids: List[str],
        candidate_map: Dict[str, Dict[str, Any]],
        profile: Dict[str, Any],
        candidates: List[Dict[str, Any]],
        summary_map: Optional[Dict[str, Dict[str, Any]]] = None
    ) -> List[Dict[str, Any]]:
        recommendations = []
        seen = set()

        def apply_summary_payload(item: Dict[str, Any], payload: Dict[str, Any]) -> bool:
            summary_text, why_text = self._normalize_summary_why(
                payload.get("summary"),
                payload.get("why")
            )
            genres = [g.strip() for g in (payload.get("genres") or []) if g and g.strip()]
            if genres:
                item["categories"] = genres[:5]
            if summary_text:
                item["summary"] = summary_text
                item["description"] = summary_text
                description_set = True
            else:
                description_set = False
            if why_text:
                item["why"] = why_text
                if not description_set and not item.get("description"):
                    item["description"] = f"Why: {why_text}"
                    description_set = True
            return description_set

        for book_id in ids:
            if book_id in candidate_map and book_id not in seen:
                item = dict(candidate_map[book_id])
                description_set = False
                if summary_map and summary_map.get(book_id):
                    description_set = apply_summary_payload(item, summary_map[book_id])
                if not description_set and item.get("description"):
                    item["description"] = self._truncate_words(item["description"], 400)
                recommendations.append(item)
                seen.add(book_id)

        if len(recommendations) < self.result_count:
            for candidate in candidates:
                candidate_id = candidate.get("id")
                if candidate_id and candidate_id not in seen and candidate_id in candidate_map:
                    item = dict(candidate_map[candidate_id])
                    description_set = False
                    if summary_map and summary_map.get(candidate_id):
                        description_set = apply_summary_payload(item, summary_map[candidate_id])
                    if not description_set and item.get("description"):
                        item["description"] = self._truncate_words(item["description"], 400)
                    recommendations.append(item)
                    seen.add(candidate_id)
                if len(recommendations) >= self.result_count:
                    break

        return recommendations[:self.result_count]

    def _merge_recommendations(
        self,
        primary: List[Dict[str, Any]],
        secondary: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        merged: List[Dict[str, Any]] = []
        seen = set()

        for collection in (primary, secondary):
            for item in collection:
                key = item.get("id") or item.get("title")
                if not key or key in seen:
                    continue
                merged.append(item)
                seen.add(key)
                if len(merged) >= self.result_count:
                    return merged

        return merged

    def _truncate_words(self, text: str, max_words: int) -> str:
        if not text:
            return ""
        words = text.replace("\n", " ").split()
        if len(words) <= max_words:
            return " ".join(words).strip()
        return " ".join(words[:max_words]).strip()

    def _top_keys(self, scores: Dict[str, float], limit: int) -> List[str]:
        return [k for k, _v in sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]]
