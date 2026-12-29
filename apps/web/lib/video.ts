import { api } from './api';

/** What the API takes: MP4 with H.264, up to so many bytes and seconds. */
export type VideoLimits = { bytes: number; seconds: number };
/** One video per listing. */
export const LISTING_VIDEO: VideoLimits = { bytes: 30_000_000, seconds: 60 };
/** One intro video per creator. */
export const INTRO_VIDEO: VideoLimits = { bytes: 60_000_000, seconds: 60 };

export type VideoProblem = 'type' | 'size' | 'length' | 'upload';

type Bytes = Pick<Blob, 'size' | 'slice'>;
/** The most of an index that is read; a minute of video has far less. */
const MAX_INDEX = 4_000_000;

/** Where the index (`moov`) of an MP4 is, and how many bytes before its content. */
async function findIndex(file: Bytes): Promise<{ at: number; size: number; head: number } | null> {
  let at = 0;
  for (let i = 0; i < 32 && at + 8 <= file.size; i += 1) {
    const head = new DataView(await file.slice(at, at + 16).arrayBuffer());
    if (head.byteLength < 8) return null;
    let size = head.getUint32(0);
    const kind = String.fromCharCode(...[4, 5, 6, 7].map((n) => head.getUint8(n)));
    if (at === 0 && kind !== 'ftyp') return null;
    const long = size === 1 && head.byteLength >= 16;
    if (long) size = Number(head.getBigUint64(8));
    if (size === 0) size = file.size - at;
    if (size < 8) return null;
    if (kind === 'moov') return { at, size: Math.min(size, file.size - at), head: long ? 16 : 8 };
    at += size;
  }
  return null;
}

/**
 * The codec of the pictures in an MP4, from its index: so a file that would be refused is
 * said so before 30 MB go over a phone's connection. `null`: not an MP4.
 */
export async function mp4Codec(file: Bytes): Promise<string | null> {
  const index = await findIndex(file);
  if (!index) return null;
  const text = new TextDecoder('latin1').decode(await file.slice(index.at, index.at + Math.min(index.size, MAX_INDEX)).arrayBuffer());
  return /avc1|avc3|hvc1|hev1|av01|vp09|mp4v|dvh1/.exec(text)?.[0] ?? null;
}

/**
 * The video without what a phone writes beside the pictures, such as where it was filmed:
 * each `udta` and `meta` box of the film and of its tracks becomes an empty `free` box of
 * the same size. Nothing moves, so the video plays as before. The API refuses an intro
 * video that still has one of these boxes.
 */
export async function withoutPlace(file: Blob): Promise<Blob> {
  const index = await findIndex(file);
  // The API reads no longer index than this one either, and refuses the file.
  if (!index || index.size > MAX_INDEX) return file;
  const bytes = new Uint8Array(await file.slice(index.at, index.at + index.size).arrayBuffer());
  blank(bytes, index.head, bytes.length, true);
  return new Blob([file.slice(0, index.at), bytes, file.slice(index.at + index.size)], { type: file.type });
}

function blank(bytes: Uint8Array, from: number, end: number, film: boolean): void {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  for (let at = from; at + 8 <= end; ) {
    let size = view.getUint32(at);
    let head = 8;
    if (size === 1 && at + 16 <= end) {
      size = Number(view.getBigUint64(at + 8));
      head = 16;
    }
    if (size === 0) size = end - at;
    if (size < head || at + size > end) return;
    const kind = String.fromCharCode(...bytes.subarray(at + 4, at + 8));
    if (kind === 'udta' || kind === 'meta') {
      bytes.set([0x66, 0x72, 0x65, 0x65], at + 4); // `free`
      bytes.fill(0, at + head, at + size);
    } else if (film && kind === 'trak') blank(bytes, at + head, at + size, false);
    at += size;
  }
}

/** What is wrong with a picked file, or `null`. */
export async function videoProblem(file: File, limits: VideoLimits): Promise<VideoProblem | null> {
  if (file.type !== 'video/mp4') return 'type';
  if (file.size > limits.bytes) return 'size';
  const codec = await mp4Codec(file);
  if (codec !== 'avc1' && codec !== 'avc3') return 'type';
  const seconds = await lengthOf(file);
  return seconds !== null && seconds > limits.seconds + 0.5 ? 'length' : null;
}

/** The browser's reading of the length; `null` when it cannot tell (the API decides then). */
function lengthOf(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const video = document.createElement('video');
    const done = (seconds: number | null) => {
      URL.revokeObjectURL(url);
      resolve(seconds);
    };
    video.preload = 'metadata';
    video.onloadedmetadata = () => done(Number.isFinite(video.duration) ? video.duration : null);
    video.onerror = () => done(null);
    video.src = url;
  });
}

/** Send the file straight to storage, then have the API at `path` check it and show it. */
export async function sendVideo<T>(path: string, picked: File, onProgress: (percent: number) => void): Promise<T> {
  const file = await withoutPlace(picked);
  const start = await api.post<{ upload_id: string; url: string; headers: Record<string, string> }>(path, {
    size: file.size,
    content_type: file.type,
  });
  await new Promise<void>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('PUT', start.url);
    for (const [name, value] of Object.entries(start.headers)) request.setRequestHeader(name, value);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    request.onload = () => (request.status >= 200 && request.status < 300 ? resolve() : reject(new VideoUploadError()));
    request.onerror = () => reject(new VideoUploadError());
    request.send(file);
  });
  return api.post<T>(`${path}/confirm`, { upload_id: start.upload_id });
}

/** The file did not reach storage: whatever it belongs to is saved, only the video is missing. */
export class VideoUploadError extends Error {}
