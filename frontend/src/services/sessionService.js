import axios from 'axios';

const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const SESSION_KEY = 'bookve_session_id';

class SessionService {
  constructor() {
    this.sessionId = localStorage.getItem(SESSION_KEY);

    // Set up axios defaults
    axios.defaults.baseURL = API_URL;

    // Remove any previous interceptors to avoid duplicates
    if (this.interceptorId !== undefined) {
      axios.interceptors.request.eject(this.interceptorId);
    }
    // Add interceptor to include session ID in every request
    this.interceptorId = axios.interceptors.request.use(
      (config) => {
        const sessionId = localStorage.getItem(SESSION_KEY) || this.sessionId;
        if (sessionId) {
          config.headers['X-Session-ID'] = sessionId;
        }
        return config;
      },
      (error) => Promise.reject(error)
    );
  }

  async getOrCreateSession() {
    if (this.sessionId) {
      return this.sessionId;
    }
    try {
      const response = await axios.post('/api/v1/session');
      this.sessionId = response.data.session_id;
      localStorage.setItem(SESSION_KEY, this.sessionId);
      // Update axios default headers
      axios.defaults.headers.common['X-Session-ID'] = this.sessionId;
      return this.sessionId;
    } catch (error) {
      console.error('Failed to create session:', error);
      throw error;
    }
  }

  getSessionId() {
    return this.sessionId;
  }

  clearSession() {
    this.sessionId = null;
    localStorage.removeItem(SESSION_KEY);
    delete axios.defaults.headers.common['X-Session-ID'];
  }
}

export const sessionService = new SessionService(); 
