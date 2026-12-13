import 'dart:ui';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'tokens.dart';

/// How much visual effect this device can afford.
///
/// `BackdropFilter` is the single most expensive widget in this design: each
/// one forces a saveLayer and re-blurs everything behind it, every frame. On a
/// mid-range Bangladeshi Android device a screen with a dozen frosted cards
/// drops frames badly, and master spec section 53 requires the app to stay
/// usable on exactly those devices.
///
/// [EffectsMode.reduced] therefore keeps the *appearance* — same colours, same
/// borders, same shadows — and replaces the live blur with a slightly more
/// opaque fill. Side by side the difference is barely visible; in a frame
/// profile it is the difference between smooth and stuttering.
enum EffectsMode {
  /// Live `BackdropFilter` blur.
  full,

  /// Performant semi-transparent fallback.
  reduced,
}

/// The active effects mode.
///
/// Defaults to [EffectsMode.full] and is lowered at startup by the device-tier
/// probe (see `core/device/device_tier.dart`). Overridable so the setting can
/// be exposed to the seller and pinned in widget tests.
final effectsModeProvider = StateProvider<EffectsMode>(
  (ref) => EffectsMode.full,
);

/// G3: the effects mode for a device: reduced on a low-end phone or when the
/// seller turned "Kom effect" on, full otherwise.
EffectsMode effectsModeFor({required bool lowEnd, required bool kom}) =>
    lowEnd || kom ? EffectsMode.reduced : EffectsMode.full;

/// G3 device tier: under 4096 MB of RAM, a low-RAM device, or Android 9 and
/// older gets the reduced look. (It used to switch only on Android ≤ 9 or the
/// `ram.low` feature, so most 2–3 GB phones on Android 11–13 got full blur.)
bool isLowEndDevice({
  required int sdkInt,
  required int physicalRamMb,
  required bool lowRamDevice,
}) =>
    sdkInt <= 28 || lowRamDevice || (physicalRamMb > 0 && physicalRamMb < 4096);

/// G3: an optional tint for primary buttons and pills, as the web's
/// `--brand` and ink (`tones.ts`).
enum GlassTone { brand, ink }

/// A frosted surface: the base of every card, pill and sheet in the app.
///
/// Never construct a blurred container directly — routing all of them through
/// this widget is what makes the low-end fallback a single switch rather than a
/// sweep through every screen.
class GlassSurface extends ConsumerWidget {
  const GlassSurface({
    required this.child,
    super.key,
    this.fill = EcomsbdColors.glass,
    this.borderRadius = EcomsbdRadii.cardLarge,
    this.borderColor = EcomsbdColors.whiteStroke,
    this.borderWidth = 1,
    this.shadows = EcomsbdShadows.soft,
    this.blurSigma = 20,
    this.saturation = 1.55,
    this.padding,
    this.margin,
    this.clipBehavior = Clip.antiAlias,
    this.tone,
    this.rim = true,
    this.sheen = true,
  });

  /// G3: brand or ink tint; replaces [fill] when set.
  final GlassTone? tone;

  /// G3: the 1 px rim light and the top sheen. They cost no blur, so they
  /// show in both modes.
  final bool rim;
  final bool sheen;

  final Widget child;
  final Color fill;
  final BorderRadius borderRadius;
  final Color? borderColor;
  final double borderWidth;
  final List<BoxShadow> shadows;
  final double blurSigma;

  /// Kept for parity with the prototype's `saturate(155%)`. Applied only in
  /// [EffectsMode.full]; the reduced path compensates with opacity instead.
  final double saturation;

  final EdgeInsetsGeometry? padding;
  final EdgeInsetsGeometry? margin;
  final Clip clipBehavior;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final mode = ref.watch(effectsModeProvider);
    // A [blurSigma] of zero is a caller opting out of live blur for this
    // surface. `GlassCard` does exactly that: it is the card used inside
    // scrolling lists, and each BackdropFilter there forces a saveLayer and
    // re-blurs everything behind it on every frame, which is the difference
    // between a smooth scroll and a stuttering one. The fill is thickened
    // instead, the same way the low-end fallback already does it.
    final blurred = mode == EffectsMode.full && blurSigma > 0;

    // Without a live blur the surface has nothing behind it to pick up, so it
    // is made a little more opaque to keep the same perceived density.
    final base = switch (tone) {
      GlassTone.brand => EcomsbdColors.orange.withValues(alpha: 0.86),
      GlassTone.ink => EcomsbdColors.ink.withValues(alpha: 0.82),
      null => fill,
    };
    final effectiveFill = blurred ? base : _thicken(base);

    Widget content = padding == null
        ? child
        : Padding(padding: padding!, child: child);
    if (rim) {
      content = CustomPaint(
        key: const ValueKey<String>('glass-rim'),
        foregroundPainter: GlassRimPainter(borderRadius: borderRadius),
        child: content,
      );
    }
    if (sheen) {
      // White 35% to nothing over the top 40%: light catching the top edge.
      content = DecoratedBox(
        key: const ValueKey<String>('glass-sheen'),
        decoration: BoxDecoration(
          borderRadius: borderRadius,
          gradient: LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: <Color>[
              Colors.white.withValues(alpha: 0.35),
              Colors.white.withValues(alpha: 0),
            ],
            stops: const <double>[0, 0.4],
          ),
        ),
        child: content,
      );
    }

    Widget surface = DecoratedBox(
      decoration: BoxDecoration(
        color: effectiveFill,
        borderRadius: borderRadius,
        border: borderColor == null
            ? null
            : Border.all(color: borderColor!, width: borderWidth),
      ),
      child: content,
    );

    if (blurred) {
      // The chrome that keeps its blur — top bar, bottom nav, sheets — gets a
      // layer of its own so content scrolling past it does not drag the whole
      // page into the blurred repaint.
      surface = RepaintBoundary(
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: blurSigma, sigmaY: blurSigma),
          child: surface,
        ),
      );
    }

    return Container(
      margin: margin,
      decoration: BoxDecoration(borderRadius: borderRadius, boxShadow: shadows),
      child: ClipRRect(
        borderRadius: borderRadius,
        clipBehavior: clipBehavior,
        child: surface,
      ),
    );
  }

  /// Raise alpha toward opaque without changing the hue.
  static Color _thicken(Color base) {
    final alpha = base.a;
    if (alpha >= 0.97) {
      return base;
    }
    return base.withValues(alpha: (alpha + (1 - alpha) * 0.55).clamp(0.0, 1.0));
  }
}

/// G3 rim light: a 1 px stroke, white 60% at the top left fading to 10% at
/// the bottom right, inside the surface's rounded outline.
class GlassRimPainter extends CustomPainter {
  const GlassRimPainter({required this.borderRadius});

  final BorderRadius borderRadius;

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset.zero & size;
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1
      ..shader = LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: <Color>[
          Colors.white.withValues(alpha: 0.6),
          Colors.white.withValues(alpha: 0.1),
        ],
      ).createShader(rect);
    canvas.drawRRect(borderRadius.toRRect(rect.deflate(0.5)), paint);
  }

  @override
  bool shouldRepaint(GlassRimPainter oldDelegate) =>
      oldDelegate.borderRadius != borderRadius;
}

/// The page background: the prototype's two radial washes over a vertical
/// gradient. Painted once per screen, behind everything else.
class EcomsbdBackground extends StatelessWidget {
  const EcomsbdBackground({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: const BoxDecoration(
        // 135°, warm to cool, as the final prototype's page.
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: <Color>[
            EcomsbdColors.gradientTop,
            EcomsbdColors.gradientMid,
            EcomsbdColors.gradientBottom,
          ],
          stops: <double>[0.0, 0.32, 1.0],
        ),
      ),
      child: Stack(
        children: <Widget>[
          const Positioned(
            left: -80,
            top: -120,
            width: 320,
            height: 320,
            child: _Wash(color: EcomsbdColors.washOrange),
          ),
          Positioned.fill(child: child),
        ],
      ),
    );
  }
}

class _Wash extends StatelessWidget {
  const _Wash({required this.color});

  final Color color;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: DecoratedBox(
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          gradient: RadialGradient(
            colors: <Color>[color, color.withValues(alpha: 0)],
          ),
        ),
      ),
    );
  }
}

/// Debug helper: force an effects mode in tests and screenshots.
@visibleForTesting
Override overrideEffectsMode(EffectsMode mode) =>
    effectsModeProvider.overrideWith((ref) => mode);
