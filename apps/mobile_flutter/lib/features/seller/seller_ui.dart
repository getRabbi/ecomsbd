import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../design/tokens.dart';
import '../../widgets/brand/ecoms_refresh.dart';
import '../creator_studio/studio_page.dart' show StudioDays, badInk;
import '../market_v2/mv_ui.dart';

export '../creator_studio/studio_page.dart'
    show DoneMark, StudioDays, badInk, waitInk;

/// The frame and the small parts of the seller's phone pages (`docs/design/seller-final`,
/// `Phone*`). The words are the web's own (`s.*`, `lib/l10n/seller_final_strings.dart`).

const Color slGround = Color(0xFFF7F8FC);
const Color slLine = Color(0xFFE2E4EC);
const Color slInk = Color(0xFF171923);
const Color slSoft = Color(0xFF606675);
const Color slMain = Color(0xFFCF3800);
const Color slBrandInk = Color(0xFFA32C00);
const Color slTint = Color(0xFFFFF1EA);
const Color slTintLine = Color(0xFFFFD0BC);
const Color slNavy = Color(0xFF122640);
const Color slNavySoft = Color(0xFFC3CDDB);
const Color slTeal = Color(0xFF0D9488);

const double slPage = 14;
const double slGap = 12;

final TextStyle slTitle = EcomsbdType.sectionHead.copyWith(
  fontSize: 16.5,
  color: slInk,
);
final TextStyle slStrong = EcomsbdType.bodyStrong.copyWith(
  fontSize: 14.5,
  height: 1.3,
  color: slInk,
);
final TextStyle slText = EcomsbdType.body.copyWith(
  fontSize: 14.5,
  height: 1.4,
  color: slInk,
);
final TextStyle slHint = EcomsbdType.body.copyWith(
  fontSize: 13,
  height: 1.35,
  color: slSoft,
);

/// The words are large (130% and more): what stands side by side goes under each other.
bool slLarge(BuildContext context) =>
    MediaQuery.textScalerOf(context).scale(10) > 12.4;

/// A page over the tabs: a plain bar with a back arrow, the parts, and [foot] with the
/// button that ends it. The foot is part of the layout, so it never covers the page.
class SellerPage extends StatelessWidget {
  const SellerPage({
    required this.title,
    this.children = const <Widget>[],
    this.body,
    this.action,
    this.foot,
    this.flush = false,
    this.onRefresh,
    super.key,
  });

  final String title;
  final List<Widget> children;

  /// In place of [children], for a page that scrolls in its own way (a chat).
  final Widget? body;

  /// At the end of the bar.
  final Widget? action;
  final Widget? foot;

  /// The first part reaches both edges of the screen (a photo, a video).
  final bool flush;
  final Future<void> Function()? onRefresh;

  @override
  Widget build(BuildContext context) {
    final rest = flush ? children.skip(1).toList() : children;
    final list =
        body ??
        ListView(
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: EdgeInsets.zero,
          children: <Widget>[
            if (flush && children.isNotEmpty) children.first,
            Padding(
              padding: const EdgeInsets.fromLTRB(slPage, 14, slPage, 24),
              child: MvColumn(gap: slGap, children: rest),
            ),
          ],
        );
    return MvSideScope(
      side: MvSide.seller,
      child: Scaffold(
        backgroundColor: slGround,
        appBar: AppBar(
          systemOverlayStyle: SystemUiOverlayStyle.dark,
          backgroundColor: Colors.white,
          surfaceTintColor: Colors.transparent,
          elevation: 0,
          shape: const Border(bottom: BorderSide(color: slLine)),
          titleSpacing: 0,
          title: Text(title, style: slTitle, maxLines: 2),
          actions: <Widget>[
            if (action != null)
              Padding(
                padding: const EdgeInsetsDirectional.only(end: slPage),
                child: Center(child: action),
              ),
          ],
        ),
        body: SafeArea(
          top: false,
          child: Column(
            children: <Widget>[
              Expanded(
                child: onRefresh == null
                    ? list
                    : EcomsRefresh(onRefresh: onRefresh!, child: list),
              ),
              if (foot != null)
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.fromLTRB(slPage, 10, slPage, 10),
                  decoration: const BoxDecoration(
                    color: Colors.white,
                    border: Border(top: BorderSide(color: slLine)),
                  ),
                  child: foot,
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The body of one of the five tabs; the bar and the bottom bar are the shell's.
class SellerTabBody extends StatelessWidget {
  const SellerTabBody({
    required this.children,
    required this.onRefresh,
    this.top,
    super.key,
  });

  final List<Widget> children;
  final Future<void> Function() onRefresh;

  /// Stays above the list: the tabs of the page.
  final Widget? top;

  @override
  Widget build(BuildContext context) => MvSideScope(
    side: MvSide.seller,
    child: ColoredBox(
      color: slGround,
      child: Column(
        children: <Widget>[
          ?top,
          Expanded(
            child: EcomsRefresh(
              onRefresh: onRefresh,
              child: ListView.builder(
                keyboardDismissBehavior:
                    ScrollViewKeyboardDismissBehavior.onDrag,
                padding: const EdgeInsets.fromLTRB(slPage, 14, slPage, 24),
                itemCount: children.length,
                itemBuilder: (context, i) => Padding(
                  padding: EdgeInsets.only(top: i == 0 ? 0 : slGap),
                  child: children[i],
                ),
              ),
            ),
          ),
        ],
      ),
    ),
  );
}

/// Opens a page of the shop over its tabs.
Future<T?> openSeller<T>(BuildContext context, Widget page) =>
    Navigator.of(context).push<T>(
      MaterialPageRoute<T>(
        builder: (_) => MvSideScope(side: MvSide.seller, child: page),
      ),
    );

VoidCallback opensSeller(BuildContext context, Widget Function() page) =>
    () => unawaited(openSeller<void>(context, page()));

// ------------------------------------------------------------------------ parts ---

class SlCard extends StatelessWidget {
  const SlCard({
    required this.children,
    this.title,
    this.aside,
    this.gap = 10,
    this.tint = false,
    this.strong = false,
    this.onTap,
    super.key,
  });

  final String? title;

  /// Beside the title: a link, a number.
  final Widget? aside;
  final List<Widget> children;
  final double gap;

  /// The soft orange card: a hint, what is picked.
  final bool tint;

  /// Its line is the brand's: this one waits for the shop.
  final bool strong;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: tint ? slTint : Colors.white,
    shape: RoundedRectangleBorder(
      borderRadius: const BorderRadius.all(Radius.circular(16)),
      side: BorderSide(
        color: strong
            ? const Color(0xFFF0A585)
            : tint
            ? slTintLine
            : slLine,
      ),
    ),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: MvColumn(
          gap: gap,
          children: <Widget>[
            if (title != null) SlHead(title!, aside: aside),
            ...children,
          ],
        ),
      ),
    ),
  );
}

class SlHead extends StatelessWidget {
  const SlHead(this.title, {this.aside, super.key});

  final String title;
  final Widget? aside;

  @override
  Widget build(BuildContext context) => Row(
    children: <Widget>[
      Expanded(
        child: Semantics(header: true, child: Text(title, style: slTitle)),
      ),
      if (aside != null) ...<Widget>[const SizedBox(width: 10), aside!],
    ],
  );
}

/// The navy card of a sum.
class SlNavy extends StatelessWidget {
  const SlNavy({required this.children, this.onTap, super.key});

  final List<Widget> children;
  final VoidCallback? onTap;

  static final TextStyle soft = slHint.copyWith(
    fontSize: 13.5,
    color: slNavySoft,
  );
  static final TextStyle strong = slStrong.copyWith(color: Colors.white);
  static final TextStyle sum = slTitle.copyWith(
    fontSize: 28,
    height: 1.2,
    fontWeight: FontWeight.w800,
    color: Colors.white,
    fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
  );

  @override
  Widget build(BuildContext context) => Material(
    color: slNavy,
    borderRadius: const BorderRadius.all(Radius.circular(16)),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: MvColumn(gap: 5, children: children),
      ),
    ),
  );
}

/// A name at the left, its sum at the right.
class SlSum extends StatelessWidget {
  const SlSum(
    this.name,
    this.sum, {
    this.strong = false,
    this.navy = false,
    this.nameColor,
    super.key,
  });

  final String name;
  final String sum;
  final bool strong;
  final bool navy;
  final Color? nameColor;

  @override
  Widget build(BuildContext context) {
    final ink = navy ? Colors.white : slInk;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Expanded(
          child: Text(
            name,
            style: strong
                ? slStrong.copyWith(color: nameColor ?? ink)
                : slText.copyWith(
                    fontSize: 14,
                    color: nameColor ?? (navy ? slNavySoft : slSoft),
                  ),
          ),
        ),
        const SizedBox(width: 12),
        // Also a buyer's name and number stand here: they break, the sum does not.
        ConstrainedBox(
          constraints: BoxConstraints(
            maxWidth: MediaQuery.sizeOf(context).width * .56,
          ),
          child: Text(
            sum,
            textAlign: TextAlign.end,
            style: slStrong.copyWith(
              fontSize: strong ? 16.5 : 14.5,
              color: ink,
            ),
          ),
        ),
      ],
    );
  }
}

enum SlTone { plain, main, tint }

/// A button of the shop: at least 44 px high. [big] ones end a page and take its width;
/// beside something else in a row they are as [wide] as their words.
class SlButton extends StatelessWidget {
  const SlButton(
    this.label, {
    required this.onPressed,
    this.tone = SlTone.plain,
    this.big = false,
    this.wide = true,
    this.busy = false,
    this.icon,
    super.key,
  });

  const SlButton.main(
    this.label, {
    required this.onPressed,
    this.big = false,
    this.wide = true,
    this.busy = false,
    this.icon,
    super.key,
  }) : tone = SlTone.main;

  final String label;
  final VoidCallback? onPressed;
  final SlTone tone;
  final bool big;
  final bool wide;
  final bool busy;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final (fill, ink, line) = switch (tone) {
      SlTone.main => (slMain, Colors.white, slMain),
      SlTone.tint => (slTint, slBrandInk, slTintLine),
      SlTone.plain => (Colors.white, slInk, const Color(0xFFD5D8E2)),
    };
    final button = TextButton(
      onPressed: busy ? null : onPressed,
      style: TextButton.styleFrom(
        backgroundColor: fill,
        foregroundColor: ink,
        disabledBackgroundColor: slLine,
        disabledForegroundColor: const Color(0xFF525868),
        minimumSize: Size(44, big ? 50 : 44),
        padding: EdgeInsets.symmetric(horizontal: big ? 16 : 13, vertical: 8),
        side: onPressed == null || busy
            ? BorderSide.none
            : BorderSide(color: line),
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.all(Radius.circular(11)),
        ),
        textStyle: slStrong.copyWith(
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
    );
    return big && wide
        ? SizedBox(width: double.infinity, child: button)
        : button;
  }
}

/// Words that lead somewhere, underlined, as tall as a finger.
class SlLink extends StatelessWidget {
  const SlLink(this.label, {required this.onPressed, super.key});

  final String label;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => TextButton(
    onPressed: onPressed,
    style: TextButton.styleFrom(
      foregroundColor: slBrandInk,
      minimumSize: const Size(44, 44),
      padding: EdgeInsets.zero,
      alignment: AlignmentDirectional.centerStart,
      textStyle: slStrong.copyWith(
        decoration: TextDecoration.underline,
        decorationColor: slBrandInk,
      ),
    ),
    child: Text(label),
  );
}

enum SlPillTone { plain, good, wait, bad, tint }

class SlPill extends StatelessWidget {
  const SlPill(this.text, {this.tone = SlPillTone.plain, super.key});

  final String text;
  final SlPillTone tone;

  @override
  Widget build(BuildContext context) {
    final (ground, ink) = switch (tone) {
      SlPillTone.good => (const Color(0xFFE3F5EC), const Color(0xFF0A6B4B)),
      SlPillTone.wait => (const Color(0xFFFFF1D6), const Color(0xFF7A4B00)),
      SlPillTone.bad => (const Color(0xFFFDECEC), const Color(0xFF9E262C)),
      SlPillTone.tint => (slTint, slBrandInk),
      SlPillTone.plain => (const Color(0xFFEEF0F5), const Color(0xFF3B4150)),
    };
    return DecoratedBox(
      decoration: BoxDecoration(
        color: ground,
        borderRadius: const BorderRadius.all(Radius.circular(7)),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        child: Text(
          text,
          style: slStrong.copyWith(fontSize: 12.5, height: 1.25, color: ink),
        ),
      ),
    );
  }
}

enum SlNoteTone { plain, good, wait, bad }

/// A sentence that must be seen, in its own soft colour.
class SlNote extends StatelessWidget {
  const SlNote(
    this.text, {
    this.tone = SlNoteTone.plain,
    this.action,
    super.key,
  });

  final String text;
  final SlNoteTone tone;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final (ground, line, ink) = switch (tone) {
      SlNoteTone.good => (
        const Color(0xFFE9F7F0),
        const Color(0xFFBFE5D3),
        const Color(0xFF0A5C41),
      ),
      SlNoteTone.wait => (
        const Color(0xFFFFF4DE),
        const Color(0xFFF6DFB0),
        const Color(0xFF6B4300),
      ),
      SlNoteTone.bad => (
        const Color(0xFFFDEBE9),
        const Color(0xFFF3BDB8),
        const Color(0xFF8E1F1A),
      ),
      SlNoteTone.plain => (const Color(0xFFF1F3F8), slLine, slInk),
    };
    return Semantics(
      liveRegion: tone == SlNoteTone.bad,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        decoration: BoxDecoration(
          color: ground,
          border: Border.all(color: line),
          borderRadius: const BorderRadius.all(Radius.circular(14)),
        ),
        child: MvColumn(
          gap: 6,
          children: <Widget>[
            Text(text, style: slText.copyWith(fontSize: 14, color: ink)),
            ?action,
          ],
        ),
      ),
    );
  }
}

/// Rows of a card with a thin line between them.
class SlRows extends StatelessWidget {
  const SlRows({required this.children, super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      for (final (i, child) in children.indexed) ...<Widget>[
        if (i > 0) const Divider(height: 1, color: Color(0xFFEDEFF4)),
        Padding(
          padding: EdgeInsets.only(
            top: i == 0 ? 0 : 9,
            bottom: i == children.length - 1 ? 0 : 9,
          ),
          child: child,
        ),
      ],
    ],
  );
}

/// One line of a list: a picture or a mark, the words, a sum, a button. With large words
/// the sum and the button go under the words, so nothing is cut.
class SlLine extends StatelessWidget {
  const SlLine({
    required this.title,
    this.lead,
    this.sub,
    this.subColor,
    this.sum,
    this.sumSub,
    this.action,
    this.onTap,
    super.key,
  });

  final Widget? lead;
  final String title;
  final String? sub;
  final Color? subColor;
  final String? sum;
  final String? sumSub;
  final Widget? action;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final large = slLarge(context) && (sum != null || action != null);
    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(title, style: slStrong),
        if (sub != null && sub!.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(sub!, style: slHint.copyWith(color: subColor)),
          ),
      ],
    );
    final sums = sum == null
        ? null
        : Column(
            crossAxisAlignment: large
                ? CrossAxisAlignment.start
                : CrossAxisAlignment.end,
            children: <Widget>[
              Text(sum!, style: slStrong.copyWith(fontSize: 15.5)),
              if (sumSub != null) Text(sumSub!, style: slHint),
            ],
          );
    final line = Row(
      children: <Widget>[
        if (lead != null) ...<Widget>[lead!, const SizedBox(width: 10)],
        Expanded(child: words),
        if (!large && sums != null) ...<Widget>[
          const SizedBox(width: 10),
          sums,
        ],
        if (!large && action != null) ...<Widget>[
          const SizedBox(width: 10),
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 132),
            child: action,
          ),
        ],
        if (action == null && onTap != null)
          const Icon(Icons.chevron_right_rounded, color: slSoft),
      ],
    );
    final body = large
        ? MvColumn(
            gap: 8,
            children: <Widget>[
              line,
              Row(
                children: <Widget>[
                  if (sums != null) Expanded(child: sums),
                  if (action != null) Flexible(child: action!),
                ],
              ),
            ],
          )
        : line;
    if (onTap == null) return body;
    return InkWell(
      onTap: onTap,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 44),
        child: body,
      ),
    );
  }
}

/// A picture of 44 px with soft corners.
class SlPicture extends StatelessWidget {
  const SlPicture({
    required this.name,
    required this.url,
    this.niche,
    this.size = 44,
    super.key,
  });

  final String name;
  final String? url;
  final String? niche;
  final double size;

  @override
  Widget build(BuildContext context) =>
      MvThumb(name: name, url: url, niche: niche, size: size);
}

/// A mark in a soft square where there is no picture.
class SlMark extends StatelessWidget {
  const SlMark(this.icon, {this.size = 44, super.key});

  final IconData icon;
  final double size;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: Container(
      width: size,
      height: size,
      decoration: const BoxDecoration(
        color: slTint,
        borderRadius: BorderRadius.all(Radius.circular(11)),
      ),
      child: Icon(icon, size: size * 0.48, color: slBrandInk),
    ),
  );
}

/// The tabs of a page (Payments, Work): the words, a number, a line under the open one.
/// They go sideways when they do not fit.
class SlTabs extends StatelessWidget {
  const SlTabs({
    required this.tabs,
    required this.at,
    required this.onTap,
    super.key,
  });

  final List<(String key, String label)> tabs;
  final String at;
  final ValueChanged<String> onTap;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      color: Colors.white,
      border: Border(bottom: BorderSide(color: slLine)),
    ),
    child: LayoutBuilder(
      builder: (context, box) => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: ConstrainedBox(
          constraints: BoxConstraints(minWidth: box.maxWidth),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceAround,
            children: <Widget>[
              for (final (key, label) in tabs)
                Semantics(
                  selected: key == at,
                  button: true,
                  child: InkWell(
                    key: ValueKey<String>('tab-$key'),
                    onTap: () => onTap(key),
                    child: Container(
                      constraints: const BoxConstraints(minHeight: 46),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 12,
                      ),
                      decoration: BoxDecoration(
                        border: Border(
                          bottom: BorderSide(
                            width: 2.5,
                            color: key == at ? slMain : Colors.transparent,
                          ),
                        ),
                      ),
                      child: Text(
                        label,
                        style: key == at
                            ? slStrong.copyWith(color: slBrandInk)
                            : slText.copyWith(color: slSoft),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    ),
  );
}

/// The choice of two to four side by side (7, 30, 90 days).
class SlSegments extends StatelessWidget {
  const SlSegments({
    required this.items,
    required this.at,
    required this.onTap,
    super.key,
  });

  final List<(String key, String label)> items;
  final String at;
  final ValueChanged<String> onTap;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(3),
    decoration: const BoxDecoration(
      color: Color(0xFFE9EBF2),
      borderRadius: BorderRadius.all(Radius.circular(12)),
    ),
    child: Row(
      children: <Widget>[
        for (final (key, label) in items)
          Expanded(
            child: Semantics(
              selected: key == at,
              button: true,
              child: Material(
                color: key == at ? Colors.white : Colors.transparent,
                borderRadius: const BorderRadius.all(Radius.circular(10)),
                clipBehavior: Clip.antiAlias,
                child: InkWell(
                  key: ValueKey<String>('seg-$key'),
                  onTap: () => onTap(key),
                  child: Container(
                    constraints: const BoxConstraints(minHeight: 44),
                    alignment: Alignment.center,
                    padding: const EdgeInsets.symmetric(horizontal: 4),
                    child: Text(
                      label,
                      textAlign: TextAlign.center,
                      style: key == at
                          ? slStrong.copyWith(fontSize: 14)
                          : slText.copyWith(fontSize: 14, color: slSoft),
                    ),
                  ),
                ),
              ),
            ),
          ),
      ],
    ),
  );
}

/// A chip that filters; the open one is dark (PhoneOrders, PhoneCreators).
class SlChip extends StatelessWidget {
  const SlChip(this.label, {this.on = false, required this.onTap, super.key});

  final String label;
  final bool on;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    selected: on,
    button: true,
    child: Material(
      color: on ? slInk : Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: const BorderRadius.all(Radius.circular(11)),
        side: BorderSide(color: on ? slInk : const Color(0xFFD5D8E2)),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 44),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 10),
            child: Text(
              label,
              style: slStrong.copyWith(
                fontSize: 14,
                fontWeight: on ? FontWeight.w800 : FontWeight.w600,
                color: on ? Colors.white : slInk,
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// One of several, as a card with a round mark (the packages, who may sell).
class SlPick extends StatelessWidget {
  const SlPick({
    required this.title,
    required this.on,
    required this.onTap,
    this.sub,
    this.end,
    super.key,
  });

  final String title;
  final String? sub;
  final String? end;
  final bool on;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    checked: on,
    inMutuallyExclusiveGroup: true,
    child: Material(
      color: on ? slTint : Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: const BorderRadius.all(Radius.circular(12)),
        side: BorderSide(color: on ? slMain : slLine, width: on ? 1.6 : 1),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 52),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            child: Row(
              children: <Widget>[
                Icon(
                  on
                      ? Icons.radio_button_checked_rounded
                      : Icons.radio_button_off_rounded,
                  size: 21,
                  color: on ? slMain : const Color(0xFF9AA1B0),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(title, style: slStrong),
                      if (sub != null && sub!.isNotEmpty)
                        Text(sub!, style: slHint),
                    ],
                  ),
                ),
                if (end != null) ...<Widget>[
                  const SizedBox(width: 8),
                  Text(end!, style: slStrong),
                ],
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

/// A field with its name above and its hint, or what is wrong, below: 16 px letters, so a
/// phone does not zoom in.
class SlField extends StatelessWidget {
  const SlField({
    required this.controller,
    this.name,
    this.hint,
    this.hintColor,
    this.bad,
    this.example,
    this.keyboard = TextInputType.text,
    this.lines = 1,
    this.maxLength,
    this.capital = false,
    this.onChanged,
    this.focus,
    super.key,
  });

  final TextEditingController controller;
  final String? name;
  final String? hint;
  final Color? hintColor;
  final String? bad;
  final String? example;
  final TextInputType keyboard;
  final int lines;
  final int? maxLength;
  final bool capital;
  final ValueChanged<String>? onChanged;
  final FocusNode? focus;

  static OutlineInputBorder border(Color color, [double width = 1]) =>
      OutlineInputBorder(
        borderRadius: BorderRadius.circular(11),
        borderSide: BorderSide(color: color, width: width),
      );

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 6,
    children: <Widget>[
      if (name != null) ExcludeSemantics(child: Text(name!, style: slStrong)),
      Semantics(
        label: name,
        child: TextField(
          controller: controller,
          focusNode: focus,
          onChanged: onChanged,
          keyboardType: lines > 1 ? TextInputType.multiline : keyboard,
          textCapitalization: capital
              ? TextCapitalization.characters
              : TextCapitalization.none,
          autocorrect: !capital,
          minLines: lines,
          maxLines: lines > 1 ? lines + 4 : 1,
          maxLength: maxLength,
          style: slText.copyWith(fontSize: 16),
          decoration: slInput(example: example).copyWith(
            helperText: hint,
            helperStyle: slHint.copyWith(color: hintColor),
            helperMaxLines: 4,
            errorText: bad,
            errorMaxLines: 4,
          ),
        ),
      ),
    ],
  );
}

InputDecoration slInput({String? example}) => InputDecoration(
  counterText: '',
  hintText: example,
  hintStyle: slText.copyWith(fontSize: 16, color: slSoft),
  filled: true,
  fillColor: Colors.white,
  isDense: true,
  contentPadding: const EdgeInsets.symmetric(horizontal: 13, vertical: 14),
  border: SlField.border(const Color(0xFF9AA1B0)),
  enabledBorder: SlField.border(const Color(0xFF9AA1B0)),
  focusedBorder: SlField.border(slMain, 2),
);

/// One of a list, picked from the phone's own menu.
class SlSelect extends StatelessWidget {
  const SlSelect({
    required this.name,
    required this.value,
    required this.items,
    required this.onChanged,
    this.bad,
    super.key,
  });

  final String name;
  final String value;

  /// `(value, name)`.
  final List<(String, String)> items;
  final ValueChanged<String> onChanged;
  final String? bad;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 6,
    children: <Widget>[
      ExcludeSemantics(child: Text(name, style: slStrong)),
      Semantics(
        label: name,
        child: DropdownButtonFormField<String>(
          key: ValueKey<String>('$name:$value:${items.length}'),
          initialValue: items.any((item) => item.$1 == value) ? value : null,
          isExpanded: true,
          style: slText.copyWith(fontSize: 16),
          decoration: slInput().copyWith(errorText: bad, errorMaxLines: 3),
          items: <DropdownMenuItem<String>>[
            for (final (value, label) in items)
              DropdownMenuItem<String>(
                value: value,
                child: Text(label, overflow: TextOverflow.ellipsis),
              ),
          ],
          onChanged: (value) {
            if (value != null) onChanged(value);
          },
        ),
      ),
    ],
  );
}

/// Yes or no, the whole line answers to a touch.
class SlCheck extends StatelessWidget {
  const SlCheck(
    this.label, {
    required this.on,
    required this.onChanged,
    this.bad,
    super.key,
  });

  final String label;
  final bool on;
  final ValueChanged<bool>? onChanged;
  final String? bad;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: InkWell(
      onTap: onChanged == null ? null : () => onChanged!(!on),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 44),
        child: Row(
          children: <Widget>[
            SizedBox.square(
              dimension: 32,
              child: Checkbox(
                value: on,
                activeColor: slMain,
                isError: bad != null,
                onChanged: onChanged == null
                    ? null
                    : (value) => onChanged!(value ?? false),
              ),
            ),
            const SizedBox(width: 6),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(label, style: slText),
                  if (bad != null)
                    Text(bad!, style: slHint.copyWith(color: badInk)),
                ],
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

/// The ring of how full the shop page is.
class SlRing extends StatelessWidget {
  const SlRing(this.percent, {this.size = 32, this.label, super.key});

  final int percent;

  /// What it counts, when that is not a percentage.
  final String? label;
  final double size;

  @override
  Widget build(BuildContext context) => Semantics(
    label: label ?? context.digits('$percent%'),
    child: SizedBox.square(
      dimension: size,
      child: Padding(
        padding: const EdgeInsets.all(2),
        child: CircularProgressIndicator(
          value: percent / 100,
          strokeWidth: 4,
          strokeCap: StrokeCap.round,
          color: slMain,
          backgroundColor: const Color(0xFFFFDCCD),
        ),
      ),
    ),
  );
}

/// The parts of a job, filled one by one; the one it stands at is the brand's.
class SlSteps extends StatelessWidget {
  const SlSteps({
    required this.of,
    required this.at,
    required this.label,
    super.key,
  });

  final int of;

  /// `null`: it never became a job.
  final int? at;
  final String label;

  @override
  Widget build(BuildContext context) => Semantics(
    label: label,
    excludeSemantics: true,
    child: Row(
      children: <Widget>[
        for (var i = 0; i < of; i++) ...<Widget>[
          if (i > 0) const SizedBox(width: 4),
          Expanded(
            child: Container(
              height: 5,
              decoration: BoxDecoration(
                color: at == null
                    ? const Color(0xFFDFE2EA)
                    : i < at!
                    ? slTeal
                    : i == at
                    ? slMain
                    : const Color(0xFFDFE2EA),
                borderRadius: BorderRadius.circular(3),
              ),
            ),
          ),
        ],
      ],
    ),
  );
}

/// Where nothing is yet: what will be here, and the way to it.
class SlNothing extends StatelessWidget {
  const SlNothing(this.title, {this.hint, this.action, super.key});

  final String title;
  final String? hint;
  final Widget? action;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 5,
    children: <Widget>[
      Text(title, style: slStrong),
      if (hint != null) Text(hint!, style: slHint),
      if (action != null)
        Padding(padding: const EdgeInsets.only(top: 7), child: action),
    ],
  );
}

/// A question from the bottom of the screen; the same frame as the page.
Future<T?> askSeller<T>(
  BuildContext context, {
  required String title,
  required WidgetBuilder builder,
}) => openSheet<T>(
  context,
  SlSheet(
    title: title,
    children: <Widget>[Builder(builder: builder)],
  ),
);

/// Opens a page from the bottom of the screen; [sheet] holds a [SlSheet].
Future<T?> openSheet<T>(BuildContext context, Widget sheet) =>
    showModalBottomSheet<T>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.white,
      showDragHandle: true,
      useSafeArea: true,
      builder: (_) => MvSideScope(side: MvSide.seller, child: sheet),
    );

/// The inside of a bottom sheet: its title, what scrolls, and a foot that stays.
class SlSheet extends StatelessWidget {
  const SlSheet({
    required this.title,
    required this.children,
    this.foot,
    super.key,
  });

  final String title;
  final List<Widget> children;
  final Widget? foot;

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 6, 6),
          child: Row(
            children: <Widget>[
              Expanded(child: Text(title, style: slTitle)),
              IconButton(
                onPressed: () => Navigator.of(context).pop(),
                tooltip: context.mv('mv.close'),
                icon: const Icon(Icons.close_rounded),
              ),
            ],
          ),
        ),
        Flexible(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 20),
            child: MvColumn(gap: 12, children: children),
          ),
        ),
        if (foot != null)
          DecoratedBox(
            decoration: const BoxDecoration(
              border: Border(top: BorderSide(color: slLine)),
            ),
            child: SafeArea(
              top: false,
              minimum: const EdgeInsets.fromLTRB(16, 10, 16, 12),
              child: foot!,
            ),
          ),
      ],
    ),
  );
}

extension SellerText on BuildContext {
  /// "Fri, Jan 1".
  String weekday(DateTime at) => fullDate(at);
}
