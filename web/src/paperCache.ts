import type { Practice, PracticeSummary, Result, Trade } from './paperApi';
export interface Pending { id: string; practice: string | null; body: Trade | { initial_cash: string; previous_id?: string }; }
export interface PaperCache { list: PracticeSummary[]; details: Record<string, Practice>; selected: string | null; pending?: Pending; result?: Result }
const prefix = 'stock-agent-paper-v1:';
function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open('stock-agent-paper-v1', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('accounts');
    r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error);
  });
}
export async function readPaperCache(owner: string): Promise<PaperCache | undefined> {
  const db = await database();
  try { return await new Promise((resolve, reject) => { const r = db.transaction('accounts').objectStore('accounts').get(owner); r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); }); }
  finally { db.close(); }
}
export async function writePaperCache(owner: string, value: PaperCache) {
  const db = await database();
  try { await new Promise<void>((resolve, reject) => { const tx = db.transaction('accounts', 'readwrite'); tx.objectStore('accounts').put(value, owner); tx.oncomplete = () => resolve(); tx.onerror = () => reject(tx.error); tx.onabort = () => reject(tx.error); }); }
  finally { db.close(); }
}
export async function clearPaperCaches() {
  // Remove the offline identity first, even if IndexedDB is unavailable.
  for (const key of Object.keys(localStorage)) if (key.startsWith(prefix)) localStorage.removeItem(key);
  localStorage.removeItem('stock-agent-offline-session');
  if ('indexedDB' in globalThis) {
    const db = await database();
    try { await new Promise<void>((resolve, reject) => { const tx = db.transaction('accounts', 'readwrite'); tx.objectStore('accounts').clear(); tx.oncomplete = () => resolve(); tx.onerror = () => reject(tx.error); }); }
    finally { db.close(); }
  }
}
