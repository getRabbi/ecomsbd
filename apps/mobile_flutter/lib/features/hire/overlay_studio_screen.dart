import 'dart:async';
import 'dart:ui' as ui;

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/overlay.dart';
import '../../data/hire/work.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import 'hire_page.dart';

/// Paints one overlay template at its full canvas size (1920×1080 or 1080×1920).
class OverlayPainter extends CustomPainter {
  OverlayPainter({
    required this.layout,
    required this.canvasSize,
    required this.texts,
    required this.qrRows,
    required this.photo,
    required this.fontFamily,
  });

  final List<Json> layout;
  final Size canvasSize;
  final Map<String, String> texts;
  final List<String> qrRows;
  final ui.Image? photo;
  final String? fontFamily;

  double _num(Json e, String key) => (e[key] as num? ?? 0).toDouble();

  RRect _box(Json e) => RRect.fromRectAndRadius(
    Rect.fromLTWH(_num(e, 'x'), _num(e, 'y'), _num(e, 'w'), _num(e, 'h')),
    Radius.circular(_num(e, 'radius')),
  );

  TextPainter _text(String text, Json e, double px) => TextPainter(
    text: TextSpan(
      text: text,
      style: TextStyle(
        fontSize: px,
        fontWeight: (e['weight'] as num? ?? 400) >= 700
            ? FontWeight.w700
            : FontWeight.w400,
        color: hexColour(e['color'] as String? ?? '#FFFFFF'),
        fontFamily: fontFamily,
      ),
    ),
    textDirection: TextDirection.ltr,
    maxLines: 1,
  )..layout();

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.scale(
      size.width / canvasSize.width,
      size.height / canvasSize.height,
    );
    for (final e in layout) {
      switch (e['type']) {
        case 'rect':
          canvas.drawRRect(
            _box(e),
            Paint()..color = hexColour(e['fill'] as String? ?? '#000000'),
          );
        case 'image':
          final image = photo;
          if (image == null) continue;
          canvas.save();
          canvas.clipRRect(_box(e));
          paintImage(
            canvas: canvas,
            rect: _box(e).outerRect,
            image: image,
            fit: BoxFit.cover,
          );
          canvas.restore();
        case 'text':
          final text = texts[e['slot']] ?? '';
          if (text.isEmpty) continue;
          final width = _num(e, 'w') - 16;
          final px = fitFont(
            text,
            _num(e, 'size'),
            width,
            (value, size) => _text(value, e, size).width,
          );
          final painter = _text(text, e, px);
          final left = switch (e['align']) {
            'center' => _num(e, 'x') + (_num(e, 'w') - painter.width) / 2,
            'right' => _num(e, 'x') + _num(e, 'w') - 8 - painter.width,
            _ => _num(e, 'x') + 8,
          };
          canvas.save();
          canvas.clipRect(_box(e).outerRect);
          painter.paint(
            canvas,
            Offset(left, _num(e, 'y') + (_num(e, 'h') - painter.height) / 2),
          );
          canvas.restore();
        case 'qr':
          final box = _num(e, 'w').toInt();
          canvas.drawRect(_box(e).outerRect, Paint()..color = Colors.white);
          final geometry = qrGeometry(box, qrRows.length);
          final dark = Paint()..color = Colors.black;
          for (var y = 0; y < qrRows.length; y++) {
            for (var x = 0; x < qrRows[y].length; x++) {
              if (qrRows[y][x] != '1') continue;
              canvas.drawRect(
                Rect.fromLTWH(
                  _num(e, 'x') + geometry.offset + x * geometry.cell,
                  _num(e, 'y') + geometry.offset + y * geometry.cell,
                  geometry.cell.toDouble(),
                  geometry.cell.toDouble(),
                ),
                dark,
              );
            }
          }
      }
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(OverlayPainter old) =>
      old.layout != layout ||
      old.texts != texts ||
      old.photo != photo ||
      old.qrRows != qrRows;
}

/// V6 WP-H3.2: Overlay Studio for a hire (spec §5): every template with the
/// product, price, the hire's code and its QR, saved as a transparent PNG at
/// full size, and how to add it in CapCut.
class OverlayStudioScreen extends ConsumerStatefulWidget {
  const OverlayStudioScreen({required this.hireId, this.format, super.key});

  final String hireId;
  final String? format;

  @override
  ConsumerState<OverlayStudioScreen> createState() =>
      _OverlayStudioScreenState();
}

class _OverlayStudioScreenState extends ConsumerState<OverlayStudioScreen> {
  OverlayKit? _kit;
  Object? _error;
  ui.Image? _photo;
  String _aspect = '16:9';
  final _keys = <String, GlobalKey>{};

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    final repo = ref.read(overlayRepositoryProvider);
    try {
      final kit = await repo.kitForHire(widget.hireId);
      if (!mounted) return;
      setState(() => _kit = kit);
      if (kit.hasPhoto) {
        final bytes = await repo.photo(kit.id);
        final codec = await ui.instantiateImageCodec(bytes);
        final frame = await codec.getNextFrame();
        if (mounted) setState(() => _photo = frame.image);
      }
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  Future<void> _save(String code) async {
    final kit = _kit;
    final boundary =
        _keys[code]?.currentContext?.findRenderObject()
            as RenderRepaintBoundary?;
    if (kit == null || boundary == null) return;
    final full = kit.size(_aspect);
    final image = await boundary.toImage(
      pixelRatio: full.width / boundary.size.width,
    );
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    if (data == null) return;
    await FilePicker.saveFile(
      fileName: pngName(code, _aspect, kit.code),
      bytes: data.buffer.asUint8List(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final kit = _kit;
    if (kit == null) {
      return HirePage(
        title: context.tr('ov.title'),
        children: <Widget>[
          if (_error != null)
            GlassCard(child: Text(errorText(_error!)))
          else
            const Center(child: EcomsLogoLoader(size: 72)),
        ],
      );
    }
    final texts = slotTexts(
      kit,
      (key, [values]) => context.tr(key, values),
      taka,
    );
    final size = kit.size(_aspect);
    final templates = <Json>[
      ...kit.templates.where((t) => kit.suggested.contains(t['code'])),
      ...kit.templates.where((t) => !kit.suggested.contains(t['code'])),
    ];
    final seconds = minOnScreen[widget.format] ?? 10;
    final family = Theme.of(context).textTheme.bodyMedium?.fontFamily;
    return HirePage(
      title: context.tr('ov.title'),
      description: context.tr('ov.hint'),
      children: <Widget>[
        Wrap(
          spacing: EcomsbdSpacing.sm,
          children: <Widget>[
            for (final aspect in overlayAspects)
              ChoiceChip(
                key: ValueKey<String>('aspect-$aspect'),
                label: Text(
                  context.tr(aspect == '16:9' ? 'ov.size16' : 'ov.size9'),
                ),
                selected: _aspect == aspect,
                onSelected: (_) => setState(() => _aspect = aspect),
              ),
          ],
        ),
        for (final template in templates)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(
                  activeAppLocale == AppLocale.bn
                      ? template['name_bn'] as String
                      : template['name_en'] as String,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                if (kit.suggested.contains(template['code']) &&
                    kit.suggested.length < kit.templates.length)
                  Text(
                    context.tr('ov.suggested'),
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                const SizedBox(height: EcomsbdSpacing.sm),
                Center(
                  child: SizedBox(
                    width: _aspect == '16:9' ? 300 : 140,
                    child: AspectRatio(
                      aspectRatio: size.width / size.height,
                      child: ColoredBox(
                        color: const Color(0xFFD1D5DB),
                        child: RepaintBoundary(
                          key: _keys.putIfAbsent(
                            '${template['code']}',
                            GlobalKey.new,
                          ),
                          child: CustomPaint(
                            painter: OverlayPainter(
                              layout: <Json>[
                                for (final e
                                    in (template['layouts'] as Json)[_aspect]
                                            as List<dynamic>? ??
                                        const <dynamic>[])
                                  e as Json,
                              ],
                              canvasSize: size,
                              texts: texts,
                              qrRows: kit.qrRows,
                              photo: _photo,
                              fontFamily: family,
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: EcomsbdSpacing.sm),
                FilledButton(
                  key: ValueKey<String>('save-${template['code']}'),
                  onPressed: () => unawaited(_save('${template['code']}')),
                  child: Text(context.tr('ov.download')),
                ),
              ],
            ),
          ),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                context.tr('ov.guideTitle'),
                style: Theme.of(context).textTheme.titleMedium,
              ),
              for (final step in <String>[
                'ov.guide1',
                'ov.guide2',
                'ov.guide3',
                'ov.guide4',
                'ov.guide5',
              ])
                Padding(
                  padding: const EdgeInsets.only(top: EcomsbdSpacing.xs),
                  child: Text(
                    context.tr(step, <String, Object?>{'seconds': seconds}),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}
