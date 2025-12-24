from __future__ import annotations

from typing import Dict, List, Any, Tuple
import asyncio
import logging

from pydantic import BaseModel, Field

from app.config import settings

logger = logging.getLogger(__name__)


class RecommendationIds(BaseModel):
    ids: List[str] = Field(min_length=3, max_length=3)


class LLMService:
    """
    LangChain-backed recommendation service.
    Returns book cards only (no LLM text).
    """

    def __init__(self) -> None:
        self.provider = settings.LLM_PROVIDER.lower().strip()
        self.result_count = settings.RECOMMENDER_RESULT_COUNT

    async def get_recommendations(self, db, user_id: str) -> List[Dict[str, Any]]:
        user_books = await db.user_books.find({
            "user_id": user_id,
            "status": {"$in": ["Reading", "Completed", "To Read"]}
        }).to_list(length=None)

        if not user_books:
            return []

        profile, owned_ids = await self._build_profile(db, user_books)
        candidates = await self._load_candidates(db, owned_ids)
        if not candidates:
            return []

        candidate_docs, candidate_map = self._build_candidate_docs(candidates)
        if not candidate_docs:
            return []
        query = self._profile_to_query(profile)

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
            top_candidates = list(candidate_map.values())

        selected_ids = await self._select_ids(profile, top_candidates)
        return self._hydrate_recommendations(selected_ids, candidate_map, profile, top_candidates)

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

    async def _load_candidates(self, db, owned_ids: List[str]) -> List[Dict[str, Any]]:
        cursor = db.global_book_metadata.find({
            "_id": {"$nin": owned_ids}
        }).limit(settings.RECOMMENDER_CANDIDATE_LIMIT)
        return await cursor.to_list(length=None)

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
                "is_webnovel": item.get("is_webnovel", False)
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

    def _get_llm(self):
        if self.provider == "openai":
            if not settings.OPENAI_API_KEY:
                raise RuntimeError("OPENAI_API_KEY is not set")
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                api_key=settings.OPENAI_API_KEY,
                model=settings.OPENAI_MODEL,
                temperature=0.2
            )

        from langchain_community.chat_models import ChatOllama
        return ChatOllama(
            model=settings.OLLAMA_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.2
        )

    async def _select_ids(self, profile: Dict[str, Any], candidates: List[Dict[str, Any]]) -> List[str]:
        if len(candidates) <= self.result_count:
            return [c["id"] for c in candidates if c.get("id")][:self.result_count]

        try:
            from langchain_core.prompts import ChatPromptTemplate
            from langchain_core.output_parsers import PydanticOutputParser

            parser = PydanticOutputParser(pydantic_object=RecommendationIds)
            llm = self._get_llm()

            def format_candidate(candidate: Dict[str, Any]) -> str:
                categories = candidate.get("categories") or []
                return (
                    f"- id: {candidate.get('id')} | {candidate.get('title')} | "
                    f"{candidate.get('author')} | {', '.join(categories)} | "
                    f"{'webnovel' if candidate.get('is_webnovel') else 'book'}"
                )

            candidates_text = "\n".join(format_candidate(c) for c in candidates[:12])

            prompt = ChatPromptTemplate.from_messages([
                (
                    "system",
                    "You are a recommendation selector. "
                    "Return exactly 3 book ids from the candidate list."
                ),
                (
                    "human",
                    "User profile:\n{profile}\n\n"
                    "Candidates:\n{candidates}\n\n"
                    "{format_instructions}"
                ),
            ])

            chain = prompt | llm | parser
            result = await chain.ainvoke({
                "profile": profile,
                "candidates": candidates_text,
                "format_instructions": parser.get_format_instructions()
            })

            ids = [book_id for book_id in result.ids if book_id]
            if len(ids) >= self.result_count:
                return ids[:self.result_count]
        except Exception as exc:
            logger.warning("LLM selection failed, falling back to heuristic: %s", exc)

        return self._heuristic_ids(profile, candidates)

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
        candidates: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        recommendations = []
        seen = set()

        for book_id in ids:
            if book_id in candidate_map and book_id not in seen:
                recommendations.append(candidate_map[book_id])
                seen.add(book_id)

        if len(recommendations) < self.result_count:
            for candidate in candidates:
                candidate_id = candidate.get("id")
                if candidate_id and candidate_id not in seen and candidate_id in candidate_map:
                    recommendations.append(candidate_map[candidate_id])
                    seen.add(candidate_id)
                if len(recommendations) >= self.result_count:
                    break

        return recommendations[:self.result_count]

    def _top_keys(self, scores: Dict[str, float], limit: int) -> List[str]:
        return [k for k, _v in sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]]
