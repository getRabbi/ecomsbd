import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderShiftedBox;

import '../../core/money.dart';
import '../../data/market/market_v2.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../l10n/app_strings_data.dart';
import '../hire/hire_page.dart' show errorText;

/// The shared parts of the Marketplace V2 screens, drawn as `docs/design/marketplace-v2`.
/// The words are the web's own (`mv.*`), so both say the same.

// -------------------------------------------------------------------- words ---

/// What the server calls a job without a name (`hires/formats.yaml`), where that is not the
/// app's own word.
const Map<String, String> _written = <String, String>{
  'Lower-third overlay bar': 'OVERLAY_LOWER_THIRD',
  'Corner badge or logo': 'OVERLAY_CORNER',
  'Top banner strip': 'OVERLAY_TOP_BANNER',
  'Story set (3–5 frames)': 'STORY_SET',
  'Shout-out in a live': 'LIVE_SHOUTOUT',
  'Bundle (several formats in one hire)': 'BUNDLE',
};

extension MvText on BuildContext {
  bool get bangla => AppStrings.of(this).locale == AppLocale.bn;

  /// A string whose numbers are in the reader's digits (names stay as written).
  String mv(String key, [Map<String, Object?>? vars]) {
    // The count picks "order" or "orders" before it becomes text.
    if (vars == null || !bangla) return tr(key, vars);
    return tr(key, <String, Object?>{
      for (final entry in vars.entries)
        entry.key: entry.value is num ? digits(entry.value) : entry.value,
    });
  }

  /// The words of [key], or `null` for a code this version of the app does not know.
  String? maybe(String key, [Map<String, Object?>? vars]) =>
      englishStrings.containsKey(key) ? mv(key, vars) : null;

  String digits(Object? value) => inDigits(value, bangla: bangla);

  String taka(int paisa) => digits(Money(paisa).format());

  String short(int n) => shortCount(n, bangla: bangla);

  String percent(int bps) => percentText(bps, bangla: bangla);

  /// A niche or a listing's category, in words.
  String niche(String slug) {
    final key = 'trust.niche.$slug';
    return englishStrings.containsKey(key)
        ? tr(key)
        : slug.replaceAll('-', ' ');
  }

  /// What a shop sells: its profile's own category, else the kind it signed up with.
  String? shopKind(String? code) {
    if (code == null || code.isEmpty || code == 'OTHER') return null;
    final key = 'onboarding.category.$code';
    return englishStrings.containsKey(key) ? tr(key) : niche(code);
  }

  /// The short name of a format ("Reel"); the rest keep the rate card's own name.
  String format(String code) {
    for (final key in <String>['mv.fmt.$code', 'ad.formats.$code']) {
      if (englishStrings.containsKey(key)) return tr(key);
    }
    return code;
  }

  /// A job's title: its own name, or its format's name in this language. The server names a
  /// job after its format when the shop gave none.
  String jobTitle(String title) {
    final code =
        _written[title] ??
        englishStrings.entries
            .where(
              (one) => one.key.startsWith('ad.formats.') && one.value == title,
            )
            .firstOrNull
            ?.key
            .substring('ad.formats.'.length);
    return code == null ? title : tr('ad.formats.$code');
  }

  /// "2026-12" → "Dec 2026".
  String month(String code) {
    final at = DateTime.tryParse('$code-15');
    if (at == null) return code;
    return digits(MaterialLocalizations.of(this).formatMonthYear(at));
  }

  /// "Women's fashion · audience in Dhaka".
  String whereabouts(CreatorModel creator) => <String>[
    if (creator.niches.isNotEmpty) niche(creator.niches.first),
    if (creator.districts.isNotEmpty)
      mv('mv.audience', <String, Object?>{'place': creator.districts.first}),
  ].join(' · ');

  /// "Electronics shop, Dec 2026": all a reader may know of who wrote a review.
  String reviewer({
    required bool bySeller,
    required String month,
    String? category,
  }) {
    final kind = bySeller ? shopKind(category) : null;
    final by = bySeller
        ? kind == null
              ? mv('mv.shop')
              : mv('mv.shopOf', <String, Object?>{'category': kind})
        : category == null
        ? tr('trust.by.creator')
        : tr('trust.by.creatorOf', <String, Object?>{
            'category': niche(category),
          });
    return '$by, ${this.month(month)}';
  }
}

// -------------------------------------------------------------------- sides ---

/// The brand's orange for the shop, purple for the creator, both with white words.
enum MvSide {
  seller(
    main: Color(0xFFCF3800),
    onMain: Colors.white,
    soft: Color(0xFFFFF1EA),
    ink: Color(0xFFA32C00),
  ),
  creator(
    main: EcomsbdColors.studio,
    onMain: Colors.white,
    soft: EcomsbdColors.studioSoft,
    ink: EcomsbdColors.studioInk,
  );

  const MvSide({
    required this.main,
    required this.onMain,
    required this.soft,
    required this.ink,
  });

  final Color main;
  final Color onMain;
  final Color soft;

  /// Words and links on white, and on [soft].
  final Color ink;
}

class MvSideScope extends InheritedWidget {
  const MvSideScope({required this.side, required super.child, super.key});

  final MvSide side;

  static MvSide of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<MvSideScope>()?.side ??
      MvSide.seller;

  @override
  bool updateShouldNotify(MvSideScope old) => old.side != side;
}

/// Opens a page over the shell; it keeps the side it was opened from.
Future<T?> openMv<T>(BuildContext context, Widget page) {
  final side = MvSideScope.of(context);
  return Navigator.of(context).push<T>(
    MaterialPageRoute<T>(
      builder: (_) => MvSideScope(side: side, child: page),
    ),
  );
}

void mvToast(BuildContext context, String text, {SnackBarAction? action}) =>
    ScaffoldMessenger.maybeOf(context)
      ?..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(content: Text(text), action: action, persist: false),
      );

// ------------------------------------------------------------------- styles ---

const TextStyle mvTitle = EcomsbdType.sectionHead;
final TextStyle mvBody = EcomsbdType.body.copyWith(
  fontSize: 14.5,
  color: EcomsbdColors.ink,
);
final TextStyle mvStrong = EcomsbdType.bodyStrong.copyWith(
  fontSize: 15,
  color: EcomsbdColors.ink,
);
final TextStyle mvSoft = EcomsbdType.body.copyWith(
  fontSize: 13.5,
  color: EcomsbdColors.soft,
);
final TextStyle mvPrice = EcomsbdType.metricValue.copyWith(
  color: EcomsbdColors.ink,
);

const double mvGap = 14;

/// The page's own padding, and the space between two blocks.
const double mvPage = EcomsbdSpacing.page;
const double mvBlockGap = 26;

// ------------------------------------------------------------------ buttons ---

enum MvLook { plain, main, done, navy, dark, onNavy }

/// At least 48 px high; the words wrap instead of being cut when they are large.
class MvButton extends StatelessWidget {
  const MvButton(
    this.label, {
    required this.onPressed,
    this.look = MvLook.plain,
    this.icon,
    this.pressed,
    super.key,
  });

  const MvButton.main(
    this.label, {
    required this.onPressed,
    this.icon,
    super.key,
  }) : look = MvLook.main,
       pressed = null;

  final String label;
  final VoidCallback? onPressed;
  final MvLook look;
  final IconData? icon;

  /// Set for a switch such as "Save": said aloud, and drawn in the side's colour.
  final bool? pressed;

  @override
  Widget build(BuildContext context) {
    final side = MvSideScope.of(context);
    final (fill, ink) = switch (look) {
      MvLook.main => (side.main, side.onMain),
      MvLook.done => (EcomsbdColors.goodSoft, EcomsbdColors.goodInk),
      MvLook.navy => (EcomsbdColors.navyMid, Colors.white),
      MvLook.dark => (EcomsbdColors.ink, Colors.white),
      MvLook.onNavy => (EcomsbdColors.navyHeroUpper, Colors.white),
      MvLook.plain => (
        Colors.white,
        pressed ?? false ? side.ink : EcomsbdColors.ink,
      ),
    };
    final plain = look == MvLook.plain;
    return Semantics(
      toggled: pressed,
      child: TextButton(
        onPressed: onPressed,
        style: TextButton.styleFrom(
          backgroundColor: fill,
          foregroundColor: ink,
          disabledBackgroundColor: look == MvLook.done
              ? fill
              : EcomsbdColors.trackLight,
          disabledForegroundColor: look == MvLook.done
              ? ink
              : EcomsbdColors.soft,
          minimumSize: const Size(0, EcomsbdTouch.minTarget),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          side: plain
              ? BorderSide(
                  color: pressed ?? false ? side.main : const Color(0xFFCFD8E2),
                )
              : BorderSide.none,
          shape: const RoundedRectangleBorder(
            borderRadius: BorderRadius.all(Radius.circular(10)),
          ),
          textStyle: EcomsbdType.bodyStrong.copyWith(
            fontSize: 14.5,
            height: 1.2,
            fontWeight: FontWeight.w800,
          ),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            if (icon != null) ...<Widget>[
              Icon(icon, size: 19),
              const SizedBox(width: 7),
            ],
            Flexible(child: Text(label, textAlign: TextAlign.center)),
          ],
        ),
      ),
    );
  }
}

/// Words that lead somewhere; as tall as a button for the finger.
class MvLink extends StatelessWidget {
  const MvLink(
    this.label, {
    required this.onPressed,
    this.color,
    this.end = false,
    super.key,
  });

  final String label;
  final VoidCallback? onPressed;
  final Color? color;

  /// At the end of a head: a short word still reaches the edge of the page.
  final bool end;

  @override
  Widget build(BuildContext context) => TextButton(
    onPressed: onPressed,
    style: TextButton.styleFrom(
      foregroundColor: color ?? MvSideScope.of(context).ink,
      minimumSize: const Size(EcomsbdTouch.minTarget, EcomsbdTouch.minTarget),
      padding: EdgeInsets.zero,
      alignment: end
          ? AlignmentDirectional.centerEnd
          : AlignmentDirectional.centerStart,
      textStyle: EcomsbdType.bodyStrong,
    ),
    child: Text(label),
  );
}

/// Two or more buttons side by side; under each other when the words are large.
class MvButtonRow extends StatelessWidget {
  const MvButtonRow({required this.children, this.mainFlex = 1, super.key});

  final List<Widget> children;

  /// How much wider the last one is.
  final int mainFlex;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.textScalerOf(context).scale(10) > 13) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          for (final (i, child) in children.reversed.indexed) ...<Widget>[
            if (i > 0) const SizedBox(height: 8),
            child,
          ],
        ],
      );
    }
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          for (final (i, child) in children.indexed) ...<Widget>[
            if (i > 0) const SizedBox(width: 8),
            Expanded(
              flex: i == children.length - 1 ? mainFlex : 1,
              child: child,
            ),
          ],
        ],
      ),
    );
  }
}

/// The states of a chip that filters or picks.
class MvChip extends StatelessWidget {
  const MvChip(
    this.label, {
    required this.on,
    required this.onTap,
    this.icon,
    super.key,
  });

  final String label;
  final bool on;
  final VoidCallback onTap;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final side = MvSideScope.of(context);
    final ink = on ? side.ink : EcomsbdColors.ink;
    return Semantics(
      button: true,
      selected: on,
      child: Material(
        color: on ? side.soft : Colors.white,
        shape: StadiumBorder(
          side: BorderSide(
            color: on ? side.main : const Color(0xFFCFD8E2),
            width: on ? 1.5 : 1,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(
              minHeight: EcomsbdTouch.minTarget,
            ),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  if (icon != null) ...<Widget>[
                    Icon(icon, size: 18, color: ink),
                    const SizedBox(width: 6),
                  ],
                  Flexible(
                    child: Text(
                      label,
                      overflow: TextOverflow.ellipsis,
                      style: mvStrong.copyWith(fontSize: 14, color: ink),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

// ------------------------------------------------------------------- layout ---

/// A row that goes sideways, past the page's padding to the edge of the screen.
class MvRail extends StatelessWidget {
  const MvRail({
    required this.children,
    this.gap = 10,
    this.align = CrossAxisAlignment.start,
    super.key,
  });

  final List<Widget> children;
  final double gap;
  final CrossAxisAlignment align;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    scrollDirection: Axis.horizontal,
    clipBehavior: Clip.none,
    child: Row(
      crossAxisAlignment: align,
      children: <Widget>[
        for (final (i, child) in children.indexed) ...<Widget>[
          if (i > 0) SizedBox(width: gap),
          child,
        ],
      ],
    ),
  );
}

/// Cards sideways, each most of the width, so the next one shows that there is more.
class MvSideCards extends StatelessWidget {
  const MvSideCards({required this.children, super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) => MvRail(
      gap: 12,
      children: <Widget>[
        for (final child in children)
          SizedBox(
            width: children.length == 1 ? box.maxWidth : box.maxWidth * 0.86,
            child: child,
          ),
      ],
    ),
  );
}

/// The title of a block and, on the right, where it leads.
class MvHead extends StatelessWidget {
  const MvHead(this.title, {this.sub, this.trailing, this.color, super.key});

  final String title;
  final String? sub;
  final Widget? trailing;
  final Color? color;

  @override
  Widget build(BuildContext context) => Row(
    children: <Widget>[
      Expanded(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Semantics(
              header: true,
              child: Text(
                title,
                style: mvTitle.copyWith(color: color ?? EcomsbdColors.ink),
              ),
            ),
            if (sub != null)
              Padding(
                padding: const EdgeInsets.only(top: 2),
                child: Text(sub!, style: mvSoft),
              ),
          ],
        ),
      ),
      if (trailing != null) ...<Widget>[const SizedBox(width: 10), trailing!],
    ],
  );
}

/// The white card of a block.
class MvPanel extends StatelessWidget {
  const MvPanel({
    required this.children,
    this.color = Colors.white,
    this.gap = mvGap,
    super.key,
  });

  final List<Widget> children;
  final Color color;
  final double gap;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: color,
      borderRadius: EcomsbdRadii.row,
      border: Border.all(color: const Color(0x1410192D)),
      boxShadow: const <BoxShadow>[
        BoxShadow(
          color: Color(0x0A10192D),
          blurRadius: 6,
          offset: Offset(0, 2),
        ),
      ],
    ),
    child: MvColumn(gap: gap, children: children),
  );
}

/// A column with the same space between its parts.
class MvColumn extends StatelessWidget {
  const MvColumn({required this.children, this.gap = mvGap, super.key});

  final List<Widget> children;
  final double gap;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      for (final (i, child) in children.indexed) ...<Widget>[
        if (i > 0) SizedBox(height: gap),
        child,
      ],
    ],
  );
}

/// Boxes side by side, all as high as the highest.
class MvEqualRow extends StatelessWidget {
  const MvEqualRow({required this.children, this.gap = 8, super.key});

  final List<Widget> children;
  final double gap;

  @override
  Widget build(BuildContext context) => IntrinsicHeight(
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        for (final (i, child) in children.indexed) ...<Widget>[
          if (i > 0) SizedBox(width: gap),
          Expanded(child: child),
        ],
      ],
    ),
  );
}

/// A number and its name in a quiet box.
class MvBox extends StatelessWidget {
  const MvBox({
    required this.value,
    required this.label,
    this.color = EcomsbdColors.cell,
    this.ink = EcomsbdColors.ink,
    this.soft = EcomsbdColors.soft,
    this.note,
    this.onTap,
    super.key,
  });

  final String value;
  final String label;
  final Color color;
  final Color ink;
  final Color soft;
  final String? note;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: color,
    borderRadius: const BorderRadius.all(Radius.circular(12)),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(value, style: mvPrice.copyWith(color: ink)),
            const SizedBox(height: 2),
            Text(label, style: mvSoft.copyWith(fontSize: 12.5, color: soft)),
            if (note != null)
              Text(note!, style: mvSoft.copyWith(fontSize: 12, color: soft)),
          ],
        ),
      ),
    ),
  );
}

/// Keeps a block that was read once while the page scrolls past it.
class MvKeep extends StatefulWidget {
  const MvKeep({required this.child, super.key});

  final Widget child;

  @override
  State<MvKeep> createState() => _MvKeepState();
}

class _MvKeepState extends State<MvKeep> with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true;

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return widget.child;
  }
}

/// Called before a tall card gets short: when its top is above the screen, it comes just
/// below the top bar, so what takes its place is seen.
void showTop(BuildContext context) {
  final box = context.findRenderObject();
  final position = Scrollable.maybeOf(context)?.position;
  if (box is! RenderBox || !box.attached || position == null) return;
  final over =
      box.localToGlobal(Offset.zero).dy -
      EcomsbdLayout.shellTopPadding(context);
  if (over >= 0) return;
  position.jumpTo(
    (position.pixels + over).clamp(
      position.minScrollExtent,
      position.maxScrollExtent,
    ),
  );
}

/// The place of a block while it is on its way: nothing below it jumps.
class MvWait extends StatelessWidget {
  const MvWait({this.height = 160, super.key});

  final double height;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: Container(
      height: height,
      decoration: const BoxDecoration(
        color: Color(0xFFEDF1F5),
        borderRadius: EcomsbdRadii.row,
      ),
    ),
  );
}

/// What went wrong, in the API's own words, inside the card it is about.
class MvError extends StatelessWidget {
  const MvError(this.error, {this.onRetry, super.key});

  final Object error;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) => MvNote(
    errorText(error),
    bad: true,
    action: onRetry == null
        ? null
        : MvLink(
            context.tr('common.tryAgain'),
            onPressed: onRetry,
            color: EcomsbdColors.red,
          ),
  );
}

class MvNote extends StatelessWidget {
  const MvNote(this.text, {this.bad = false, this.action, super.key});

  final String text;
  final bool bad;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: bad,
    child: Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: bad ? const Color(0xFFFCEDED) : const Color(0xFFF4F6FA),
        borderRadius: const BorderRadius.all(Radius.circular(12)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            text,
            style: mvBody.copyWith(
              color: bad ? const Color(0xFF9E262C) : EcomsbdColors.ink,
            ),
          ),
          ?action,
        ],
      ),
    ),
  );
}

// ------------------------------------------------------------------- photos ---

/// Calm, dark niche colours: white words on them keep a contrast of 4.5:1 (D11).
const Map<String, Color> _tones = <String, Color>{
  'womens-fashion': Color(0xFF7A2F57),
  'mens-fashion': Color(0xFF2C4A78),
  'kids': Color(0xFF7A4A12),
  'beauty-skincare': Color(0xFF8A3352),
  'health-personal-care': Color(0xFF1F5F56),
  'gadgets-accessories': Color(0xFF23476B),
  'home-kitchen': Color(0xFF6A4527),
  'food-groceries': Color(0xFF7D3A1C),
  'books-stationery': Color(0xFF4B3F78),
  'sports-fitness': Color(0xFF255C38),
  'jewellery-watches': Color(0xFF6B4A14),
  'crafts-local': Color(0xFF5D3F2A),
};

/// Fills its box with the photo. Without one, or when it cannot be read: a quiet card in
/// the niche's colour with the first letter of the name, never a sample photo (D11).
class MvPhoto extends StatelessWidget {
  const MvPhoto({
    required this.name,
    required this.url,
    this.niche,
    this.letter = 64,
    super.key,
  });

  final String name;
  final String? url;
  final String? niche;
  final double letter;

  @override
  Widget build(BuildContext context) {
    final tone = _tones[niche] ?? EcomsbdColors.navyMid;
    Widget box({required bool words}) => DecoratedBox(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: <Color>[tone, EcomsbdColors.navyMid],
        ),
      ),
      child: Center(
        child: words
            ? Text(
                name.trim().isEmpty
                    ? '?'
                    : name.trim().characters.first.toUpperCase(),
                textScaler: TextScaler.noScaling,
                style: TextStyle(
                  fontSize: letter,
                  fontWeight: FontWeight.w800,
                  color: Colors.white.withValues(alpha: 0.9),
                ),
              )
            : null,
      ),
    );
    final link = url;
    return ExcludeSemantics(
      child: SizedBox.expand(
        child: link == null || link.isEmpty
            ? box(words: true)
            : LayoutBuilder(
                builder: (context, size) => Image.network(
                  link,
                  fit: BoxFit.cover,
                  gaplessPlayback: true,
                  // Decoded at the size it is drawn: a full photo is 8 MB in memory.
                  cacheWidth: size.maxWidth.isFinite
                      ? (size.maxWidth *
                                MediaQuery.devicePixelRatioOf(context) *
                                1.2)
                            .round()
                            .clamp(1, 1600)
                      : null,
                  frameBuilder: (context, child, frame, now) =>
                      now || frame != null ? child : box(words: false),
                  errorBuilder: (context, error, stack) => box(words: true),
                ),
              ),
      ),
    );
  }
}

/// The small round face.
class MvFace extends StatelessWidget {
  const MvFace({
    required this.name,
    required this.url,
    required this.size,
    this.niche,
    this.ring = false,
    super.key,
  });

  final String name;
  final String? url;
  final String? niche;
  final double size;
  final bool ring;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      border: ring ? Border.all(color: Colors.white, width: 2) : null,
    ),
    child: ClipOval(
      child: MvPhoto(name: name, url: url, niche: niche, letter: size * 0.42),
    ),
  );
}

/// The dark foot of a photo, under white words.
class MvShade extends StatelessWidget {
  const MvShade({this.from = 0.3, this.strength = 0.82, super.key});

  final double from;
  final double strength;

  @override
  Widget build(BuildContext context) => IgnorePointer(
    child: DecoratedBox(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          stops: <double>[from, 0.72, 1],
          colors: <Color>[
            const Color(0x00060F1C),
            Color.fromRGBO(6, 15, 28, strength * 0.72),
            Color.fromRGBO(6, 15, 28, strength),
          ],
        ),
      ),
      child: const SizedBox.expand(),
    ),
  );
}

// -------------------------------------------------------------------- marks ---

/// A platform's small square, in its own colour.
class PlatformMark extends StatelessWidget {
  const PlatformMark(this.code, {this.size = 20, super.key});

  final String? code;
  final double size;

  @override
  Widget build(BuildContext context) {
    final (color, icon) = switch (platformKey(code)) {
      'facebook' => (const Color(0xFF1877F2), Icons.facebook_rounded),
      'youtube' => (const Color(0xFFD90A17), Icons.play_arrow_rounded),
      'tiktok' => (const Color(0xFF111111), Icons.tiktok_rounded),
      'instagram' => (const Color(0xFFC13584), Icons.camera_alt_outlined),
      _ => (EcomsbdColors.navyMid, Icons.language_rounded),
    };
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
          color: color,
          borderRadius: BorderRadius.circular(size * 0.28),
        ),
        child: Icon(icon, size: size * 0.74, color: Colors.white),
      ),
    );
  }
}

class MvVerified extends StatelessWidget {
  const MvVerified({this.size = 19, super.key});

  final double size;

  @override
  Widget build(BuildContext context) => Icon(
    Icons.verified_rounded,
    size: size,
    color: EcomsbdColors.verified,
    semanticLabel: context.mv('mv.verified'),
  );
}

/// A name with the verified mark after its last word.
class MvName extends StatelessWidget {
  const MvName(
    this.name, {
    required this.verified,
    required this.style,
    this.maxLines = 2,
    super.key,
  });

  final String name;
  final bool verified;
  final TextStyle style;
  final int maxLines;

  @override
  Widget build(BuildContext context) => Text.rich(
    TextSpan(
      children: <InlineSpan>[
        TextSpan(text: name),
        if (verified) ...<InlineSpan>[
          const TextSpan(text: ' '),
          WidgetSpan(
            alignment: PlaceholderAlignment.middle,
            child: MvVerified(size: (style.fontSize ?? 16) + 1),
          ),
        ],
      ],
    ),
    maxLines: maxLines,
    overflow: TextOverflow.ellipsis,
    style: style,
  );
}

/// "✓ why this one": the reason of a match, in good green.
class MvWhy extends StatelessWidget {
  const MvWhy(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: <Widget>[
      const Padding(
        padding: EdgeInsets.only(top: 2),
        child: Icon(
          Icons.check_rounded,
          size: 17,
          color: EcomsbdColors.goodInk,
        ),
      ),
      const SizedBox(width: 6),
      Expanded(
        child: Text(
          text,
          style: mvStrong.copyWith(
            fontSize: 13.5,
            color: EcomsbdColors.goodInk,
          ),
        ),
      ),
    ],
  );
}

class MvPill extends StatelessWidget {
  const MvPill(this.text, {this.good = false, this.bare = false, super.key});

  final String text;
  final bool good;

  /// Without a ground of its own, but as tall and wide as the others of its column.
  final bool bare;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: ShapeDecoration(
      color: good
          ? EcomsbdColors.goodSoft
          : bare
          ? Colors.transparent
          : const Color(0xF0FFFFFF),
      shape: const StadiumBorder(),
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      child: Text(
        text,
        style: EcomsbdType.chip.copyWith(
          fontSize: 12.5,
          height: 1.25,
          color: good ? EcomsbdColors.goodInk : EcomsbdColors.ink,
        ),
      ),
    ),
  );
}

/// ★ 4.8 (12).
class MvRating extends StatelessWidget {
  const MvRating({
    required this.rating,
    required this.count,
    this.color = EcomsbdColors.ink,
    super.key,
  });

  final String rating;

  /// What goes in the brackets.
  final String count;
  final Color color;

  @override
  Widget build(BuildContext context) => Semantics(
    label:
        '${context.mv('mv.stars', <String, Object?>{'rating': context.digits(rating)})} $count',
    child: ExcludeSemantics(
      child: Text.rich(
        TextSpan(
          children: <InlineSpan>[
            const TextSpan(
              text: '★ ',
              style: TextStyle(color: EcomsbdColors.star),
            ),
            TextSpan(
              text: context.digits(rating),
              style: const TextStyle(fontWeight: FontWeight.w800),
            ),
            TextSpan(text: ' ($count)'),
          ],
        ),
        style: mvBody.copyWith(fontSize: 13.5, color: color),
      ),
    ),
  );
}

// -------------------------------------------------------------------- deck ---

/// The frame of the picks of the day, one at a time: the dots are the real number of them,
/// and after the last one it says when new ones come. Nothing counts down (D9).
class MvDeck extends StatelessWidget {
  const MvDeck({
    required this.name,
    required this.title,
    required this.where,
    required this.count,
    required this.at,
    required this.next,
    required this.onAgain,
    required this.child,
    super.key,
  });

  /// `match` or `deal`, for the keys.
  final String name;
  final String title;

  /// "Deal 2 of 5", for who does not see the dots.
  final String where;
  final int count;
  final int at;
  final String next;
  final VoidCallback onAgain;

  /// The pick at [at]; `null` after the last one.
  final Widget? child;

  @override
  Widget build(BuildContext context) {
    final side = MvSideScope.of(context);
    return MvPanel(
      key: ValueKey<String>('$name-deck'),
      children: <Widget>[
        MvHead(
          title,
          trailing: Semantics(
            label: where,
            child: Row(
              children: <Widget>[
                for (var i = 0; i < count; i += 1)
                  Container(
                    width: i == at ? 20 : 8,
                    height: 8,
                    margin: const EdgeInsetsDirectional.only(start: 5),
                    decoration: BoxDecoration(
                      color: i <= at ? side.main : const Color(0xFFD5DDE6),
                      borderRadius: EcomsbdRadii.round,
                    ),
                  ),
              ],
            ),
          ),
        ),
        child ??
            Padding(
              key: ValueKey<String>('$name-end'),
              padding: const EdgeInsets.symmetric(vertical: 20),
              child: Column(
                children: <Widget>[
                  const CircleAvatar(
                    radius: 28,
                    backgroundColor: EcomsbdColors.goodSoft,
                    child: Icon(
                      Icons.check_rounded,
                      size: 30,
                      color: EcomsbdColors.goodInk,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text(
                    context.mv('mv.m.done', <String, Object?>{'n': count}),
                    style: mvTitle,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 4),
                  Text(next, style: mvSoft, textAlign: TextAlign.center),
                  const SizedBox(height: 14),
                  MvButton(context.mv('mv.m.again'), onPressed: onAgain),
                ],
              ),
            ),
      ],
    );
  }
}

/// 1 · 2 · 3: why this one, in the API's own order.
class MvReasons extends StatelessWidget {
  const MvReasons(this.reasons, {super.key});

  final List<String> reasons;

  @override
  Widget build(BuildContext context) {
    final side = MvSideScope.of(context);
    return MvColumn(
      gap: 8,
      children: <Widget>[
        for (final (i, reason) in reasons.indexed)
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              ExcludeSemantics(
                child: CircleAvatar(
                  radius: 12,
                  backgroundColor: side.soft,
                  child: Text(
                    context.digits(i + 1),
                    textScaler: TextScaler.noScaling,
                    style: EcomsbdType.chip.copyWith(color: side.ink),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(reason, style: mvBody),
                ),
              ),
            ],
          ),
      ],
    );
  }
}

// ------------------------------------------------------------------- sheets ---

/// A question or a small form from the bottom of the screen.
Future<T?> showMvSheet<T>(
  BuildContext context, {
  required String title,
  required WidgetBuilder builder,
}) {
  final side = MvSideScope.of(context);
  return showModalBottomSheet<T>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.white,
    showDragHandle: true,
    useSafeArea: true,
    builder: (context) => MvSideScope(
      side: side,
      child: Builder(
        builder: (context) => Padding(
          padding: EdgeInsets.only(
            bottom: MediaQuery.viewInsetsOf(context).bottom,
          ),
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
            child: MvColumn(
              children: <Widget>[
                MvHead(
                  title,
                  trailing: IconButton(
                    onPressed: () => Navigator.of(context).pop(),
                    tooltip: context.mv('mv.close'),
                    constraints: const BoxConstraints(
                      minWidth: EcomsbdTouch.minTarget,
                      minHeight: EcomsbdTouch.minTarget,
                    ),
                    icon: const Icon(Icons.close_rounded),
                  ),
                ),
                Builder(builder: builder),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

/// A tap that opens [page] and does not wait for its answer.
VoidCallback opens(BuildContext context, Widget Function() page) =>
    () => unawaited(openMv<void>(context, page()));

/// A small square photo at the start of a row.
class MvThumb extends StatelessWidget {
  const MvThumb({
    required this.name,
    required this.url,
    this.niche,
    this.size = 56,
    super.key,
  });

  final String name;
  final String? url;
  final String? niche;
  final double size;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: const BorderRadius.all(Radius.circular(11)),
    child: SizedBox.square(
      dimension: size,
      child: MvPhoto(name: name, url: url, niche: niche, letter: size * 0.42),
    ),
  );
}

/// One line of a list in a panel: a mark or a photo, the words, and what to do about it.
/// Large words: the action goes under them.
class MvLine extends StatelessWidget {
  const MvLine({
    required this.lead,
    required this.title,
    this.sub,
    this.action,
    this.onTap,
    super.key,
  });

  final Widget lead;
  final String title;
  final String? sub;
  final Widget? action;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final words = Row(
      children: <Widget>[
        lead,
        const SizedBox(width: 11),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(title, style: mvStrong.copyWith(fontSize: 14.5)),
              if (sub != null && sub!.isNotEmpty)
                Text(sub!, style: mvSoft.copyWith(fontSize: 13)),
            ],
          ),
        ),
      ],
    );
    final action = this.action;
    final large = MediaQuery.textScalerOf(context).scale(10) > 13;
    final line = action == null
        ? words
        : large
        ? MvColumn(gap: 8, children: <Widget>[words, action])
        : Row(
            children: <Widget>[
              Expanded(child: words),
              const SizedBox(width: 10),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 124),
                child: action,
              ),
            ],
          );
    return onTap == null ? line : InkWell(onTap: onTap, child: line);
  }
}

/// The round mark before a job that waits.
class MvMark extends StatelessWidget {
  const MvMark(this.icon, {super.key});

  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final side = MvSideScope.of(context);
    return ExcludeSemantics(
      child: CircleAvatar(
        radius: 21,
        backgroundColor: side.soft,
        child: Icon(icon, size: 21, color: side.ink),
      ),
    );
  }
}

/// Numbers side by side with their names under them, without boxes.
class MvNumbers extends StatelessWidget {
  const MvNumbers(this.cells, {super.key});

  final List<(String value, String label)> cells;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: <Widget>[
      for (final (i, (value, label)) in cells.indexed) ...<Widget>[
        if (i > 0) const SizedBox(width: 10),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(value, style: mvPrice),
              Text(label, style: mvSoft.copyWith(fontSize: 12.5)),
            ],
          ),
        ),
      ],
    ],
  );
}

/// "Good afternoon, {name}", by the hour in Dhaka.
class MvGreeting extends StatelessWidget {
  const MvGreeting(this.name, {super.key});

  final String name;

  @override
  Widget build(BuildContext context) => Semantics(
    header: true,
    child: Text(
      context
          .mv(greetingKey(DateTime.now()), <String, Object?>{'shop': name})
          // Without a name: only the greeting.
          .replaceAll(RegExp(r',\s*$'), ''),
      style: EcomsbdType.screenTitle.copyWith(color: EcomsbdColors.ink),
    ),
  );
}

/// A block of a Home, once per page: it keeps what it read while the page scrolls past it,
/// and stays itself when a block above it comes or goes.
class MvBlock extends StatelessWidget {
  MvBlock(this.child) : super(key: ValueKey<Type>(child.runtimeType));

  final Widget child;

  @override
  Widget build(BuildContext context) => MvKeep(child: MvGap(child: child));
}

/// The space under a block of a Home; a block that shows nothing takes none.
class MvGap extends SingleChildRenderObjectWidget {
  const MvGap({required Widget super.child, super.key});

  @override
  RenderObject createRenderObject(BuildContext context) => _RenderGap();
}

class _RenderGap extends RenderShiftedBox {
  _RenderGap() : super(null);

  @override
  void performLayout() {
    child!.layout(constraints, parentUsesSize: true);
    final height = child!.size.height;
    size = constraints.constrain(
      Size(child!.size.width, height == 0 ? 0 : height + mvBlockGap),
    );
  }
}
