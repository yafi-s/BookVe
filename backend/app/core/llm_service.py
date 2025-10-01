from typing import List, Dict
import httpx
from app.config import settings

class LLMService:
    """
    Placeholder for LLM integration.
    Ready to implement with LangChain/RAG when needed.
    """
    
    def __init__(self):
        self.api_key = settings.LLM_API_KEY
        self.model = "gpt-3.5-turbo"  # or your preferred model
    
    async def get_recommendations(self, user_reading_data: Dict) -> List[Dict]:
        """
        Generate book recommendations based on user's reading history.
        
        TODO: Implement with LangChain and RAG pipeline
        - Set up vector store for book embeddings
        - Create recommendation prompt template
        - Implement similarity search
        - Generate personalized recommendations
        """
        
        # For now, return mock data
        return [
            {
                "title": "Recommended Book 1",
                "author": "Author Name",
                "reason": "Based on your interest in fantasy",
                "confidence": 0.85
            }
        ]
    
    def prepare_reading_context(self, books: List[Dict]) -> str:
        """
        Prepare user's reading context for LLM.
        """
        completed = [b for b in books if b['status'] == 'Completed']
        reading = [b for b in books if b['status'] == 'Reading']
        
        context = f"""
        User has completed {len(completed)} books and is currently reading {len(reading)} books.
        Completed books: {', '.join([b['title'] for b in completed[:5]])}
        Currently reading: {', '.join([b['title'] for b in reading[:3]])}
        """
        
        return context.strip() 