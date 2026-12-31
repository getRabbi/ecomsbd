import 'package:flutter/material.dart';

import '../../data/market/market_v2.dart' show inDhaka;
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_v2/mv_ui.dart';

/// The frame and the small parts of the Creator Studio's pages (`docs/design/
/// creator-studio-final`, `Phone*`): a plain bar with a back arrow, cards, pills.

const Color studioGround = Color(0xFFF7F8FC);
const Color studioLine = Color(0xFFE2E4EC);

/// Commission in every chart and bar; campaigns are the Studio's purple.
const Color commissionColor = Color(0xFF0D9488);
const Color badSoft = Color(0xFFFCEDED);
const Color badInk = Color(0xFF9E262C);
const Color waitSoft = Color(0xFFFFF4DE);
const Color waitInk = Color(0xFF7A4B00);

/// The older parts of the app that show up inside the Studio take its colour.
class StudioInk extends StatelessWidget {
  const StudioInk({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Theme(
      data: theme.copyWith(
        colorScheme: theme.colorScheme.copyWith(primary: EcomsbdColors.studio),
      ),
      child: child,
    );
  }
}

/// A page over the Studio's tabs. [foot] stays above the keyboard, so the button that ends
/// a form is always in sight.
class StudioPage extends StatelessWidget {
  const StudioPage({
    required this.title,
    required this.children,
    this.foot,
    super.key,
  });

  final String title;
  final List<Widget> children;
  final Widget? foot;

  @override
  Widget build(BuildContext context) => MvSideScope(
    side: MvSide.creator,
    child: Scaffold(
      backgroundColor: studioGround,
      appBar: AppBar(
        backgroundColor: Colors.white,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        shape: const Border(bottom: BorderSide(color: studioLine)),
        titleSpacing: 0,
        title: Text(title, style: mvTitle),
      ),
      body: SafeArea(
        top: false,
        child: Column(
          children: <Widget>[
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(mvPage, 16, mvPage, 24),
                children: <Widget>[
                  for (final (i, child) in children.indexed) ...<Widget>[
                    if (i > 0) const SizedBox(height: mvGap),
                    child,
                  ],
                ],
              ),
            ),
            if (foot != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(mvPage, 8, mvPage, 12),
                child: SizedBox(width: double.infinity, child: foot),
              ),
          ],
        ),
      ),
    ),
  );
}

/// Opens a page of the Studio over its tabs.
Future<T?> openStudio<T>(BuildContext context, Widget page) =>
    Navigator.of(context).push<T>(MaterialPageRoute<T>(builder: (_) => page));

enum PillTone { good, bad, wait, brand, plain }

/// Where something stands, in one or two words.
class StudioPill extends StatelessWidget {
  const StudioPill(this.text, {this.tone = PillTone.plain, super.key});

  final String text;
  final PillTone tone;

  @override
  Widget build(BuildContext context) {
    final (ground, ink) = switch (tone) {
      PillTone.good => (EcomsbdColors.goodSoft, EcomsbdColors.goodInk),
      PillTone.bad => (badSoft, badInk),
      PillTone.wait => (waitSoft, waitInk),
      PillTone.brand => (EcomsbdColors.studioSoft, EcomsbdColors.studioInk),
      PillTone.plain => (EcomsbdColors.trackLight, EcomsbdColors.ink),
    };
    return DecoratedBox(
      decoration: ShapeDecoration(color: ground, shape: const StadiumBorder()),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
        child: Text(
          text,
          style: EcomsbdType.chip.copyWith(
            fontSize: 12.5,
            height: 1.25,
            color: ink,
          ),
        ),
      ),
    );
  }
}

/// A round mark: a tick for what is done, an empty ring for what is not.
class DoneMark extends StatelessWidget {
  const DoneMark({required this.done, super.key});

  final bool done;

  @override
  Widget build(BuildContext context) => Container(
    width: 24,
    height: 24,
    decoration: BoxDecoration(
      color: done ? EcomsbdColors.goodSoft : Colors.white,
      shape: BoxShape.circle,
      border: done
          ? null
          : Border.all(color: const Color(0xFFA6ADBB), width: 1.6),
    ),
    child: done
        ? const Icon(
            Icons.check_rounded,
            size: 16,
            color: EcomsbdColors.goodInk,
          )
        : null,
  );
}

/// The parts of a whole, filled one by one (waiting days, steps of a job).
class StepBars extends StatelessWidget {
  const StepBars({
    required this.of,
    required this.done,
    required this.label,
    this.now,
    this.color = commissionColor,
    this.rest = const Color(0xFFDDE0E9),
    super.key,
  });

  final int of;
  final int done;

  /// Said aloud instead of the bars.
  final String label;

  /// The one it stands at, in the Studio's colour.
  final int? now;
  final Color color;
  final Color rest;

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
              height: 6,
              decoration: BoxDecoration(
                color: i < done
                    ? color
                    : i == now
                    ? EcomsbdColors.studio
                    : rest,
                borderRadius: BorderRadius.circular(3),
              ),
            ),
          ),
        ],
      ],
    ),
  );
}

/// A name at the left and its sum at the right; both wrap when the words are large.
class SumRow extends StatelessWidget {
  const SumRow(this.name, this.sum, {this.strong = false, super.key});

  final String name;
  final String sum;
  final bool strong;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: <Widget>[
      Expanded(child: Text(name, style: strong ? mvStrong : mvSoft)),
      const SizedBox(width: 12),
      Text(sum, style: strong ? mvPrice : mvStrong),
    ],
  );
}

/// A list where nothing is yet: what will be here, and the way to it.
class StudioNothing extends StatelessWidget {
  const StudioNothing(this.title, {this.hint, this.action, super.key});

  final String title;
  final String? hint;
  final Widget? action;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 6,
    children: <Widget>[
      Text(title, style: mvStrong),
      if (hint != null) Text(hint!, style: mvSoft),
      if (action != null)
        Padding(padding: const EdgeInsets.only(top: 6), child: action),
    ],
  );
}

/// Rows in a card with a thin line between them.
class StudioRows extends StatelessWidget {
  const StudioRows({required this.children, super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      for (final (i, child) in children.indexed) ...<Widget>[
        if (i > 0) const Divider(height: 1, color: studioLine),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 10),
          child: child,
        ),
      ],
    ],
  );
}

/// One field with its name above and its hint, or what is wrong, below.
class StudioField extends StatelessWidget {
  const StudioField({
    required this.name,
    required this.controller,
    this.hint,
    this.bad,
    this.example,
    this.digits = false,
    this.focus,
    this.maxLength = 80,
    this.onChanged,
    super.key,
  });

  final String name;
  final TextEditingController controller;
  final String? hint;
  final String? bad;
  final String? example;
  final bool digits;
  final FocusNode? focus;
  final int maxLength;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      ExcludeSemantics(child: Text(name, style: mvStrong)),
      const SizedBox(height: 6),
      Semantics(
        label: name,
        child: TextField(
          controller: controller,
          focusNode: focus,
          onChanged: onChanged,
          maxLength: maxLength,
          keyboardType: digits ? TextInputType.phone : TextInputType.text,
          style: mvBody.copyWith(fontSize: 16),
          decoration: InputDecoration(
            counterText: '',
            hintText: example,
            helperText: hint,
            helperMaxLines: 3,
            errorText: bad,
            errorMaxLines: 3,
            filled: true,
            fillColor: Colors.white,
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 14,
              vertical: 14,
            ),
            border: _border(const Color(0xFF9AA1B0)),
            enabledBorder: _border(const Color(0xFF9AA1B0)),
            focusedBorder: _border(EcomsbdColors.studio, 2),
          ),
        ),
      ),
    ],
  );

  static OutlineInputBorder _border(Color color, [double width = 1]) =>
      OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: color, width: width),
      );
}

extension StudioDays on BuildContext {
  DateTime _there(DateTime at) {
    final day = inDhaka(at);
    return DateTime(day.year, day.month, day.day, day.hour, day.minute);
  }

  /// "Jan 6".
  String shortDate(DateTime at) =>
      digits(MaterialLocalizations.of(this).formatShortMonthDay(_there(at)));

  /// "Wed, Jan 6".
  String fullDate(DateTime at) =>
      digits(MaterialLocalizations.of(this).formatMediumDate(_there(at)));

  /// "Jan 6, 5:10 PM".
  String moment(DateTime at) {
    final there = _there(at);
    final time = MaterialLocalizations.of(
      this,
    ).formatTimeOfDay(TimeOfDay(hour: there.hour, minute: there.minute));
    return digits('${shortDate(at)}, $time');
  }

  /// "tomorrow, Jan 7": the day of something to do.
  String dueDate(DateTime at, String kind) => switch (kind) {
    'today' => tr('wk.today'),
    'tomorrow' => mv('wk.tomorrow', <String, Object?>{'date': shortDate(at)}),
    _ => shortDate(at),
  };
}
