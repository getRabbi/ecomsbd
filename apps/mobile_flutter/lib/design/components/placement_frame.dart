import 'package:flutter/material.dart';

import '../../core/money.dart';
import '../../l10n/app_strings.dart';
import '../tokens.dart';

/// Fees program P1: one ad placement, drawn flat with a [CustomPainter] (no blur,
/// no images): a 16:9 video, a vertical one, or the shop's own ad, with the
/// seller's part on it. The same scenes and words as the web's `PlacementFrame`.
/// [position] moves a mid-roll segment along the timeline.
class PlacementFrame extends StatelessWidget {
  const PlacementFrame({required this.scene, this.position, super.key});

  final String scene;
  final String? position;

  @override
  Widget build(BuildContext context) => Semantics(
    image: true,
    label: context.tr('ad.scenes.$scene.name'),
    child: ExcludeSemantics(
      child: AspectRatio(
        aspectRatio: 16 / 9,
        child: CustomPaint(
          painter: PlacementPainter(
            scene: scene,
            position: position,
            word: (key) => context.tr('ad.frame.$key'),
            price: const Money(185000).format(),
            language: Localizations.localeOf(context).languageCode,
          ),
        ),
      ),
    ),
  );
}

/// Draws on a 320×180 board scaled to the widget, so type and shapes keep their
/// proportions at every width.
class PlacementPainter extends CustomPainter {
  const PlacementPainter({
    required this.scene,
    required this.word,
    required this.price,
    required this.language,
    this.position,
  });

  final String scene;
  final String? position;
  final String Function(String key) word;
  final String price;

  /// The language [word] answers in: a change repaints.
  final String language;

  static const _ink = Color(0xFF0B1220);
  static const _grey = Color(0xFF5B6673);
  static const _gold = Color(0xFFE9C46A);
  static const _green = Color(0xFF2F8F7F);
  static const _player = <String>{
    'midroll',
    'dedicated',
    'lowerThird',
    'corner',
    'topBanner',
    'endCard',
    'giveaway',
  };

  /// Where the segment starts, as a share of the video.
  double get _start => switch (position) {
    'FIRST_THIRD' => 0.12,
    'MIDDLE' => 0.45,
    'END' => 0.84,
    _ => 0.27,
  };

  bool get _vertical => scene == 'short' || scene == 'story';

  @override
  void paint(Canvas canvas, Size size) {
    canvas
      ..save()
      ..scale(size.width / 320, size.height / 180);
    final frame = _vertical
        ? const Rect.fromLTWH(109, 0, 102, 180)
        : const Rect.fromLTWH(0, 0, 320, 180);
    canvas
      ..clipRRect(RRect.fromRectAndRadius(frame, const Radius.circular(12)))
      ..drawRect(
        frame,
        Paint()
          ..shader = const LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: <Color>[Color(0xFF233446), Color(0xFF101A25)],
          ).createShader(frame),
      );
    if (scene != 'ugc' && scene != 'bundle') _stage(canvas, frame);
    if (_player.contains(scene)) _chrome(canvas);
    _overlay(canvas, frame);
    canvas.restore();
  }

  /// The creator at a table, with the product beside them.
  void _stage(Canvas canvas, Rect f) {
    final w = f.width;
    final x = f.left;
    _box(canvas, Rect.fromLTWH(x, 137, w, 43), const Color(0xFF2F251E));
    final body = Paint()..color = const Color(0xFF31455A);
    final left = x + w * (_vertical ? 0.16 : 0.21);
    final wide = w * (_vertical ? 0.62 : 0.29);
    canvas
      ..drawRRect(
        RRect.fromRectAndCorners(
          Rect.fromLTWH(left, 90, wide, 47),
          topLeft: const Radius.circular(40),
          topRight: const Radius.circular(40),
        ),
        body,
      )
      ..drawCircle(
        Offset(left + wide / 2, 74),
        _vertical ? 13 : 17,
        Paint()..color = const Color(0xFF3B4D61),
      );
    final stack = x + w * (_vertical ? 0.64 : 0.63);
    final fold = w * (_vertical ? 0.3 : 0.2);
    for (final (i, color) in const <Color>[
      _gold,
      _green,
      Color(0xFFC8553D),
    ].indexed) {
      _box(
        canvas,
        Rect.fromLTWH(stack, 110 + i * 9, fold, 8),
        color,
        radius: 2,
      );
    }
  }

  /// The player's title row and timeline.
  void _chrome(Canvas canvas) {
    canvas.drawCircle(const Offset(18, 17), 8, Paint()..color = _gold);
    _text(
      canvas,
      '${word('title')} · ${word('channel')}',
      const Rect.fromLTWH(32, 9, 276, 16),
      size: 10,
    );
    const track = Rect.fromLTWH(12, 164, 296, 3);
    final at = track.left + track.width * _start;
    final head = at + track.width * 0.04;
    _box(canvas, track, const Color(0x47FFFFFF), radius: 2);
    if (scene == 'dedicated') {
      _box(canvas, track.inflate(1), EcomsbdColors.orange, radius: 2);
    }
    _box(
      canvas,
      Rect.fromLTRB(track.left, track.top, head, track.bottom),
      Colors.white,
      radius: 2,
    );
    if (scene == 'midroll') {
      _box(
        canvas,
        Rect.fromLTWH(at, track.top - 1, track.width * 0.11, 5),
        EcomsbdColors.orange,
        radius: 2,
      );
      final label = _painter(word('segment'), 9.5, _ink, 130, bold: true);
      final wide = label.width + 12;
      final left = at + wide > track.right ? track.right - wide : at;
      _box(
        canvas,
        Rect.fromLTWH(left, 142, wide, 16),
        EcomsbdColors.orange,
        radius: 5,
      );
      label.paint(canvas, Offset(left + 6, 150 - label.height / 2));
    }
    canvas.drawCircle(
      Offset(head, track.center.dy),
      5,
      Paint()..color = Colors.white,
    );
  }

  void _overlay(Canvas canvas, Rect f) {
    switch (scene) {
      case 'midroll' || 'dedicated':
        if (scene == 'dedicated') {
          _product(canvas, const Rect.fromLTWH(184, 58, 96, 79));
        }
        _chip(
          canvas,
          '${word('sponsored')} · ${word('shop')}',
          const Offset(12, 32),
        );
      case 'lowerThird':
        _box(
          canvas,
          const Rect.fromLTWH(12, 112, 190, 38),
          const Color(0xDB07111E),
          radius: 6,
        );
        _box(canvas, const Rect.fromLTWH(12, 112, 4, 38), EcomsbdColors.orange);
        _text(
          canvas,
          word('shop'),
          const Rect.fromLTWH(24, 115, 172, 16),
          size: 11.5,
          bold: true,
        );
        _text(
          canvas,
          word('offer'),
          const Rect.fromLTWH(24, 131, 172, 15),
          size: 9.5,
        );
      case 'corner':
        _box(
          canvas,
          const Rect.fromLTWH(192, 34, 118, 40),
          const Color(0xF2FFFFFF),
          radius: 8,
        );
        _qr(canvas, const Offset(198, 40));
        _text(
          canvas,
          word('shop'),
          const Rect.fromLTWH(232, 38, 72, 32),
          size: 10,
          color: _ink,
          bold: true,
          middle: true,
        );
      case 'topBanner':
        _box(canvas, const Rect.fromLTWH(0, 0, 320, 30), EcomsbdColors.orange);
        _text(
          canvas,
          '${word('shop')} · ${word('offer')}',
          const Rect.fromLTWH(8, 0, 304, 30),
          size: 10.5,
          color: _ink,
          bold: true,
          middle: true,
          center: true,
        );
      case 'endCard':
        _endCard(canvas, word('shop'), price, word('order'));
      case 'giveaway':
        _endCard(canvas, word('win'), word('shop'), word('sponsored'));
      case 'short':
        for (var i = 0; i < 3; i += 1) {
          canvas.drawCircle(
            Offset(f.right - 14, 62 + i * 20),
            7,
            Paint()..color = const Color(0x3DFFFFFF),
          );
        }
        _box(
          canvas,
          Rect.fromLTRB(f.left, 112, f.right, 180),
          const Color(0x99000000),
        );
        _text(
          canvas,
          word('channel'),
          Rect.fromLTWH(f.left + 8, 115, 86, 13),
          size: 9,
          bold: true,
        );
        _text(
          canvas,
          word('caption'),
          Rect.fromLTWH(f.left + 8, 128, 86, 26),
          size: 8,
          lines: 2,
        );
        _button(canvas, word('order'), Offset(f.left + 8, 158), 86);
      case 'pinned':
        _box(canvas, const Rect.fromLTWH(150, 0, 170, 180), Colors.white);
        _box(
          canvas,
          const Rect.fromLTWH(160, 12, 150, 74),
          const Color(0xFFFFF1EC),
          radius: 6,
        );
        _box(canvas, const Rect.fromLTWH(160, 12, 3, 74), EcomsbdColors.orange);
        _text(
          canvas,
          word('pinned'),
          const Rect.fromLTWH(170, 16, 134, 14),
          size: 9,
          color: _grey,
        );
        _text(
          canvas,
          word('offer'),
          const Rect.fromLTWH(170, 31, 134, 28),
          size: 9.5,
          color: _ink,
          bold: true,
          lines: 2,
        );
        _button(
          canvas,
          'ecomsbd.com/go/${word('code')}',
          const Offset(170, 64),
          134,
          size: 8,
        );
        for (final y in const <double>[104, 130, 156]) {
          canvas.drawCircle(
            Offset(170, y),
            8,
            Paint()..color = const Color(0xFFDDE3EA),
          );
          _box(
            canvas,
            Rect.fromLTWH(186, y - 3, 110, 6),
            const Color(0xFFE8EDF2),
            radius: 3,
          );
        }
      case 'story':
        for (var i = 0; i < 4; i += 1) {
          _box(
            canvas,
            Rect.fromLTWH(f.left + 8 + i * 22, 8, 19, 2.5),
            i < 2 ? Colors.white : const Color(0x59FFFFFF),
            radius: 2,
          );
        }
        _text(
          canvas,
          word('channel'),
          Rect.fromLTWH(f.left + 8, 14, 86, 14),
          size: 9,
          bold: true,
        );
        _box(
          canvas,
          Rect.fromLTWH(f.left + 8, 110, 86, 44),
          Colors.white,
          radius: 8,
        );
        _text(
          canvas,
          word('shop'),
          Rect.fromLTWH(f.left + 12, 113, 78, 16),
          size: 10,
          color: _ink,
          bold: true,
          center: true,
        );
        _button(
          canvas,
          word('order'),
          Offset(f.left + 14, 131),
          74,
          centerIn: 74,
        );
      case 'live':
        _chip(
          canvas,
          word('live'),
          const Offset(12, 12),
          fill: const Color(0xFFD92D20),
        );
        _chip(canvas, word('ask'), const Offset(12, 122));
        _chip(canvas, word('answer'), const Offset(12, 146));
        _box(
          canvas,
          const Rect.fromLTWH(186, 120, 124, 48),
          Colors.white,
          radius: 10,
        );
        _product(canvas, const Rect.fromLTWH(193, 127, 34, 34));
        _text(
          canvas,
          word('shop'),
          const Rect.fromLTWH(234, 126, 72, 16),
          size: 10,
          color: _ink,
          bold: true,
        );
        _text(
          canvas,
          price,
          const Rect.fromLTWH(234, 143, 72, 16),
          size: 10,
          color: _ink,
        );
      case 'ugc':
        const card = Rect.fromLTWH(70, 12, 180, 156);
        _box(canvas, card, Colors.white, radius: 10);
        _text(
          canvas,
          word('shop'),
          const Rect.fromLTWH(80, 17, 90, 18),
          size: 10.5,
          color: _ink,
          bold: true,
          middle: true,
        );
        _text(
          canvas,
          word('sponsored'),
          const Rect.fromLTWH(172, 17, 70, 18),
          size: 8.5,
          color: _grey,
          middle: true,
          end: true,
        );
        _product(canvas, const Rect.fromLTWH(70, 40, 180, 92), radius: 0);
        _text(
          canvas,
          price,
          const Rect.fromLTWH(80, 138, 70, 24),
          size: 10.5,
          color: _ink,
          middle: true,
        );
        _button(
          canvas,
          word('order'),
          const Offset(158, 141),
          84,
          fill: _ink,
          ink: Colors.white,
          centerIn: 84,
        );
      case 'bundle':
        _piece(canvas, const Rect.fromLTWH(16, 46, 132, 74), word('video'));
        _piece(canvas, const Rect.fromLTWH(162, 24, 64, 114), word('reel'));
        _piece(canvas, const Rect.fromLTWH(240, 24, 64, 114), word('story'));
    }
  }

  void _piece(Canvas canvas, Rect at, String name) {
    _product(canvas, at);
    _text(
      canvas,
      name,
      Rect.fromLTWH(at.left - 6, at.bottom + 4, at.width + 12, 16),
      size: 10,
      bold: true,
      center: true,
    );
  }

  void _endCard(Canvas canvas, String title, String line, String button) {
    _box(canvas, const Rect.fromLTWH(0, 0, 320, 180), const Color(0xC707111E));
    _box(
      canvas,
      const Rect.fromLTWH(56, 46, 208, 86),
      Colors.white,
      radius: 12,
    );
    _product(canvas, const Rect.fromLTWH(68, 60, 58, 58));
    _text(
      canvas,
      title,
      const Rect.fromLTWH(138, 54, 120, 18),
      size: 11,
      color: _ink,
      bold: true,
    );
    _text(
      canvas,
      line,
      const Rect.fromLTWH(138, 73, 120, 17),
      size: 10.5,
      color: _ink,
    );
    _button(canvas, button, const Offset(138, 98), 118);
  }

  /// The product: two folded colours, the same cloth in every scene.
  void _product(Canvas canvas, Rect at, {double radius = 7}) {
    canvas
      ..save()
      ..clipRRect(RRect.fromRectAndRadius(at, Radius.circular(radius)))
      ..drawRect(at, Paint()..color = _green)
      ..drawPath(
        Path()
          ..moveTo(at.right, at.top + at.height * 0.1)
          ..lineTo(at.right, at.bottom)
          ..lineTo(at.left + at.width * 0.2, at.bottom)
          ..close(),
        Paint()..color = _gold,
      )
      ..restore();
  }

  void _qr(Canvas canvas, Offset at) {
    const rows = <String>[
      '1110111',
      '1010101',
      '1110111',
      '0001000',
      '1110101',
      '1010011',
      '1110110',
    ];
    final ink = Paint()
      ..color = _ink
      ..isAntiAlias = false;
    for (final (y, row) in rows.indexed) {
      for (var x = 0; x < row.length; x += 1) {
        if (row[x] == '1') {
          canvas.drawRect(
            Rect.fromLTWH(at.dx + x * 4, at.dy + y * 4, 4, 4),
            ink,
          );
        }
      }
    }
  }

  void _box(Canvas canvas, Rect at, Color color, {double radius = 0}) =>
      canvas.drawRRect(
        RRect.fromRectAndRadius(at, Radius.circular(radius)),
        Paint()..color = color,
      );

  void _chip(
    Canvas canvas,
    String text,
    Offset at, {
    Color fill = const Color(0xB307111E),
  }) {
    final label = _painter(text, 9.5, Colors.white, 160, bold: true);
    _box(
      canvas,
      Rect.fromLTWH(at.dx, at.dy, label.width + 14, 18),
      fill,
      radius: 6,
    );
    label.paint(canvas, Offset(at.dx + 7, at.dy + 9 - label.height / 2));
  }

  void _button(
    Canvas canvas,
    String text,
    Offset at,
    double max, {
    Color fill = EcomsbdColors.orange,
    Color ink = _ink,
    double? centerIn,
    double size = 9,
  }) {
    final label = _painter(text, size, ink, max - 12, bold: true);
    final wide = label.width + 12;
    final left = centerIn == null ? at.dx : at.dx + (centerIn - wide) / 2;
    _box(canvas, Rect.fromLTWH(left, at.dy, wide, 18), fill, radius: 5);
    label.paint(canvas, Offset(left + 6, at.dy + 9 - label.height / 2));
  }

  TextPainter _painter(
    String text,
    double size,
    Color color,
    double width, {
    bool bold = false,
    int lines = 1,
  }) => TextPainter(
    text: TextSpan(
      text: text,
      style: TextStyle(
        fontFamily: EcomsbdType.family,
        fontFamilyFallback: EcomsbdType.fallback,
        fontSize: size,
        height: 1.25,
        fontWeight: bold ? FontWeight.w700 : FontWeight.w500,
        color: color,
      ),
    ),
    textDirection: TextDirection.ltr,
    maxLines: lines,
    ellipsis: '…',
  )..layout(maxWidth: width);

  void _text(
    Canvas canvas,
    String text,
    Rect at, {
    required double size,
    Color color = Colors.white,
    bool bold = false,
    int lines = 1,
    bool middle = false,
    bool center = false,
    bool end = false,
  }) {
    final label = _painter(
      text,
      size,
      color,
      at.width,
      bold: bold,
      lines: lines,
    );
    final gap = at.width - label.width;
    label.paint(
      canvas,
      Offset(
        at.left + (center ? gap / 2 : (end ? gap : 0)),
        at.top + (middle ? (at.height - label.height) / 2 : 0),
      ),
    );
  }

  @override
  bool shouldRepaint(PlacementPainter old) =>
      old.scene != scene ||
      old.position != position ||
      old.language != language;
}
