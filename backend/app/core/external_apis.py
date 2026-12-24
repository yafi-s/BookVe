
import logging
from typing import Any, Dict, Optional
from urllib.parse import quote

from app.config import settings
from app.core.http import get_client

logger = logging.getLogger(__name__)

class GoogleBooksAPI:
    BASE_URL = "https://www.googleapis.com/books/v1/volumes"

    @staticmethod
    def _select_cover_url(image_links: Optional[Dict[str, str]]) -> Optional[str]:
        if not image_links:
            return None
        for key in ("extraLarge", "large", "medium", "thumbnail", "smallThumbnail"):
            url = image_links.get(key)
            if url:
                return url.replace("http://", "https://", 1)
        return None
    
    @staticmethod
    async def search_book(query: str, query_type: str = "all") -> Optional[Dict[str, Any]]:
        """
        Search for a book using Google Books API.
        query_type: "isbn", "title", "author", or "all"
        """
        try:
            prefix = {"isbn": "isbn:", "title": "intitle:", "author": "inauthor:", "subject": "subject:"}
            data = await GoogleBooksAPI._get("", {"q": prefix.get(query_type, "") + query, "maxResults": 10})
            return data
        except Exception as e:
            logger.error("Error searching Google Books: %s", type(e).__name__)
            return None

    @staticmethod
    async def get_volume(volume_id: str) -> Optional[Dict[str, Any]]:
        """Fetch one volume by Google's own id."""
        try:
            return await GoogleBooksAPI._get(f"/{quote(volume_id, safe='')}", {})
        except Exception as e:
            logger.error("Error fetching a Google Books volume: %s", type(e).__name__)
            return None

    @staticmethod
    async def _get(path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        # The key goes in a header: httpx logs request URLs, and its errors quote them.
        headers = {"X-Goog-Api-Key": settings.GOOGLE_BOOKS_API_KEY} if settings.GOOGLE_BOOKS_API_KEY else {}
        response = await get_client().get(GoogleBooksAPI.BASE_URL + path, params=params, headers=headers)
        response.raise_for_status()
        return response.json()

    @staticmethod
    def parse_book_data(book_item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse Google Books API response into our format."""
        try:
            volume_info = book_item.get("volumeInfo", {})
            
            by_type = {i.get("type"): i.get("identifier") for i in volume_info.get("industryIdentifiers", [])}
            isbn = by_type.get("ISBN_13") or by_type.get("ISBN_10")
            if not isbn and book_item.get("id") and volume_info.get("title"):
                isbn = f"google_{book_item['id']}"
            if not isbn:
                return None

            return {
                "isbn": isbn,
                "title": volume_info.get("title", "Unknown Title"),
                "author": ", ".join(volume_info.get("authors", ["Unknown Author"])),
                "total_pages": volume_info.get("pageCount", 0),
                "cover_image_url": GoogleBooksAPI._select_cover_url(volume_info.get("imageLinks")),
                "description": volume_info.get("description"),
                "published_date": volume_info.get("publishedDate"),
                "publisher": volume_info.get("publisher"),
                "categories": volume_info.get("categories", []),
                "source": "google",
            }
        except Exception as e:
            logger.error(f"Error parsing book data: {e}")
            return None
