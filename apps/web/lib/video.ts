import { api } from './api';

/** One video per listing (the API checks the same): MP4 with H.264, up to 30 MB and 60 seconds. */
export const MAX_VIDEO_BYTES = 30_000_000;
export const MAX_VIDEO_SECONDS = 60;

export type VideoProblem = 'type' | 'size' | 'length' | 'upload';

type Bytes = Pick<Blob, 'size' | 'slice'>;

/**
 * The codec of the pictures in an MP4, from its index (`moov`): so a file that would be
 * refused is said so before 30 MB go over a phone's connection. `null`: not an MP4.
 */
export async function mp4Codec(file: Bytes): Promise<string | null> {
  let at = 0;
  for (let i = 0; i < 32 && at + 8 <= file.size; i += 1) {
    const head = new DataView(await file.slice(at, at + 16).arrayBuffer());
    let size = head.getUint32(0);
    const kind = String.fromCharCode(...[4, 5, 6, 7].map((n) => head.getUint8(n)));
    if (at === 0 && kind !== 'ftyp') return null;
    if (size === 1 && head.byteLength >= 16) size = Number(head.getBigUint64(8));
    if (size === 0) size = file.size - at;
    if (size < 8) return null;
    if (kind === 'moov') {
      const text = new TextDecoder('latin1').decode(await file.slice(at, at + Math.min(size, 4_000_000)).arrayBuffer());
      return /avc1|avc3|hvc1|hev1|av01|vp09|mp4v|dvh1/.exec(text)?.[0] ?? null;
    }
    at += size;
  }
  return null;
}

/** What is wrong with a picked file, or `null`. */
export async function videoProblem(file: File): Promise<VideoProblem | null> {
  if (file.type !== 'video/mp4') return 'type';
  if (file.size > MAX_VIDEO_BYTES) return 'size';
  const codec = await mp4Codec(file);
  if (codec !== 'avc1' && codec !== 'avc3') return 'type';
  const seconds = await lengthOf(file);
  return seconds !== null && seconds > MAX_VIDEO_SECONDS + 0.5 ? 'length' : null;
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

/** Send the file straight to storage, then have the API check it and show it on the listing. */
export async function sendVideo<T>(listingId: string, file: File, onProgress: (percent: number) => void): Promise<T> {
  const path = `/market/listings/${listingId}/video`;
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

/** The file did not reach storage: the listing is saved, only the video is missing. */
export class VideoUploadError extends Error {}
