/**
 * V6 WP-H3.2: Overlay Studio on the web (spec §5). The API sends a kit (title, price,
 * code, QR modules, photo) and the template layouts; this file turns them into a PNG
 * on a canvas (1920×1080 or 1080×1920). Pure helpers are tested in
 * `tests/overlay.test.mjs`; `drawOverlay` only paints what they decide.
 */

export const ASPECTS = ['16:9', '9:16'] as const;
export type Aspect = (typeof ASPECTS)[number];
export const TEXT_SLOTS = ['title', 'price', 'code_line', 'cta', 'message', 'link'] as const;
export type TextSlot = (typeof TEXT_SLOTS)[number];
/** Modules of white around the QR (the standard's quiet zone). */
export const QUIET = 4;

/** Seconds an overlay format must stay on screen (`formats.yaml` min_on_screen_seconds). */
export const MIN_ON_SCREEN: Record<string, number> = {
  OVERLAY_LOWER_THIRD: 10,
  OVERLAY_CORNER: 30,
  OVERLAY_TOP_BANNER: 10,
  LIVE_SHOUTOUT: 120,
};

export interface OverlayElement {
  type: 'rect' | 'image' | 'text' | 'qr';
  x: number;
  y: number;
  w: number;
  h: number;
  fill?: string;
  radius?: number;
  slot?: string;
  size?: number;
  weight?: number;
  color?: string;
  align?: 'left' | 'center' | 'right';
}

export interface OverlayTemplate {
  code: string;
  kind: 'LOWER_THIRD' | 'CORNER' | 'TOP_BANNER' | 'END_CARD';
  formats?: string[];
  name_en: string;
  name_bn: string;
  transparent: boolean;
  layouts: Record<Aspect, OverlayElement[]>;
}

export interface OverlayKit {
  id: string;
  hire_id: string | null;
  contract_id: string | null;
  title: string;
  price_paisa: number | null;
  code: string | null;
  link: string;
  link_text: string;
  message: string | null;
  photo: boolean;
  qr: { version: number; mask: number; rows: string[] };
  sizes: Record<Aspect, [number, number]>;
  templates: OverlayTemplate[];
  suggested: string[];
  version: number;
}

export type Translate = (key: string, values?: Record<string, string | number>) => string;

/** The words each text slot shows, in the person's language. */
export function slotTexts(
  kit: Pick<OverlayKit, 'title' | 'price_paisa' | 'code' | 'link_text' | 'message'>,
  t: Translate,
  money: (paisa: number) => string,
): Record<TextSlot, string> {
  return {
    title: kit.title,
    price: kit.price_paisa ? money(kit.price_paisa) : '',
    code_line: kit.code ? t('ov.codeLine', { code: kit.code }) : t('ov.scanLine'),
    cta: t('ov.cta'),
    message: kit.message || t('ov.defaultMessage'),
    link: kit.link_text,
  };
}

/** The largest font (down to 60 % of the template's) that fits the box width. */
export function fitFont(text: string, size: number, width: number, measure: (text: string, px: number) => number): number {
  const floor = Math.ceil(size * 0.6);
  let px = size;
  while (px > floor && measure(text, px) > width) px -= 2;
  return Math.max(px, floor);
}

/** Module size and offset of a QR drawn inside a square box, with its quiet zone. */
export function qrGeometry(box: number, modules: number): { cell: number; offset: number } {
  const cell = Math.floor(box / (modules + 2 * QUIET));
  const used = cell * (modules + 2 * QUIET);
  return { cell, offset: Math.floor((box - used) / 2) + cell * QUIET };
}

/** `#RRGGBB` or `#RRGGBBAA` as a CSS colour. */
export function cssColour(hex: string): string {
  if (hex.length !== 9) return hex;
  const alpha = parseInt(hex.slice(7, 9), 16) / 255;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
}

/** A file name the person recognises: template, size, code. */
export function pngName(template: string, aspect: Aspect, code: string | null): string {
  return `ecomsbd-${template.toLowerCase()}-${aspect === '16:9' ? '1920x1080' : '1080x1920'}${code ? `-${code}` : ''}.png`;
}

function roundRect(ctx: CanvasRenderingContext2D, e: OverlayElement): void {
  const r = Math.min(e.radius ?? 0, e.w / 2, e.h / 2);
  ctx.beginPath();
  ctx.roundRect(e.x, e.y, e.w, e.h, r);
}

/** Paint one template at full size. `photo` is an already loaded image (or null). */
export function drawOverlay(
  ctx: CanvasRenderingContext2D,
  template: OverlayTemplate,
  aspect: Aspect,
  kit: Pick<OverlayKit, 'qr' | 'sizes'>,
  texts: Record<TextSlot, string>,
  photo: CanvasImageSource | null,
  fontFamily: string,
): void {
  const [width, height] = kit.sizes[aspect];
  ctx.clearRect(0, 0, width, height);
  for (const e of template.layouts[aspect]) {
    if (e.type === 'rect') {
      ctx.fillStyle = cssColour(e.fill ?? '#000000');
      roundRect(ctx, e);
      ctx.fill();
    } else if (e.type === 'image') {
      if (!photo) continue;
      ctx.save();
      roundRect(ctx, e);
      ctx.clip();
      ctx.drawImage(photo, e.x, e.y, e.w, e.h);
      ctx.restore();
    } else if (e.type === 'text') {
      const text = texts[(e.slot ?? 'title') as TextSlot] ?? '';
      if (!text) continue;
      const weight = e.weight ?? 400;
      const measure = (value: string, px: number) => {
        ctx.font = `${weight} ${px}px ${fontFamily}`;
        return ctx.measureText(value).width;
      };
      const px = fitFont(text, e.size ?? 32, e.w - 16, measure);
      ctx.font = `${weight} ${px}px ${fontFamily}`;
      ctx.fillStyle = cssColour(e.color ?? '#FFFFFF');
      ctx.textBaseline = 'middle';
      ctx.textAlign = e.align ?? 'left';
      const x = e.align === 'center' ? e.x + e.w / 2 : e.align === 'right' ? e.x + e.w - 8 : e.x + 8;
      ctx.save();
      ctx.beginPath();
      ctx.rect(e.x, e.y, e.w, e.h);
      ctx.clip();
      ctx.fillText(text, x, e.y + e.h / 2);
      ctx.restore();
    } else if (e.type === 'qr') {
      const rows = kit.qr.rows;
      ctx.fillStyle = '#FFFFFF';
      ctx.fillRect(e.x, e.y, e.w, e.h);
      const { cell, offset } = qrGeometry(e.w, rows.length);
      ctx.fillStyle = '#000000';
      rows.forEach((row, y) => {
        for (let x = 0; x < row.length; x += 1) {
          if (row[x] === '1') ctx.fillRect(e.x + offset + x * cell, e.y + offset + y * cell, cell, cell);
        }
      });
    }
  }
}

// -------------------------------------------------------------- strings ---

export const ovEn = {
  'ov.title': 'Overlay Studio',
  'ov.none': 'Pick a hire or a deal first',
  'ov.noneHint': 'Overlays are made for one hire or deal: open it and press Make overlays.',
  'ov.goHires': 'Go to hires',
  'ov.hint': 'Ready-made overlays with the product, price, code and a QR to your link. Download a PNG and add it in your video editor.',
  'ov.open': 'Make overlays',
  'ov.suggested': 'Fits this job',
  'ov.size16': 'Landscape 1920×1080',
  'ov.size9': 'Vertical 1080×1920',
  'ov.overlayTitle': 'Words on the overlay',
  'ov.message': 'Banner line',
  'ov.save': 'Save the words',
  'ov.download': 'Download PNG',
  'ov.codeLine': 'Code {code}',
  'ov.scanLine': 'Scan to order',
  'ov.cta': 'Scan to order',
  'ov.defaultMessage': 'Order now — use the code',
  'ov.noCode': 'The link and code come when the money is secured.',
  'ov.guideTitle': 'How to add it in CapCut',
  'ov.guide1': 'Open your video in CapCut and move to where the overlay should start.',
  'ov.guide2': 'Tap Overlay → Add overlay and pick the PNG from your photos.',
  'ov.guide3': 'Pinch to stretch it over the whole frame: the empty parts are see-through.',
  'ov.guide4': 'Drag its end so it stays on screen at least {seconds} seconds.',
  'ov.guide5': 'Export, then enter its start and end times in the draft.',
  'ov.minSeconds': 'This job needs it on screen for at least {seconds} seconds.',
};

export const ovBn: typeof ovEn = {
  'ov.title': 'ওভারলে স্টুডিও',
  'ov.none': 'আগে একটি হায়ার বা ডিল বাছুন',
  'ov.noneHint': 'ওভারলে একটি হায়ার বা ডিলের জন্য বানানো হয়: সেটি খুলে ওভারলে বানান চাপুন।',
  'ov.goHires': 'হায়ারে যান',
  'ov.hint': 'প্রোডাক্ট, দাম, কোড আর আপনার লিংকের QR সহ তৈরি ওভারলে। PNG নামিয়ে ভিডিও এডিটরে বসান।',
  'ov.open': 'ওভারলে বানান',
  'ov.suggested': 'এই কাজের জন্য মানানসই',
  'ov.size16': 'আড়াআড়ি ১৯২০×১০৮০',
  'ov.size9': 'খাড়া ১০৮০×১৯২০',
  'ov.overlayTitle': 'ওভারলের লেখা',
  'ov.message': 'ব্যানারের লাইন',
  'ov.save': 'লেখা সেভ করুন',
  'ov.download': 'PNG নামান',
  'ov.codeLine': 'কোড {code}',
  'ov.scanLine': 'স্ক্যান করে অর্ডার করুন',
  'ov.cta': 'স্ক্যান করে অর্ডার করুন',
  'ov.defaultMessage': 'এখনই অর্ডার করুন — কোড দিন',
  'ov.noCode': 'টাকা নিশ্চিত হলে লিংক ও কোড আসবে।',
  'ov.guideTitle': 'CapCut-এ কীভাবে বসাবেন',
  'ov.guide1': 'CapCut-এ ভিডিও খুলে যেখান থেকে ওভারলে শুরু হবে সেখানে যান।',
  'ov.guide2': 'Overlay → Add overlay চেপে ফটো থেকে PNG বেছে নিন।',
  'ov.guide3': 'দুই আঙুলে টেনে পুরো ফ্রেম জুড়ে বসান: ফাঁকা অংশ স্বচ্ছ থাকবে।',
  'ov.guide4': 'শেষ প্রান্ত টেনে অন্তত {seconds} সেকেন্ড স্ক্রিনে রাখুন।',
  'ov.guide5': 'এক্সপোর্ট করে ড্রাফটে ওভারলের শুরু ও শেষের সময় লিখে দিন।',
  'ov.minSeconds': 'এই কাজে অন্তত {seconds} সেকেন্ড স্ক্রিনে রাখতে হবে।',
};
