import 'package:flutter/material.dart';

import '../../data/hire/work.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import 'hire_page.dart';

/// What the shop asked for: on a brief before the bid, and on the hire for
/// both sides (the web's `BriefLines`).
class BriefLines extends StatelessWidget {
  const BriefLines({required this.brief, super.key});

  final BriefText brief;

  @override
  Widget build(BuildContext context) {
    final strong = Theme.of(context).textTheme.labelLarge;
    return Column(
      key: const ValueKey<String>('hire-brief'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        for (final line in brief.lines) Text(line),
        for (final (label, items) in <(String, List<String>)>[
          ('hire.w.briefDo', brief.dos),
          ('hire.w.briefDont', brief.donts),
        ])
          if (items.isNotEmpty) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.sm),
            Text(context.tr(label), style: strong),
            for (final item in items) Text('• $item'),
          ],
        if (brief.references.isNotEmpty) ...<Widget>[
          const SizedBox(height: EcomsbdSpacing.sm),
          Text(context.tr('hire.w.briefRefs'), style: strong),
          for (final url in brief.references) LinkText(url),
        ],
      ],
    );
  }
}
