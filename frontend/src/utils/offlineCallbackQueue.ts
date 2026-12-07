import { apiClient } from '../api/client';

export interface QueuedCallbackItem {
  request_uuid: string;
  idempotency_key: string;
  destination: string;
  destination_type: 'sip_extension' | 'mobile_number';
  preferred_language: string;
  reason: string;
  preferred_time: string;
  consent_given: boolean;
  sync_status: 'QUEUED_LOCALLY' | 'SYNCING' | 'REGISTERED' | 'FAILED';
  created_at: string;
  last_error?: string;
}

const DB_NAME = 'dd_awaaz_offline_db';
const STORE_NAME = 'callback_queue';

function openQueueDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: 'request_uuid' });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function saveOfflineCallback(item: QueuedCallbackItem): Promise<void> {
  const db = await openQueueDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite');
    tx.objectStore(STORE_NAME).put(item);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

export async function listOfflineCallbacks(): Promise<QueuedCallbackItem[]> {
  const db = await openQueueDb();
  const rows = await new Promise<QueuedCallbackItem[]>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readonly');
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => resolve((req.result || []) as QueuedCallbackItem[]);
    req.onerror = () => reject(req.error);
  });
  db.close();
  return rows.sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export async function removeOfflineCallback(requestUuid: string): Promise<void> {
  const db = await openQueueDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite');
    tx.objectStore(STORE_NAME).delete(requestUuid);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

export async function syncOfflineCallbacks(): Promise<{ synced: number; failed: number }> {
  const items = await listOfflineCallbacks();
  let synced = 0;
  let failed = 0;
  for (const item of items) {
    if (item.sync_status === 'REGISTERED') continue;
    try {
      await apiClient.post('/api/v1/callbacks', {
        request_uuid: item.request_uuid,
        idempotency_key: item.idempotency_key,
        destination: item.destination,
        destination_type: item.destination_type,
        preferred_language: item.preferred_language,
        reason: item.reason || null,
        preferred_time: item.preferred_time || null,
        consent_given: item.consent_given,
      });
      await removeOfflineCallback(item.request_uuid);
      synced += 1;
    } catch (err) {
      failed += 1;
      await saveOfflineCallback({
        ...item,
        sync_status: 'FAILED',
        last_error: err instanceof Error ? err.message : 'Sync failed',
      });
    }
  }
  return { synced, failed };
}
