import { ErrorResponse, HealthResponse } from '../types/api';
import { loadTabState, saveTabState } from './tabStorage';
import { isDemo, demoRequest } from './demo';

import { getSnapshotId } from './navigation';
import { isHiddenBookRoute, requireVisibleBook, type BookIdentity } from './bookVisibility';

const API_BASE = '/api/v1';

export async function checkHealth(signal?: AbortSignal): Promise<HealthResponse> {

  let data: HealthResponse;
  if (isDemo) {
    data = await demoRequest('/health') as HealthResponse;
  } else {
    const res = await fetch(`${API_BASE}/health`, { signal });
    if (!res.ok) throw new Error('Không thể kết nối đến máy chủ');
    data = await res.json();
  }
  if (data.snapshot_id) {
    const state = loadTabState();
    if (!state.snapshot_id) {
      saveTabState({ snapshot_id: getSnapshotId() || data.snapshot_id });
    }
  }
  return data;
}

export async function apiRequest<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<{ data: T; requestId: string }> {
  if (isHiddenBookRoute(endpoint.split('?')[0])) requireVisibleBook({
    book_id: decodeURIComponent(endpoint.split('?')[0].split('/')[2]),
  });
  if (isDemo) {
    const data = await demoRequest(endpoint, options) as T & { request_id: string };
    const detail = data as { book?: BookIdentity };
    if (detail.book) requireVisibleBook(detail.book);
    return { data, requestId: data.request_id };
  }
  const headers = new Headers(options.headers || {});
  
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }

  // Gắn snapshot_id nếu endpoint hỗ trợ và chưa có trong URL/Body
  const url = new URL(`${API_BASE}${endpoint}`, window.location.origin);
  const snapshot = getSnapshotId();
  let body = options.body;
  const method = (options.method ?? 'GET').toUpperCase();
  if (snapshot && url.pathname !== `${API_BASE}/health`) {
    if (method === 'POST' && typeof body === 'string') {
      const payload = JSON.parse(body);
      body = JSON.stringify({ snapshot_id: snapshot, ...payload });
    } else if (method === 'GET' && !url.searchParams.has('snapshot_id')) {
      url.searchParams.set('snapshot_id', snapshot);
    }
  }

  const response = await fetch(url.pathname + url.search, {
    ...options,
    headers,
    body,
  });

  const requestId = response.headers.get('X-Request-ID') || '';

  if (!response.ok) {
    let errPayload: ErrorResponse;
    try {
      errPayload = await response.json();
    } catch {
      errPayload = {
        code: `http_${response.status}`,
        message: 'Lỗi không xác định từ máy chủ',
        field: null,
        module: null,
        request_id: requestId,
      };
    }
    throw errPayload;
  }

  const data: T = await response.json();
  const detail = data as { book?: BookIdentity };
  if (detail?.book) requireVisibleBook(detail.book);
  return { data, requestId };
}

