const PROD_API_URL = 'https://plant-transit-api.rangtaali2026.workers.dev';

// Ensure we never resolve to an empty base or local relative path in production
const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL && process.env.NEXT_PUBLIC_API_BASE_URL !== ''
    ? process.env.NEXT_PUBLIC_API_BASE_URL
    : PROD_API_URL;

export async function fetchApi<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const cleanBase = API_BASE_URL.replace(/\/+$/, '');
  const cleanPath = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;
  const url = `${cleanBase}${cleanPath}`;

  const headers = new Headers(options.headers);
  headers.set('Content-Type', 'application/json');
  const token = typeof window !== 'undefined' ? localStorage.getItem('auth_token') : null;
  if (token && !headers.has('Authorization')) headers.set('Authorization', 'Bearer ' + token);

  const response = await fetch(url, {
    ...options,
    headers,
  });

  const text = await response.text();

  let data: any;
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error(`API responded with invalid non-JSON content (${response.status}): ${text.slice(0, 150)}...`);
  }

  if (response.status === 401 && token && !new Headers(options.headers).has('Authorization') && !cleanPath.startsWith('/api/driver/') && !cleanPath.startsWith('/api/auth/') && typeof window !== 'undefined') {
    localStorage.removeItem('auth_token');
    localStorage.removeItem('plant_transit_active_session');
    localStorage.removeItem('user_profile');
    window.location.replace('/login');
  }
  if (!response.ok) {
    throw new Error(data.error || `API request failed with status ${response.status}`);
  }

  return data as T;
}
