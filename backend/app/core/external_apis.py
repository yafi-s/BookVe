
import logging
from typing import Any, Dict, List, Optional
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

class AniListAPI:
    BASE_URL = "https://graphql.anilist.co"
    
    @staticmethod
    async def search_light_novels(query: str, limit: int = 10) -> Optional[List[Dict[str, Any]]]:
        """Search for light novels on AniList."""
        graphql_query = '''
        query ($search: String, $perPage: Int) {
            Page(page: 1, perPage: $perPage) {
                media(search: $search, type: MANGA, format: NOVEL, sort: SEARCH_MATCH) {
                    id
                    title {
                        romaji
                        english
                        native
                    }
                    coverImage {
                        large
                        medium
                    }
                    description(asHtml: false)
                    chapters
                    volumes
                    status
                    startDate {
                        year
                        month
                        day
                    }
                    staff(perPage: 5) {
                        edges {
                            node {
                                name {
                                    full
                                    native
                                }
                            }
                            role
                        }
                    }
                    genres
                    averageScore
                    popularity
                    countryOfOrigin
                }
            }
        }
        '''
        
        try:
            response = await get_client().post(
                AniListAPI.BASE_URL,
                json={"query": graphql_query, "variables": {"search": query, "perPage": limit}},
            )
            response.raise_for_status()
            data = response.json()
            if "errors" in data:
                logger.error("AniList API errors: %s", data["errors"])
                return None
            return data.get("data", {}).get("Page", {}).get("media", [])
                
        except Exception as e:
            logger.error("Error searching AniList: %s", type(e).__name__)
            return None
    
    @staticmethod
    def parse_novel_data(novel: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse AniList response into our format."""
        try:
            # Generate unique ID for AniList novels
            novel_id = f"anilist_{novel['id']}"
            
            # Get the best available title
            title = (novel['title'].get('english') or 
                    novel['title'].get('romaji') or 
                    novel['title'].get('native', 'Unknown Title'))
            
            # Extract author from staff
            author = "Unknown Author"
            for edge in novel.get('staff', {}).get('edges', []):
                if edge['role'] in ['Story', 'Original Creator', 'Story & Art']:
                    author = edge['node']['name']['full']
                    break
            
            # Parse publication date
            start_date = novel.get('startDate', {})
            published_date = None
            if start_date.get('year'):
                month, day = start_date.get('month') or 1, start_date.get('day') or 1
                published_date = f"{start_date['year']}-{month:02d}-{day:02d}"
            
            return {
                "isbn": novel_id,
                "title": title,
                "author": author,
                "total_pages": novel.get('chapters') or (novel.get('volumes', 0) or 0) * 10 or 0,
                "cover_image_url": novel.get('coverImage', {}).get('large'),
                "description": novel.get('description'),
                "published_date": published_date,
                "publisher": "Light Novel",
                "categories": novel.get('genres', []),
                "rating": f"{novel.get('averageScore', 0)/10:.1f}" if novel.get('averageScore') else None,
                "status": novel.get('status', 'UNKNOWN'),
                "is_webnovel": True,
                "source": "anilist",
                "country_of_origin": novel.get('countryOfOrigin', 'JP')
            }
        except Exception as e:
            logger.error(f"Error parsing AniList novel data: {e}")
            return None

anilist_api = AniListAPI()
