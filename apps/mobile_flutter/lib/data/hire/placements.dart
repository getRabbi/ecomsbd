import '../../l10n/placement_strings.dart';

/// Fees program P1 on the phone: every ad format (`backend/app/hires/formats.yaml`)
/// with its drawn scene, platforms, positions, seconds on screen and the share
/// of viewers who see it. The same table and rules as the web's `lib/placements.ts`.
class AdFormat {
  const AdFormat(
    this.scene, {
    this.platforms = const <String>[],
    this.positions = const <String>[],
    this.seconds,
    this.exposure,
  });

  final String scene;
  final List<String> platforms;
  final List<String> positions;
  final ({int min, int? max})? seconds;

  /// `null`: nothing to count (the shop posts it itself).
  final double? exposure;

  /// Per cent of the video's viewers who see it, when it is not all of them.
  int? get exposurePercent {
    final share = exposure;
    return share != null && share < 1 ? (share * 100).round() : null;
  }
}

const adPositions = <String>['FIRST_THIRD', 'MIDDLE', 'END'];

const _overlays = <String>[
  'youtube',
  'facebook_page',
  'instagram',
  'tiktok',
  'facebook_profile',
];

const adFormats = <String, AdFormat>{
  'MIDROLL_SEGMENT': AdFormat(
    'midroll',
    platforms: <String>['youtube', 'facebook_page'],
    positions: adPositions,
    seconds: (min: 20, max: 90),
    exposure: 0.6,
  ),
  'DEDICATED_VIDEO': AdFormat(
    'dedicated',
    platforms: <String>['youtube', 'facebook_page', 'tiktok'],
    exposure: 1,
  ),
  'SHORT_VIDEO': AdFormat(
    'short',
    platforms: <String>['instagram', 'facebook_page', 'youtube', 'tiktok'],
    seconds: (min: 15, max: 90),
    exposure: 1,
  ),
  'OVERLAY_LOWER_THIRD': AdFormat(
    'lowerThird',
    platforms: _overlays,
    seconds: (min: 10, max: null),
    exposure: 0.6,
  ),
  'OVERLAY_CORNER': AdFormat(
    'corner',
    platforms: _overlays,
    seconds: (min: 30, max: null),
    exposure: 0.7,
  ),
  'OVERLAY_TOP_BANNER': AdFormat(
    'topBanner',
    platforms: _overlays,
    seconds: (min: 10, max: null),
    exposure: 0.6,
  ),
  'END_CARD': AdFormat(
    'endCard',
    platforms: _overlays,
    seconds: (min: 5, max: 10),
    exposure: 0.3,
  ),
  'PINNED_LINK': AdFormat(
    'pinned',
    platforms: <String>['youtube', 'facebook_page', 'instagram'],
    exposure: 0.2,
  ),
  'STORY_SET': AdFormat(
    'story',
    platforms: <String>['facebook_page', 'instagram'],
    exposure: 1,
  ),
  'LIVE_SHOUTOUT': AdFormat(
    'live',
    platforms: <String>['facebook_page', 'youtube', 'tiktok'],
    seconds: (min: 120, max: null),
    exposure: 1,
  ),
  'LIVE_SELLING': AdFormat(
    'live',
    platforms: <String>['facebook_page'],
    exposure: 1,
  ),
  'UGC_ASSET': AdFormat('ugc'),
  'GIVEAWAY': AdFormat(
    'giveaway',
    platforms: <String>['facebook_page', 'instagram', 'youtube'],
    exposure: 1,
  ),
  'BUNDLE': AdFormat('bundle', platforms: _overlays, exposure: 1),
};

/// Every scene once, in the order the seller meets them.
const adScenes = <String>[
  'midroll',
  'dedicated',
  'short',
  'lowerThird',
  'corner',
  'topBanner',
  'endCard',
  'pinned',
  'story',
  'live',
  'ugc',
  'giveaway',
  'bundle',
];

typedef AgreedPlacement = ({String format, String? position});

/// The agreed format and position as one readable line of the brief ("Ad placement:
/// Product segment inside a video · Middle"): the API has no field for it, and
/// [readPlacement] draws it back.
String? placementLine(String format, String? position, {required bool bangla}) {
  final entry = adFormats[format];
  if (entry == null) return null;
  final words = bangla ? placementBn : placementEn;
  final spot = entry.positions.contains(position)
      ? ' · ${words['ad.positions.$position']}'
      : '';
  return '${words['ad.line']}: ${words['ad.formats.$format']}$spot';
}

/// The agreed placement in a brief (either language), or `null`.
AgreedPlacement? readPlacement(Iterable<Object?> texts) {
  for (final text in texts.whereType<String>()) {
    for (final raw in text.split('\n')) {
      final line = raw.trim();
      for (final words in <Map<String, String>>[placementEn, placementBn]) {
        final prefix = '${words['ad.line']}: ';
        if (!line.startsWith(prefix)) continue;
        final parts = line.substring(prefix.length).split(' · ');
        for (final MapEntry(key: code, value: entry) in adFormats.entries) {
          if (words['ad.formats.$code'] != parts.first) continue;
          final spot = parts.length > 1 ? parts[1] : null;
          for (final position in entry.positions) {
            if (words['ad.positions.$position'] == spot) {
              return (format: code, position: position);
            }
          }
          return (format: code, position: null);
        }
      }
    }
  }
  return null;
}

/// A hire's placement: its own format, and the position its brief agreed.
AgreedPlacement? hirePlacement(String? format, Object? brief) {
  if (format == null || !adFormats.containsKey(format)) return null;
  final row = brief is Map ? brief : const <String, dynamic>{};
  final messages = row['key_messages'];
  final agreed = readPlacement(<Object?>[
    if (messages is List) ...messages,
    row['instructions'],
  ]);
  return (
    format: format,
    position: agreed?.format == format ? agreed?.position : null,
  );
}

/// The offer's brief with its placement line first.
String withPlacement(
  String brief,
  String format,
  String? position, {
  required bool bangla,
}) {
  final line = placementLine(format, position, bangla: bangla);
  return line == null ? brief.trim() : '$line\n${brief.trim()}';
}
