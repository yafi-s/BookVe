import { createApiClient } from './apiClient';
import { createDemoClient } from './demoClient';

export const isDemo = import.meta.env.VITE_DEMO === '1';
export const client = isDemo ? createDemoClient() : createApiClient(import.meta.env.VITE_API_URL || 'http://localhost:8000');
