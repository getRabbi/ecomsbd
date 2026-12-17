import 'package:flutter/material.dart';

import '../../l10n/app_strings.dart';
import 'ecoms_animated_logo.dart';

/// The branded loading indicator: the brand mark hopping on a loop.
///
/// The one loading picture of the app, in place of a spinning circle: large on
/// an empty page, small inside a button. Lists and cards that have skeletons
/// keep them (master spec section 52: "skeletons, not spinner forever").
class EcomsLogoLoader extends StatelessWidget {
  const EcomsLogoLoader({super.key, this.size = 96});

  /// Side of the mark's square canvas; see [EcomsAnimatedLogo.size].
  final double size;

  @override
  Widget build(BuildContext context) {
    // Announced in place of the brand name, in the app's language.
    final strings = Localizations.of<AppStrings>(context, AppStrings);
    return EcomsAnimatedLogo(
      size: size,
      semanticLabel: strings?.t('common.loading') ?? 'Loading',
    );
  }
}
