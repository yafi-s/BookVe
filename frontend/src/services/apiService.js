import axios from 'axios';
import { sessionService } from './sessionService';

const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

class ApiService {
  constructor() {
    // Ensure we have a session before making requests
    this.ensureSession = async () => {
      if (!sessionService.getSessionId()) {
        await sessionService.getOrCreateSession();
      }
    };
  }

  async searchBooks(query, searchType = 'all', includeWebnovels = true) {
    await this.ensureSession();
    const response = await axios.get(`${API_URL}/api/v1/books/search`, {
      params: {
        q: query,
        search_type: searchType,
        include_webnovels: includeWebnovels
      }
    });
    return response.data;
  }

  async predictiveSearch(query, limit = 8) {
    await this.ensureSession();
    const response = await axios.get(`${API_URL}/api/v1/books/search/predictive`, {
      params: {
        q: query,
        limit: limit
      }
    });
    return response.data;
  }

  async addBook(bookData) {
    await this.ensureSession();
    const response = await axios.post(`${API_URL}/api/v1/books`, bookData);
    return response.data;
  }

  async updateBookProgress(bookId, updateData) {
    await this.ensureSession();
    const response = await axios.put(`${API_URL}/api/v1/books/${bookId}`, updateData);
    return response.data;
  }

  async getDashboard() {
    await this.ensureSession();
    const response = await axios.get(`${API_URL}/api/v1/dashboard`);
    return response.data;
  }

  async addNote(bookId, noteText) {
    await this.ensureSession();
    const response = await axios.post(`${API_URL}/api/v1/books/${bookId}/notes`, {
      text: noteText
    });
    return response.data;
  }

  async getNotes(bookId) {
    await this.ensureSession();
    const response = await axios.get(`${API_URL}/api/v1/books/${bookId}/notes`);
    return response.data;
  }

  async getRecommendations() {
    await this.ensureSession();
    const response = await axios.get(`${API_URL}/api/v1/recommendations`);
    return response.data;
  }

  async deleteBook(bookId) {
    await this.ensureSession();
    const response = await axios.delete(`${API_URL}/api/v1/books/${bookId}`);
    return response.data;
  }

  async deleteNote(bookId, noteId) {
    await this.ensureSession();
    const response = await axios.delete(`${API_URL}/api/v1/books/${bookId}/notes/${noteId}`);
    return response.data;
  }
}

export const apiService = new ApiService(); 
