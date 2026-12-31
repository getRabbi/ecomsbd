import 'package:flutter/material.dart';

import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../data/market/withdraw.dart';
import '../creator_studio/studio_page.dart';
import '../market_v2/mv_ui.dart';

/// The mark of bKash, Nagad or a bank, from a kind or from a saved method's dots.
class MethodMark extends StatelessWidget {
  const MethodMark(this.method, {this.size = 40, super.key});

  final String? method;
  final double size;

  @override
  Widget build(BuildContext context) {
    final name = (method ?? '').toLowerCase();
    final (ground, ink, letters) = name.startsWith('bkash')
        ? (const Color(0xFFFDE7F0), const Color(0xFFA5124D), 'bK')
        : name.startsWith('nagad')
        ? (const Color(0xFFFFEBDD), const Color(0xFF9A3B00), 'N')
        : (const Color(0xFFE6EEF7), const Color(0xFF1F4468), null);
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: ground,
          borderRadius: BorderRadius.circular(10),
        ),
        child: letters == null
            ? Icon(Icons.account_balance_outlined, size: size / 2, color: ink)
            : Text(
                letters,
                textScaler: TextScaler.noScaling,
                style: mvStrong.copyWith(color: ink),
              ),
      ),
    );
  }
}

/// Where the money goes, with the way to change it.
class MethodLine extends StatelessWidget {
  const MethodLine({
    required this.masked,
    required this.hint,
    required this.onChange,
    this.action,
    super.key,
  });

  /// The saved method with its dots; `null`: none yet.
  final String? masked;
  final String hint;
  final VoidCallback onChange;
  final String? action;

  @override
  Widget build(BuildContext context) => MvLine(
    lead: MethodMark(masked),
    title: masked == null
        ? context.tr('wd.noMethod')
        : methodText(masked, bangla: context.bangla) ??
              context.tr('wd.yourMethod'),
    sub: hint,
    action: MvLink(
      action ?? context.tr('wd.change'),
      key: const ValueKey<String>('method-change'),
      color: EcomsbdColors.studioInk,
      end: true,
      onPressed: onChange,
    ),
  );
}

/// The four steps of a withdrawal as a list from top to bottom, for a narrow screen.
class TrackList extends StatelessWidget {
  const TrackList({required this.op, super.key});

  final RailOperation op;

  @override
  Widget build(BuildContext context) {
    final to =
        methodText(op.destination, bangla: context.bangla) ??
        context.tr('wd.yourMethod');
    final steps = trackSteps(op);
    return Column(
      children: <Widget>[
        for (final (i, step) in steps.indexed)
          Semantics(
            container: true,
            selected: step.state == TrackState.now,
            child: Stack(
              children: <Widget>[
                if (i + 1 < steps.length)
                  Positioned(
                    left: 11,
                    top: 24,
                    bottom: 0,
                    child: Container(
                      width: 2,
                      color: step.state == TrackState.done
                          ? commissionColor
                          : studioLine,
                    ),
                  ),
                Padding(
                  padding: EdgeInsets.only(
                    bottom: i + 1 < steps.length ? 14 : 0,
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      _mark(step.state),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              step.state == TrackState.failed
                                  ? context.tr('wd.state.FAILED')
                                  : context.tr('wd.step.${step.key}'),
                              style: step.state == TrackState.next
                                  ? mvStrong.copyWith(color: EcomsbdColors.soft)
                                  : mvStrong,
                            ),
                            if (_under(context, step, to) case final text?)
                              Text(text, style: mvSoft),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }

  String? _under(
    BuildContext context,
    ({String key, TrackState state, DateTime? at}) step,
    String to,
  ) {
    if (step.at != null) return context.moment(step.at!);
    if (step.key == 'sending' && step.state == TrackState.now) {
      return context.tr('wd.step.sending.sub');
    }
    return step.key == 'received' && !op.failed
        ? context.mv('wd.step.received.sub', <String, Object?>{'to': to})
        : null;
  }

  Widget _mark(TrackState state) {
    final (ground, icon) = switch (state) {
      TrackState.done => (commissionColor, Icons.check_rounded),
      TrackState.now => (EcomsbdColors.studio, Icons.more_horiz_rounded),
      TrackState.failed => (const Color(0xFFC0353C), Icons.close_rounded),
      TrackState.next => (Colors.white, null),
    };
    return Container(
      width: 24,
      height: 24,
      decoration: BoxDecoration(
        color: ground,
        shape: BoxShape.circle,
        border: state == TrackState.next
            ? Border.all(color: const Color(0xFFA6ADBB), width: 1.6)
            : null,
      ),
      child: icon == null ? null : Icon(icon, size: 16, color: Colors.white),
    );
  }
}
