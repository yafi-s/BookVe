
import httpx
from typing import Optional, Dict, Any, List
import logging
from app.config import settings
import asyncio
import random
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import re
import cloudscraper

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
            params = {
                "maxResults": 10
            }
            if settings.GOOGLE_BOOKS_API_KEY:
                params["key"] = settings.GOOGLE_BOOKS_API_KEY
            
            if query_type == "isbn":
                params["q"] = f"isbn:{query}"
            elif query_type == "title":
                params["q"] = f"intitle:{query}"
            elif query_type == "author":
                params["q"] = f"inauthor:{query}"
            else:
                params["q"] = query
            
            async with httpx.AsyncClient() as client:
                response = await client.get(GoogleBooksAPI.BASE_URL, params=params)
                response.raise_for_status()
                return response.json()
                
        except Exception as e:
            logger.error(f"Error searching Google Books: {e}")
            return None
    
    @staticmethod
    def parse_book_data(book_item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse Google Books API response into our format."""
        try:
            volume_info = book_item.get("volumeInfo", {})
            
            # Extract ISBN
            isbn = None
            identifiers = volume_info.get("industryIdentifiers", [])
            for identifier in identifiers:
                if identifier.get("type") in ["ISBN_13", "ISBN_10"]:
                    isbn = identifier.get("identifier")
                    break
            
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
                "categories": volume_info.get("categories", [])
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
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    AniListAPI.BASE_URL,
                    json={
                        "query": graphql_query,
                        "variables": {
                            "search": query,
                            "perPage": limit
                        }
                    },
                    timeout=10.0
                )
                response.raise_for_status()
                data = response.json()
                
                if "errors" in data:
                    logger.error(f"AniList API errors: {data['errors']}")
                    return None
                    
                return data.get("data", {}).get("Page", {}).get("media", [])
                
        except Exception as e:
            logger.error(f"Error searching AniList: {e}")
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
                published_date = f"{start_date.get('year', '')}-{start_date.get('month', '01'):02d}-{start_date.get('day', '01'):02d}"
            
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

class NovgoScraper:
    BASE_URL = "https://novgo.net"
    SEARCH_URL = f"{BASE_URL}/most-popular"
    USER_AGENTS = [
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.1.1 Safari/605.1.15',
        'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    ]

    @staticmethod
    def _cloudscraper_get(url: str, headers: Dict[str, str]) -> str:
        scraper = cloudscraper.create_scraper()
        response = scraper.get(url, headers=headers)
        response.raise_for_status()
        return response.text

    @staticmethod
    def _absolutize_url(url: Optional[str]) -> Optional[str]:
        if not url:
            return url
        u = url
        if u.startswith('//'):
            u = 'https:' + u
        if not u.startswith('http'):
            u = urljoin(NovgoScraper.BASE_URL, u)
        return u

    @staticmethod
    def _upgrade_cover_url(url: Optional[str]) -> Optional[str]:
        if not url:
            return url
        u = NovgoScraper._absolutize_url(url) or url
        # Try to switch thumbs -> full uploads
        if '/uploads/thumbs/' in u:
            u = u.replace('/uploads/thumbs/', '/uploads/')
        # Remove size suffixes like -150x200 before extension
        u = re.sub(r'-(?:\d{2,4}x\d{2,4})(?=\.(?:jpg|jpeg|png|webp)$)', '', u, flags=re.I)
        return u

    @staticmethod
    async def _prefer_highres_or_original(original_url: Optional[str], candidate_highres_url: Optional[str]) -> Optional[str]:
        """Return high-res if reachable, else original (both absolute)."""
        original_abs = NovgoScraper._absolutize_url(original_url)
        candidate_abs = NovgoScraper._absolutize_url(candidate_highres_url)
        if candidate_abs and candidate_abs != original_abs:
            try:
                async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
                    resp = await client.head(candidate_abs)
                    if resp.status_code < 400:
                        return candidate_abs
            except Exception:
                pass
        return original_abs or candidate_abs

    @staticmethod
    def _parse_number_maybe_abbrev(text: str) -> int:
        """Parse numbers like '1,234', '1.2K', '2k', '15' into an int."""
        if not text:
            return 0
        s = text.strip().replace(',', '').lower()
        try:
            # Handle abbreviations
            if s.endswith('k'):
                return int(float(s[:-1]) * 1000)
            if s.endswith('m'):
                return int(float(s[:-1]) * 1000000)
            # Plain integer
            m = re.search(r"(\d+(?:\.\d+)?)", s)
            if m:
                num = m.group(1)
                if '.' in num:
                    # decimal without suffix, treat as int
                    return int(float(num))
                return int(num)
        except Exception:
            return 0
        return 0

    @staticmethod
    def _normalize_status(text: str) -> str:
        if not text:
            return "UNKNOWN"
        t = text.strip().upper()
        if any(x in t for x in ["COMPLETE", "COMPLETED", "END", "ENDED", "FINISHED"]):
            return "COMPLETED"
        if any(x in t for x in ["ONGOING", "ON-GOING", "UPDATING", "IN PROGRESS"]):
            return "ONGOING"
        return "UNKNOWN"

    @staticmethod
    def _clean_author(text: str) -> str:
        """Trim trailing extra meta after author and normalize spacing/length."""
        if not text:
            return "Unknown Author"
        # Cut off at common following fields (robust)
        s = re.split(r"\b(Genre|Source|Status|Rating|Latest\s+chapters|Chapter\s+List|See\s+more|Description)\b", text, flags=re.I)[0]
        # If concatenated directly before 'Genre', split there as well
        g = re.search(r"\bGenre\b", s, flags=re.I)
        if g:
            s = s[:g.start()]
        # Normalize whitespace and trim punctuation
        s = re.sub(r"\s{2,}", " ", s).strip(" ,;:-\u00a0")
        # Avoid overly long author fields
        if len(s) > 80:
            parts = [p.strip() for p in re.split(r",|•|\|", s) if p.strip()]
            if parts:
                s = ", ".join(parts[:2])
        return s or "Unknown Author"

    @staticmethod
    def _select_novel_elements(soup: BeautifulSoup) -> List[Any]:
        # Novgo "Most Popular" layout: rows inside list-truyen container
        list_container = soup.select_one('div.list.list-truyen, div.list-truyen')
        if list_container:
            row_elems = list_container.select('div.row')
            row_elems = [r for r in row_elems if r.select_one('h3.truyen-title')]
            if row_elems:
                return row_elems
        # Primary known card grid layout
        elements = soup.select('div.col-lg-3.col-md-4.col-sm-6.col-xs-12')
        if elements:
            return elements
        # Common Bootstrap alt layout
        elements = soup.select('div.col-6.col-md-4.col-lg-3')
        if elements:
            return elements
        # Fallback: any column div that contains an h2/h3/h4 link
        candidates: List[Any] = []
        for div in soup.select('div'):
            if div.select_one('h3 a, h2 a, h4 a, .h5 a, .h4 a'):
                candidates.append(div)
        return candidates

    @staticmethod
    async def scrape_popular_novels(page: int = 1, limit: int = 10) -> Optional[List[Dict[str, Any]]]:
        """Scrape popular novels from Novgo."""
        try:
            await asyncio.sleep(random.uniform(0.5, 1.5))
            headers = {
                'User-Agent': random.choice(NovgoScraper.USER_AGENTS),
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Connection': 'keep-alive',
                'Referer': NovgoScraper.BASE_URL,
            }
            url = f"{NovgoScraper.SEARCH_URL}?page={page}"
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
                response = await client.get(url, headers=headers)
                # Some CF challenges come as 200 with challenge body
                text = response.text
                if response.status_code >= 400:
                    text = ""
            soup = BeautifulSoup(text, 'html.parser') if text else None

            novels: List[Dict[str, Any]] = []
            novel_elements: List[Any] = NovgoScraper._select_novel_elements(soup) if soup else []

            # If nothing found or content looks like a challenge, try cloudscraper
            if not novel_elements or (text and ('cf-chl' in text.lower() or 'cloudflare' in text.lower() or 'Just a moment'.lower() in text.lower())):
                logger.info("[NovgoScraper] Falling back to cloudscraper for page %s", page)
                html2 = await asyncio.to_thread(NovgoScraper._cloudscraper_get, url, headers)
                soup2 = BeautifulSoup(html2, 'html.parser')
                novel_elements = NovgoScraper._select_novel_elements(soup2)[:limit]
            else:
                novel_elements = novel_elements[:limit]

            logger.info(f"[NovgoScraper] Page {page}: Found {len(novel_elements)} novel elements.")
            if len(novel_elements) == 0:
                snippet = (text or '')[:500] if text else ''
                logger.warning(f"[NovgoScraper] Page {page}: No novel elements found. HTML snippet: {snippet}")

            visited_urls: set[str] = set()
            uniques: List[Any] = []
            for el in novel_elements:
                link = (
                    el.select_one('h3.truyen-title a') or
                    el.select_one('h3 a') or el.select_one('a[title]') or el.select_one('a')
                )
                href = urljoin(NovgoScraper.BASE_URL, link.get('href', '')) if link else None
                if href and href in visited_urls:
                    continue
                if href:
                    visited_urls.add(href)
                uniques.append(el)

            for idx, element in enumerate(uniques):
                try:
                    novel_data = await NovgoScraper._parse_novel_element(element)
                    if novel_data:
                        # Always fetch details once; use its cover (thumb path) and fill missing fields
                        if novel_data.get('novel_url'):
                            details = await NovgoScraper.get_novel_details(novel_data['novel_url'])
                            if details:
                                # Always prefer detail cover (keeps /uploads/thumbs/ path as on page)
                                if details.get('cover_image_url'):
                                    novel_data['cover_image_url'] = details['cover_image_url']
                                # Fill other fields only if missing/weak
                                if details.get('author') and (not novel_data.get('author') or novel_data['author'] == 'Unknown Author'):
                                    novel_data['author'] = NovgoScraper._clean_author(details['author'])
                                if details.get('total_pages') and (not novel_data.get('total_pages') or novel_data['total_pages'] <= 1):
                                    novel_data['total_pages'] = details['total_pages']
                                if details.get('status') and novel_data.get('status') == 'UNKNOWN':
                                    novel_data['status'] = details['status']
                                if details.get('categories') and not novel_data.get('categories'):
                                    novel_data['categories'] = details['categories']
                                if details.get('description') and not novel_data.get('description'):
                                    novel_data['description'] = details['description']
                        novels.append(novel_data)
                except Exception as e:
                    logger.warning(f"Error parsing novel element {idx}: {e}")
                    continue
            return novels
        except Exception as e:
            logger.error(f"Error scraping Novgo page {page}: {e}")
            return None

    @staticmethod
    async def search_novels(query: str, limit: int = 10) -> Optional[List[Dict[str, Any]]]:
        """Search for novels on Novgo."""
        try:
            db_novels: List[Dict[str, Any]] = []
            query_lower = query.lower()
            for page in range(1, 4):
                novels = await NovgoScraper.scrape_popular_novels(page, 20)
                if novels:
                    for novel in novels:
                        if (query_lower in novel['title'].lower() or 
                            query_lower in novel['author'].lower()):
                            db_novels.append(novel)
                            if len(db_novels) >= limit:
                                return db_novels[:limit]
                await asyncio.sleep(random.uniform(0.5, 1.0))
            return db_novels[:limit] if db_novels else None
        except Exception as e:
            logger.error(f"Error searching Novgo for '{query}': {e}")
            return None

    @staticmethod
    async def _parse_novel_element(element) -> Optional[Dict[str, Any]]:
        try:
            # Title and URL
            link_elem = (
                element.select_one('h3.truyen-title a') or
                element.select_one('h3.truyen-title') or
                element.select_one('h3 a') or
                element.select_one('h2 a') or
                element.select_one('h4 a') or
                element.select_one('.h5 a') or
                element.select_one('.h4 a') or
                element.select_one('a[title]') or
                element.select_one('a')
            )
            if not link_elem:
                return None
            title = link_elem.get_text(strip=True)
            novel_url = urljoin(NovgoScraper.BASE_URL, link_elem.get('href', ''))

            # Cover image
            cover_elem = (
                element.select_one('img[data-src]') or
                element.select_one('img[data-lazy-src]') or
                element.select_one('img[data-original]') or
                element.select_one('img[src]')
            )
            cover_url = None
            if cover_elem:
                # Support common lazy-load attributes
                cover_url = (
                    cover_elem.get('data-src') or
                    cover_elem.get('data-lazy-src') or
                    cover_elem.get('data-original') or
                    cover_elem.get('src')
                )
                # Prefer full-size when available; otherwise keep the provided thumb
                upgraded = NovgoScraper._upgrade_cover_url(cover_url)
                cover_url = await NovgoScraper._prefer_highres_or_original(cover_url, upgraded)

            # If still not available or looks like a logo, attempt to use og:image from detail page (only once)
            # Prefer higher-res cover when the list-card provides only a tiny thumb or logo
            low_res_thumb = bool(cover_url and '/uploads/thumbs/' in str(cover_url))
            if ((not cover_url) or low_res_thumb or str(cover_url).endswith('/web/logo.png')) and novel_url:
                try:
                    details_for_cover = await NovgoScraper.get_novel_details(novel_url)
                    if details_for_cover and details_for_cover.get('cover_image_url'):
                        cover_url = await NovgoScraper._prefer_highres_or_original(
                            cover_url,
                            NovgoScraper._upgrade_cover_url(details_for_cover['cover_image_url'])
                        )
                except Exception:
                    pass

            # Meta info: Author, Chapters, Status (search textual patterns as fallback)
            author = "Unknown Author"
            chapters = 0
            status = "UNKNOWN"

            # Structured small/meta tags (expand selectors)
            meta_elems = element.select('div.text-muted small, small, span.small, div.meta small, .meta, .text-muted, li')
            for meta in meta_elems:
                text = meta.get_text(strip=True)
                if re.search(r'author', text, flags=re.I):
                    # Try to extract after colon
                    m = re.search(r'author\s*[:：]\s*(.+)', text, flags=re.I)
                    if m:
                        author = m.group(1).strip() or author
                if re.search(r'chapter', text, flags=re.I):
                    chapters = max(chapters, NovgoScraper._parse_number_maybe_abbrev(text))
                if re.search(r'status', text, flags=re.I):
                    status = NovgoScraper._normalize_status(text)

            # Prefer explicit author element if present
            author_elem = element.select_one('span.author')
            if author_elem:
                author = author_elem.get_text(strip=True) or author

            # Prefer explicit latest chapter element if present
            chapter_elem = element.select_one('span.chapter-text')
            if chapter_elem:
                m = re.search(r'(\d+)', chapter_elem.get_text(strip=True))
                if m:
                    chapters = max(chapters, int(m.group(1)))

            # If a "full" label is present, mark as completed
            if element.select_one('.label-title.label-full'):
                status = 'COMPLETED'

            # Genres
            genre_elems = element.select('a[href^="/genre/"], a.badge.badge-secondary, a.badge, a.tag, a.genre, a[href*="/genre/"], span.badge, span.tag')
            genres = [g.get_text(strip=True) for g in genre_elems if g.get_text(strip=True)]
            if not genres:
                # Fallback: parse inline "Genre: X , Y , Z"
                text_block = element.get_text(" ", strip=True)
                m = re.search(r'Genre\s*[:：]\s*([^\n\r]+?)(?:\s+Source|\s+Status|$)', text_block, flags=re.I)
                if m:
                    genres = [p.strip() for p in re.split(r",|/|•|\|", m.group(1)) if p.strip()]

            # Description
            desc_elem = (
                element.select_one('div.text-muted:not(small)') or
                element.select_one('div.card-text') or
                element.select_one('p') or
                element.select_one('div.description')
            )
            description = desc_elem.get_text(strip=True)[:240] if desc_elem else ""

            novel_id = f"novgo_{re.sub(r'[^a-zA-Z0-9]', '_', title.lower())[:50]}"
            return {
                "isbn": novel_id,
                "title": title,
                "author": NovgoScraper._clean_author(author),
                "total_pages": max(1, int(chapters or 0)),
                "cover_image_url": cover_url,
                "description": description,
                "published_date": None,
                "publisher": "WebNovel",
                "categories": genres,
                "rating": None,
                "status": status,
                "is_webnovel": True,
                "source": "novgo_scrape",
                "novel_url": novel_url
            }
        except Exception as e:
            logger.error(f"Error parsing novel element: {e}")
            return None

    @staticmethod
    async def get_novel_details(novel_url: str) -> Optional[Dict[str, Any]]:
        try:
            await asyncio.sleep(random.uniform(0.5, 1.5))
            headers = {
                'User-Agent': random.choice(NovgoScraper.USER_AGENTS),
            }
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(novel_url, headers=headers, follow_redirects=True)
                response.raise_for_status()
                soup = BeautifulSoup(response.text, 'html.parser')
                # Try common patterns for labelled data blocks
                full_text = soup.get_text(" ", strip=True)
                author = None
                chapters = None
                status = None
                latest_chapter = None
                # Cover from detail page markup (preferred over og:image for consistency with site)
                cover_detail_img = soup.select_one('div.books div.book img, div.book img, .info-holder .book img')
                cover_from_detail = None
                if cover_detail_img and cover_detail_img.get('src'):
                    cover_from_detail = NovgoScraper._absolutize_url(cover_detail_img.get('src'))
                # Author
                m = re.search(r'Author\s*[:：]\s*([^|•\n]+)', full_text, flags=re.I)
                if m:
                    author = m.group(1).strip()
                # Chapters
                m = re.search(r'Chapter[s]?\s*[:：]\s*([\d,.]+\s*[kKmM]?)', full_text, flags=re.I)
                if m:
                    chapters = NovgoScraper._parse_number_maybe_abbrev(m.group(1))
                # Latest chapters block often includes: "Latest chapters Chapter 2165 ..."
                m = re.search(r'Latest\s+chapters.*?Chapter\s+(\d+)', full_text, flags=re.I)
                if m:
                    try:
                        latest_chapter = int(m.group(1))
                    except Exception:
                        latest_chapter = None
                # Status
                m = re.search(r'Status\s*[:：]\s*([A-Za-z\- ]+)', full_text, flags=re.I)
                if m:
                    status = NovgoScraper._normalize_status(m.group(1))

                # Genres
                genres = [g.get_text(strip=True) for g in soup.select('a[href*="/genre/"], .genres a, .tags a, span.badge, a.badge') if g.get_text(strip=True)]
                # Description
                desc_elem = soup.select_one('.description, .post-content p, .summary, .desc, article p, meta[name="description"]')
                description = None
                if desc_elem:
                    description = desc_elem.get_text(strip=True) if hasattr(desc_elem, 'get_text') else desc_elem.get('content')
                # Try Open Graph image for better covers
                og_image = soup.select_one('meta[property="og:image"]')
                cover_from_og = og_image.get('content') if og_image else None
                cover_from_og = NovgoScraper._upgrade_cover_url(cover_from_og)

                details: Dict[str, Any] = {}
                if author:
                    details['author'] = NovgoScraper._clean_author(author)
                if chapters is not None and chapters > 0:
                    details['total_pages'] = chapters
                if latest_chapter is not None and (details.get('total_pages', 0) < latest_chapter):
                    details['total_pages'] = latest_chapter
                if status:
                    details['status'] = status
                if genres:
                    details['categories'] = genres
                if description:
                    details['description'] = description[:600]
                # Prefer explicit cover from page; fallback to og:image
                if cover_from_detail:
                    details['cover_image_url'] = cover_from_detail
                elif cover_from_og:
                    details['cover_image_url'] = cover_from_og
                return details or None
        except Exception as e:
            logger.error(f"Error fetching novel details from {novel_url}: {e}")
            return None

novgo_scraper = NovgoScraper() 
