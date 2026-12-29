import { ApiError } from './api';

const MAX_PHOTO_BYTES = 1_000_000;

const encode = (canvas: HTMLCanvasElement, type: string, quality?: number) =>
  new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, quality));

/**
 * The photo drawn again to fit `width` × `height`, at most 1 MB: only the picture goes along,
 * no place or camera data of the phone. `null`: not a photo we can read.
 */
async function redraw(file: File, width: number, height: number, keepClear = false): Promise<Blob | null> {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type)) return null;
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, width / bitmap.width, height / bitmap.height);
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const paint = canvas.getContext('2d');
    if (!paint) return null;
    paint.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    if (keepClear && file.type !== 'image/jpeg') {
      // A logo keeps its see-through parts while it fits.
      const png = await encode(canvas, 'image/png');
      if (png && png.size <= MAX_PHOTO_BYTES) return png;
    }
    // See-through parts would turn black in a JPEG: white goes behind them.
    paint.globalCompositeOperation = 'destination-over';
    paint.fillStyle = '#fff';
    paint.fillRect(0, 0, canvas.width, canvas.height);
    for (const quality of [0.85, 0.7, 0.55, 0.4]) {
      const jpeg = await encode(canvas, 'image/jpeg', quality);
      if (jpeg && jpeg.size <= MAX_PHOTO_BYTES) return jpeg;
    }
  } catch {
    return null;
  }
  return null;
}

/** A photo of a listing, a creator or a shop, drawn again at ≤ 1600 px. */
export async function shrinkPhoto(file: File): Promise<File | null> {
  const made = await redraw(file, 1600, 1600, true);
  if (!made) return null;
  const name = file.name.replace(/\.\w+$/, '');
  return new File([made], `${name}.${made.type === 'image/png' ? 'png' : 'jpg'}`, { type: made.type });
}

/** The form a photo is sent in. `refused`: the words for a file that cannot be drawn. */
export async function photoForm(file: File, refused: string): Promise<FormData> {
  const ready = await shrinkPhoto(file);
  if (!ready) throw new ApiError(422, 'VALIDATION_FAILED', refused);
  const form = new FormData();
  form.append('image', ready);
  return form;
}

/** A photo for a Today card, to fit 1080 × 1920. */
export async function todayPhoto(file: File): Promise<File | null> {
  const made = await redraw(file, 1080, 1920);
  return made && new File([made], 'today.jpg', { type: 'image/jpeg' });
}
