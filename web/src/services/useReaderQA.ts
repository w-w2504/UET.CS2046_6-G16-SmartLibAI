import { useEffect, useRef, useState } from 'react';
import type { QARequest, QAResponse } from '../types/api';
import { apiRequest } from './apiClient';

type QAState =
  | { phase: 'idle' | 'loading' }
  | { phase: 'error'; message: string }
  | { phase: 'result'; data: QAResponse };

export const QUESTION_LIMIT = 1000;

export function useReaderQA(bookId: string, snapshotId?: string, currentChapterId?: string) {
  const [question, setQuestion] = useState('');
  const [state, setState] = useState<QAState>({ phase: 'idle' });
  const pending = useRef<AbortController | null>(null);
  const normalized = question.normalize('NFC').trim();
  const tooLong = Array.from(normalized).length > QUESTION_LIMIT;

  useEffect(() => () => {
    pending.current?.abort();
    pending.current = null;
  }, []);

  async function submit() {
    if (!snapshotId || !normalized || tooLong || pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    const payload: QARequest = {
      book_id: bookId,
      snapshot_id: snapshotId,
      question: normalized,
      ...(currentChapterId ? { current_chapter_id: currentChapterId } : {}),
    };
    setState({ phase: 'loading' });
    const timer = window.setTimeout(() => {
      if (pending.current !== controller) return;
      pending.current = null;
      controller.abort();
      setState({ phase: 'error', message: 'Quá thời gian chờ hỏi đáp. Bạn có thể thử lại.' });
    }, 35_000);
    try {
      const { data } = await apiRequest<QAResponse>('/qa', {
        method: 'POST', body: JSON.stringify(payload), signal: controller.signal, cache: 'no-store',
      });
      if (controller.signal.aborted) return;
      if (data.snapshot_id !== snapshotId || !data.citations.every(
        source => source.book_id === bookId && source.snapshot_id === snapshotId,
      )) throw new Error('Phản hồi hỏi đáp không khớp sách hoặc phiên bản đang đọc.');
      setState({ phase: 'result', data });
    } catch (error) {
      if (controller.signal.aborted) return;
      const message = error && typeof error === 'object' && 'message' in error && typeof error.message === 'string'
        && !(error instanceof TypeError)
        ? error.message : 'Không thể kết nối dịch vụ hỏi đáp. Bạn có thể thử lại.';
      setState({ phase: 'error', message });
    } finally {
      window.clearTimeout(timer);
      if (pending.current === controller) pending.current = null;
    }
  }

  return { question, setQuestion, state, tooLong, canSubmit: Boolean(normalized) && !tooLong && state.phase !== 'loading', submit };
}
