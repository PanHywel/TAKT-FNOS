// TAKT-FNOS 数据同步桥：不修改 TAKT 上层逻辑，把 TAKT 的 IndexedDB / localStorage
// 数据镜像到 fnOS 服务端，并在多设备之间做记录级合并（last-write-wins + tombstone）。
// 同步范围：训练计划、已完成/取消的训练历史、用户设置、界面设置、Builder 草稿。
// 不包含：进行中训练的 sessionSnapshots（保留在发起设备）。

const DB_NAME = 'takt';
const STORE_CONFIG = {
  workoutPlans: { timestampField: 'updatedAtWallMs' },
  workoutSessions: { timestampField: 'updatedAtWallMs' },
  userSettings: { timestampField: 'updatedAtWallMs' },
};
const KV_KEYS = ['takt:ui-settings-v1', 'takt:builder-draft-v1'];
const COLLECTIONS = ['workoutPlans', 'workoutSessions', 'userSettings', 'kv'];
const BASE_KEY = 'takt:fnos-sync-base-v1';
const RELOAD_GUARD_KEY = 'takt:fnos-sync-reloaded';
const SYNC_INTERVAL_MS = 2000;
const API_URL = new URL('api/sync', new URL('./', import.meta.url)).href;

let syncingPromise = null;
let loopStarted = false;
let loopTimer = null;
let preBootSynced = false;

function emptyCollections() {
  const result = {};
  for (const collection of COLLECTIONS) {
    result[collection] = {};
  }
  return result;
}

function emptyBase() {
  return { collections: emptyCollections() };
}

function loadBase() {
  try {
    const raw = localStorage.getItem(BASE_KEY);
    if (!raw) {
      return emptyBase();
    }
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || !parsed.collections) {
      return emptyBase();
    }
    const base = emptyBase();
    for (const collection of COLLECTIONS) {
      const source = parsed.collections[collection];
      if (source && typeof source === 'object' && !Array.isArray(source)) {
        base.collections[collection] = source;
      }
    }
    return base;
  } catch {
    return emptyBase();
  }
}

function saveBase(base) {
  try {
    localStorage.setItem(BASE_KEY, JSON.stringify(base));
  } catch {
    // localStorage 写入失败（配额等）时忽略，本页内存继续工作
  }
}

function normalizeValue(value, seen = new WeakSet()) {
  if (value === null || typeof value !== 'object') {
    return value;
  }
  if (Array.isArray(value)) {
    return value.map((item) => normalizeValue(item, seen));
  }
  if (seen.has(value)) {
    return null;
  }
  seen.add(value);
  const output = {};
  for (const key of Object.keys(value).sort()) {
    output[key] = normalizeValue(value[key], seen);
  }
  return output;
}

function stableStringify(value) {
  return JSON.stringify(normalizeValue(value));
}

function hashString(input) {
  let hash = 2166136261;
  for (let index = 0; index < input.length; index += 1) {
    hash ^= input.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16);
}

function recordTimestamp(collection, key, value) {
  if (collection === 'kv') {
    if (key === 'takt:builder-draft-v1' && typeof value === 'string') {
      try {
        const parsed = JSON.parse(value);
        if (parsed && typeof parsed.updatedAtWallMs === 'number') {
          return parsed.updatedAtWallMs;
        }
      } catch {
        // fall through
      }
    }
    return Date.now();
  }
  const field = STORE_CONFIG[collection].timestampField;
  const timestamp = value ? value[field] : null;
  return typeof timestamp === 'number' && Number.isFinite(timestamp) ? timestamp : Date.now();
}

function probeDatabase() {
  return new Promise((resolve) => {
    let request;
    try {
      request = indexedDB.open(DB_NAME);
    } catch {
      resolve(false);
      return;
    }
    let existed = true;
    request.onupgradeneeded = () => {
      existed = false;
      try {
        request.transaction.abort();
      } catch {
        // ignore
      }
    };
    request.onsuccess = () => {
      request.result.close();
      resolve(existed);
    };
    request.onerror = () => resolve(false);
    request.onblocked = () => resolve(false);
  });
}

async function databaseExists() {
  if (typeof indexedDB === 'undefined') {
    return false;
  }
  if (typeof indexedDB.databases === 'function') {
    try {
      const databases = await indexedDB.databases();
      return databases.some((item) => item && item.name === DB_NAME);
    } catch {
      return probeDatabase();
    }
  }
  return probeDatabase();
}

function openExistingDatabase() {
  return new Promise((resolve, reject) => {
    let request;
    try {
      request = indexedDB.open(DB_NAME);
    } catch (error) {
      reject(error);
      return;
    }
    let upgraded = false;
    request.onupgradeneeded = () => {
      upgraded = true;
      try {
        request.transaction.abort();
      } catch {
        // ignore
      }
    };
    request.onsuccess = () => {
      if (upgraded) {
        request.result.close();
        reject(new Error('database missing'));
        return;
      }
      resolve(request.result);
    };
    request.onerror = () => reject(request.error || new Error('database open failed'));
  });
}

function readStore(db, storeName) {
  return new Promise((resolve) => {
    if (!db.objectStoreNames.contains(storeName)) {
      resolve([]);
      return;
    }
    try {
      const tx = db.transaction(storeName, 'readonly');
      const request = tx.objectStore(storeName).getAll();
      request.onsuccess = () => resolve(Array.isArray(request.result) ? request.result : []);
      request.onerror = () => resolve([]);
    } catch {
      resolve([]);
    }
  });
}

function applyStoreChanges(db, storeName, puts, deletes) {
  if (puts.length === 0 && deletes.length === 0) {
    return Promise.resolve();
  }
  if (!db.objectStoreNames.contains(storeName)) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    try {
      const tx = db.transaction(storeName, 'readwrite');
      const store = tx.objectStore(storeName);
      for (const value of puts) {
        store.put(value);
      }
      for (const key of deletes) {
        store.delete(key);
      }
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error('idb write failed'));
      tx.onabort = () => reject(tx.error || new Error('idb write aborted'));
    } catch (error) {
      reject(error);
    }
  });
}

async function readLocalSnapshot(db) {
  const snapshot = emptyCollections();

  const plans = await readStore(db, 'workoutPlans');
  for (const plan of plans) {
    if (plan && typeof plan.id === 'string') {
      snapshot.workoutPlans[plan.id] = {
        value: plan,
        updatedAt: recordTimestamp('workoutPlans', plan.id, plan),
      };
    }
  }

  const sessions = await readStore(db, 'workoutSessions');
  for (const session of sessions) {
    if (
      session &&
      typeof session.sessionId === 'string' &&
      (session.status === 'complete' || session.status === 'cancelled')
    ) {
      snapshot.workoutSessions[session.sessionId] = {
        value: session,
        updatedAt: recordTimestamp('workoutSessions', session.sessionId, session),
      };
    }
  }

  const settings = await readStore(db, 'userSettings');
  for (const setting of settings) {
    if (setting && typeof setting.id === 'string') {
      snapshot.userSettings[setting.id] = {
        value: setting,
        updatedAt: recordTimestamp('userSettings', setting.id, setting),
      };
    }
  }

  for (const key of KV_KEYS) {
    try {
      const raw = localStorage.getItem(key);
      if (raw !== null) {
        snapshot.kv[key] = {
          value: raw,
          updatedAt: recordTimestamp('kv', key, raw),
        };
      }
    } catch {
      // ignore localStorage read failures
    }
  }

  return snapshot;
}

async function performSync() {
  if (!(await databaseExists())) {
    return { dbReady: false, appliedRemote: false };
  }
  let db;
  try {
    db = await openExistingDatabase();
  } catch {
    return { dbReady: false, appliedRemote: false };
  }
  try {
    const base = loadBase();
    const local = await readLocalSnapshot(db);
    const outgoing = emptyCollections();

    for (const collection of COLLECTIONS) {
      const localEntries = local[collection];
      const baseEntries = base.collections[collection] || {};
      for (const [key, record] of Object.entries(localEntries)) {
        const valueHash = hashString(stableStringify(record.value));
        const baseEntry = baseEntries[key];
        if (!baseEntry || baseEntry.hash !== valueHash) {
          outgoing[collection][key] = {
            value: record.value,
            updatedAt: record.updatedAt,
            deleted: false,
          };
        }
      }
      for (const key of Object.keys(baseEntries)) {
        if (!(key in localEntries)) {
          outgoing[collection][key] = { value: null, updatedAt: Date.now(), deleted: true };
        }
      }
    }

    const response = await fetch(API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ records: outgoing }),
      cache: 'no-store',
    });
    if (!response.ok) {
      throw new Error(`sync http ${response.status}`);
    }
    const data = await response.json();
    if (!data || data.ok !== true || !data.collections || typeof data.collections !== 'object') {
      throw new Error('sync response invalid');
    }

    let appliedRemote = false;
    const nextBase = emptyBase();

    for (const collection of COLLECTIONS) {
      const serverEntries = data.collections[collection] || {};
      const localEntries = local[collection];
      const puts = [];
      const deletes = [];

      for (const [key, entry] of Object.entries(serverEntries)) {
        if (!entry || typeof entry !== 'object') {
          continue;
        }
        if (entry.deleted) {
          if (key in localEntries) {
            deletes.push(key);
            appliedRemote = true;
          }
          continue;
        }
        const serverValue = entry.value;
        const serverString = stableStringify(serverValue);
        const localRecord = localEntries[key];
        const differs =
          !localRecord || stableStringify(localRecord.value) !== serverString;
        if (differs) {
          if (collection === 'kv') {
            if (typeof serverValue === 'string') {
              try {
                localStorage.setItem(key, serverValue);
              } catch {
                // ignore
              }
            }
          } else {
            puts.push(serverValue);
          }
          appliedRemote = true;
        }
        nextBase.collections[collection][key] = {
          hash: hashString(serverString),
          updatedAt: entry.updatedAt,
        };
      }

      if (collection === 'kv') {
        for (const key of deletes) {
          try {
            localStorage.removeItem(key);
          } catch {
            // ignore
          }
        }
      } else {
        await applyStoreChanges(db, collection, puts, deletes);
      }
    }

    saveBase(nextBase);
    return { dbReady: true, appliedRemote };
  } finally {
    try {
      db.close();
    } catch {
      // ignore
    }
  }
}

function requestReloadIfNeeded(appliedRemote) {
  if (!appliedRemote) {
    try {
      sessionStorage.removeItem(RELOAD_GUARD_KEY);
    } catch {
      // ignore
    }
    return;
  }
  if (location.pathname.includes('/player')) {
    return;
  }
  try {
    if (sessionStorage.getItem(RELOAD_GUARD_KEY) === '1') {
      return;
    }
    sessionStorage.setItem(RELOAD_GUARD_KEY, '1');
  } catch {
    // ignore
  }
  location.reload();
}

function runSyncCycle() {
  if (syncingPromise) {
    return syncingPromise;
  }
  syncingPromise = (async () => {
    try {
      const result = await performSync();
      if (result.dbReady) {
        requestReloadIfNeeded(result.appliedRemote);
      }
    } catch (error) {
      console.warn('TAKT fnOS sync skipped:', error);
    } finally {
      syncingPromise = null;
    }
  })();
  return syncingPromise;
}

function startLoop() {
  if (loopStarted) {
    return;
  }
  loopStarted = true;
  loopTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') {
      void runSyncCycle();
    }
  }, SYNC_INTERVAL_MS);
  window.addEventListener('focus', () => {
    void runSyncCycle();
  });
  window.addEventListener('pageshow', () => {
    void runSyncCycle();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      void runSyncCycle();
    }
  });
  window.addEventListener('pagehide', () => {
    if (loopTimer !== null) {
      window.clearInterval(loopTimer);
      loopTimer = null;
    }
  });
}

export async function beforeAppBoot() {
  const exists = await databaseExists();
  if (!exists) {
    return;
  }
  try {
    await performSync();
    preBootSynced = true;
  } catch (error) {
    console.warn('TAKT fnOS sync pre-boot skipped:', error);
  }
}

export function afterAppBoot() {
  if (!preBootSynced) {
    void runSyncCycle();
  }
  startLoop();
}