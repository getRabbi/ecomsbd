import 'package:flutter/material.dart';

import '../../data/hire/placements.dart';
import '../../design/components/placement_frame.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';

const _platformNames = <String, String>{
  'youtube': 'YouTube',
  'facebook_page': 'Facebook Page',
  'facebook_profile': 'Facebook',
  'instagram': 'Instagram',
  'tiktok': 'TikTok',
};

/// Fees program P1: one ad format as the buyer sees it, read only: the wizard's
/// chosen format, a sponsored offer's placement, a hire's. [facts] adds the
/// seconds and platforms (while choosing); [lines] adds lines of its own.
class AdPlacement extends StatelessWidget {
  const AdPlacement({
    required this.format,
    this.position,
    this.facts = false,
    this.lines = const <String>[],
    super.key,
  });

  final String format;
  final String? position;
  final bool facts;
  final List<String> lines;

  @override
  Widget build(BuildContext context) {
    final entry = adFormats[format];
    if (entry == null) return const SizedBox.shrink();
    final caption = EcomsbdType.caption.copyWith(color: EcomsbdColors.muted);
    return Column(
      key: ValueKey<String>('ad-placement-$format'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        PlacementFrame(scene: entry.scene, position: position),
        const SizedBox(height: EcomsbdSpacing.sm),
        Text(
          <String>[
            context.tr('ad.formats.$format'),
            if (position != null) context.tr('ad.positions.$position'),
          ].join(' · '),
          style: EcomsbdType.body.copyWith(fontWeight: FontWeight.w600),
        ),
        Text(context.tr('ad.scenes.${entry.scene}.body'), style: caption),
        if (facts) Text(_facts(context, entry), style: caption),
        for (final line in lines) Text(line, style: EcomsbdType.caption),
      ],
    );
  }

  static String _facts(BuildContext context, AdFormat entry) {
    final seconds = entry.seconds;
    return <String>[
      if (seconds != null)
        context.tr(
          seconds.max == null ? 'ad.secondsMin' : 'ad.secondsRange',
          <String, Object?>{'min': seconds.min, 'max': seconds.max},
        ),
      if (entry.platforms.isEmpty)
        context.tr('ad.anywhere')
      else
        for (final code in entry.platforms) _platformNames[code] ?? code,
    ].join(' · ');
  }
}

/// "Where in the video", for the formats that let the two sides choose.
class AdPositionField extends StatelessWidget {
  const AdPositionField({
    required this.format,
    required this.value,
    required this.onChanged,
    super.key,
  });

  final String format;
  final String? value;
  final ValueChanged<String?> onChanged;

  @override
  Widget build(BuildContext context) {
    final positions = adFormats[format]?.positions ?? const <String>[];
    if (positions.isEmpty) return const SizedBox.shrink();
    return DropdownButtonFormField<String?>(
      key: ValueKey<String>('ad-position-$format'),
      isExpanded: true,
      initialValue: value,
      decoration: InputDecoration(labelText: context.tr('ad.position')),
      items: <DropdownMenuItem<String?>>[
        DropdownMenuItem<String?>(child: Text(context.tr('ad.anyPosition'))),
        for (final position in positions)
          DropdownMenuItem<String?>(
            value: position,
            child: Text(context.tr('ad.positions.$position')),
          ),
      ],
      onChanged: onChanged,
    );
  }
}

/// "Where your ad appears" in the Creators hub: closed until asked for, then
/// every scene as a chip over one frame.
class AdPlacementGuide extends StatefulWidget {
  const AdPlacementGuide({this.open = false, super.key});

  /// Starts open, on a page of its own.
  final bool open;

  @override
  State<AdPlacementGuide> createState() => _AdPlacementGuideState();
}

class _AdPlacementGuideState extends State<AdPlacementGuide> {
  late bool _open = widget.open;
  String _scene = adScenes.first;

  @override
  Widget build(BuildContext context) {
    final caption = EcomsbdType.caption.copyWith(color: EcomsbdColors.muted);
    final entry = adFormats.values.firstWhere((f) => f.scene == _scene);
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Semantics(
            button: true,
            expanded: _open,
            child: GestureDetector(
              key: const ValueKey<String>('ad-guide'),
              behavior: HitTestBehavior.opaque,
              onTap: () => setState(() => _open = !_open),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          context.tr('ad.title'),
                          style: EcomsbdType.body.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        Text(context.tr('ad.lead'), style: caption),
                      ],
                    ),
                  ),
                  Icon(
                    _open ? Icons.expand_less : Icons.expand_more,
                    color: EcomsbdColors.muted,
                  ),
                ],
              ),
            ),
          ),
          if (_open) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.md),
            Wrap(
              spacing: EcomsbdSpacing.sm,
              children: <Widget>[
                for (final scene in adScenes)
                  ChoiceChip(
                    key: ValueKey<String>('ad-scene-$scene'),
                    label: Text(context.tr('ad.scenes.$scene.name')),
                    selected: scene == _scene,
                    showCheckmark: false,
                    onSelected: (_) => setState(() => _scene = scene),
                  ),
              ],
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            PlacementFrame(scene: _scene),
            const SizedBox(height: EcomsbdSpacing.sm),
            Text(
              context.tr('ad.scenes.$_scene.name'),
              style: EcomsbdType.body.copyWith(fontWeight: FontWeight.w600),
            ),
            Text(context.tr('ad.scenes.$_scene.body'), style: caption),
            Text(AdPlacement._facts(context, entry), style: caption),
          ],
        ],
      ),
    );
  }
}
