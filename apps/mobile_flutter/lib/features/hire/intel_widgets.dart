import 'package:flutter/material.dart';

import '../../data/hire/intel.dart';
import '../../data/hire/work.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import 'hire_page.dart';

/// V6 Phase H5 on the phone: predictions, advice, Value Score, team and
/// recommendations.

/// Predicted views of a bid: the median, P10–P90 and a bar (H5.1).
class PredictionLine extends StatelessWidget {
  const PredictionLine({required this.prediction, super.key});

  final Json prediction;

  @override
  Widget build(BuildContext context) {
    final bar = predictionBar(prediction);
    final share = exposurePercent(prediction);
    final scheme = Theme.of(context).colorScheme;
    final range = context.tr('hire.i.range', <String, Object?>{
      'low': prediction['p10'],
      'high': prediction['p90'],
    });
    final notes = <String>[
      context.tr('hire.i.basis', <String, Object?>{'n': prediction['videos']}),
      if (share != null)
        context.tr('hire.i.exposure', <String, Object?>{'pct': share}),
      if (prediction['learned'] == true) context.tr('hire.i.learned'),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        HireLine(context.tr('hire.i.views'), '${prediction['median']} · $range'),
        Semantics(
          label: range,
          child: SizedBox(
            height: 14,
            child: LayoutBuilder(
              builder: (context, box) {
                final w = box.maxWidth;
                return Stack(
                  children: <Widget>[
                    Positioned(
                      left: 0,
                      right: 0,
                      top: 3,
                      height: 8,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: scheme.primary.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(8),
                        ),
                      ),
                    ),
                    Positioned(
                      left: w * bar.p25 / 100,
                      width: w * ((bar.median - bar.p25).clamp(1, 100)) / 100,
                      top: 3,
                      height: 8,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: scheme.primary.withValues(alpha: 0.45),
                          borderRadius: BorderRadius.circular(8),
                        ),
                      ),
                    ),
                    Positioned(
                      left: (w * bar.median / 100 - 1).clamp(0, w - 3),
                      width: 3,
                      top: 0,
                      height: 14,
                      child: ColoredBox(color: scheme.primary),
                    ),
                  ],
                );
              },
            ),
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.xs),
        Text(notes.join(' · '), style: Theme.of(context).textTheme.bodySmall),
      ],
    );
  }
}
