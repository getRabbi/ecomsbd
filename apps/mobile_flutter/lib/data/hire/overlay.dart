import 'dart:typed_data';

import 'package:flutter/painting.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import 'work.dart';

/// V6 WP-H3.2 on the phone: Overlay Studio (spec §5). The API sends a kit (title,
/// price, code, QR modules, photo) and the template layouts; the screen paints
/// them with a `CustomPainter` and saves a PNG through `RepaintBoundary.toImage`.
/// The rules match the web's `lib/overlay.ts`.

const overlayAspects = <String>['16:9', '9:16'];
const overlayTextSlots = <String>[
  'title',
  'price',
  'code_line',
  'cta',
  'message',
  'link',
];

/// Modules of white around the QR (the standard's quiet zone).
const qrQuiet = 4;

/// Seconds an overlay format must stay on screen (`formats.yaml`).
const minOnScreen = <String, int>{
  'OVERLAY_LOWER_THIRD': 10,
  'OVERLAY_CORNER': 30,
  'OVERLAY_TOP_BANNER': 10,
  'LIVE_SHOUTOUT': 120,
};

class OverlayKit {
  const OverlayKit(this.json);

  final Json json;

  String get id => json['id'] as String;
  String get title => json['title'] as String? ?? '';
  int? get pricePaisa => (json['price_paisa'] as num?)?.toInt();
  String? get code => json['code'] as String?;
  String get linkText => json['link_text'] as String? ?? '';
  String? get message => json['message'] as String?;
  bool get hasPhoto => json['photo'] == true;
  List<String> get qrRows => <String>[
    for (final row
        in (json['qr'] as Json? ?? const <String, dynamic>{})['rows']
                as List<dynamic>? ??
            const <dynamic>[])
      row as String,
  ];
  List<String> get suggested => <String>[
    for (final code in json['suggested'] as List<dynamic>? ?? const <dynamic>[])
      code as String,
  ];
  List<Json> get templates => <Json>[
    for (final t in json['templates'] as List<dynamic>? ?? const <dynamic>[])
      t as Json,
  ];

  /// Canvas size of an aspect, e.g. 1920×1080.
  Size size(String aspect) {
    final sizes = json['sizes'] as Json? ?? const <String, dynamic>{};
    final pair = sizes[aspect] as List<dynamic>? ?? const <dynamic>[1920, 1080];
    return Size((pair[0] as num).toDouble(), (pair[1] as num).toDouble());
  }
}

/// The words each text slot shows (`tr` fills the EN/BN strings).
Map<String, String> slotTexts(
  OverlayKit kit,
  String Function(String key, [Map<String, Object?>? values]) tr,
  String Function(int paisa) money,
) => <String, String>{
  'title': kit.title,
  'price': kit.pricePaisa != null && kit.pricePaisa! > 0
      ? money(kit.pricePaisa!)
      : '',
  'code_line': kit.code != null
      ? tr('ov.codeLine', <String, Object?>{'code': kit.code})
      : tr('ov.scanLine'),
  'cta': tr('ov.cta'),
  'message': (kit.message ?? '').isNotEmpty
      ? kit.message!
      : tr('ov.defaultMessage'),
  'link': kit.linkText,
};

/// The largest font (down to 60 % of the template's) whose text fits [width].
double fitFont(
  String text,
  double size,
  double width,
  double Function(String text, double px) measure,
) {
  final floor = (size * 0.6).ceilToDouble();
  var px = size;
  while (px > floor && measure(text, px) > width) {
    px -= 2;
  }
  return px < floor ? floor : px;
}

/// Module size and offset of a QR drawn inside a square box of [box] pixels.
({int cell, int offset}) qrGeometry(int box, int modules) {
  final cell = box ~/ (modules + 2 * qrQuiet);
  final used = cell * (modules + 2 * qrQuiet);
  return (cell: cell, offset: (box - used) ~/ 2 + cell * qrQuiet);
}

/// `#RRGGBB` or `#RRGGBBAA` as a colour.
Color hexColour(String hex) {
  final value = hex.replaceFirst('#', '');
  final rgb = int.parse(value.substring(0, 6), radix: 16);
  final alpha = value.length == 8
      ? int.parse(value.substring(6), radix: 16)
      : 255;
  return Color((alpha << 24) | rgb);
}

String pngName(String template, String aspect, String? code) =>
    'ecomsbd-${template.toLowerCase()}-${aspect == '16:9' ? '1920x1080' : '1080x1920'}${code != null ? '-$code' : ''}.png';

class OverlayRepository {
  const OverlayRepository(this._api);

  final ApiClient _api;

  /// Makes (or reads) the kit of a hire; the same words make no new version.
  Future<OverlayKit> kitForHire(
    String hireId, {
    String? title,
    String? message,
  }) async => OverlayKit(
    await _api.post(
      '/overlays',
      body: <String, dynamic>{
        'hire_id': hireId,
        if (title != null) 'title': title,
        if (message != null) 'message': message,
      },
    ),
  );

  Future<Uint8List> photo(String kitId) async =>
      Uint8List.fromList(await _api.getBytes('/overlays/$kitId/photo'));
}

final overlayRepositoryProvider = Provider<OverlayRepository>((ref) {
  return OverlayRepository(ref.watch(apiClientProvider));
});
